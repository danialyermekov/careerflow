"""The site stays up under load on a host with 512 MB of memory and a tenth of a processor."""
import inspect
import io
import json
import zipfile
from datetime import datetime, timezone

import pytest

from api.routes import recommendations, site, vacancies
from application.market_vacancies import CACHE_SECONDS, MarketVacancies
from core import security
from infrastructure import guest_sessions, market_store, pdf_text, resume_parser


def test_health_does_not_wait_for_the_thread_pool():
    # The host restarts a site whose health check takes over five seconds, and a busy pool answers in more.
    assert inspect.iscoroutinefunction(site.health) and inspect.iscoroutinefunction(site.health_head)


def test_bodies_held_at_the_same_time_are_limited_and_released(client, monkeypatch):
    monkeypatch.setattr(security, 'MAX_BUFFERED', 1000)
    small, large = {'message': 'x'}, {'message': 'x' * 2000}
    for _ in range(3):  # a refused body no longer counts
        busy = client.post('/parse-resume', content=json.dumps(large))
        assert busy.status_code == 503 and busy.headers['retry-after'] == '10'
    assert client.post('/parse-resume', content=json.dumps(small)).status_code == 200


def test_one_resume_is_read_at_a_time():
    assert recommendations.resume_reader.total_tokens == 1


def test_a_small_archive_cannot_unpack_to_a_huge_resume(client, monkeypatch):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('word/document.xml', '<w:t>Python</w:t>' * 400_000)
    assert len(buffer.getvalue()) < 100_000
    assert client.post('/parse-resume', content=buffer.getvalue(), headers={'x-filename': 'cv.docx'}).status_code == 400


def test_only_the_start_of_an_endless_resume_is_searched():
    text = 'Python ' + 'слово ' * resume_parser.MAX_TEXT + ' Docker'
    assert resume_parser.parse_resume_text(text)['skills'] == ['Python']


def test_an_endless_pdf_is_read_only_to_the_limit(monkeypatch):
    fitz = pytest.importorskip('fitz')
    document = fitz.open()
    for name in ('Python', 'Docker', 'Kubernetes'):
        document.new_page().insert_text((50, 50), name)
    content = document.tobytes()
    monkeypatch.setattr(pdf_text, 'MAX_PDF_PAGES', 2)
    assert resume_parser.extract_text_from_upload('cv.pdf', content).split() == ['Python', 'Docker']
    monkeypatch.setattr(pdf_text, 'MAX_TEXT', 3)
    assert resume_parser.extract_text_from_upload('cv.pdf', content).split() == ['Pyt']


def test_matches_and_the_learning_path_use_the_postings_already_in_memory(client, monkeypatch):
    asked = []
    monkeypatch.setattr(vacancies.market_vacancies, 'open_postings', lambda profession: asked.append(profession) or [])
    monkeypatch.setattr(market_store, 'list_recent_vacancies', lambda *args: pytest.fail('read from the database again'))
    assert client.post('/vacancies/matches', json={'profession': 'Data Analyst', 'skills': ['SQL']}).status_code == 200
    assert client.app.state.runtime.open_postings('QA Engineer', 'KZ') == []
    assert asked == ['Data Analyst', 'QA Engineer']


def test_a_guest_result_is_a_copy_that_later_changes_do_not_reach():
    result = {'top_profession': 'Data Analyst', 'final_scores': {'Аналитик': 0.5}}
    guest_sessions.save('s', 'owner', result)
    result['final_scores']['Аналитик'] = 1
    first = guest_sessions.state('s', 'owner')
    first['results']['final_scores'].clear()
    assert guest_sessions.state('s', 'owner', progress={'done': ['sql']}) == {
        'results': {'top_profession': 'Data Analyst', 'final_scores': {'Аналитик': 0.5}},
        'progress': {'done': ['sql']}, 'filters': {}}


def test_the_first_page_of_a_list_is_built_once_until_the_postings_change(monkeypatch):
    now = datetime(2026, 12, 19, tzinfo=timezone.utc)
    row = {'profession': 'Data Analyst', 'title': 'Analyst', 'company': 'Acme', 'first_seen_at': now, 'last_seen_at': now}
    market = MarketVacancies(lambda profession: [row], clock=lambda: clock[0], now=lambda: now)
    clock, builds, build = [0.0], [], market._list
    monkeypatch.setattr(market, '_list', lambda *args, **kwargs: builds.append(args) or build(*args, **kwargs))
    market.open_postings(None)
    pages = [market.get('Data Analyst', None, None, 0, 20) for _ in range(3)]
    assert len(builds) == 1 and pages[0]['total'] == 1 and pages[0] == pages[2]
    assert market.get('Data Analyst', None, None, 0, 20, q='nothing')['total'] == 0
    assert market.get('Data Analyst', None, None, 0, 20, sort='salary')['total'] == 1
    assert len(builds) == 3  # typed words are not kept, another order is another list
    clock[0] = CACHE_SECONDS + 1.0
    market.open_postings(None)
    market.get('Data Analyst', None, None, 0, 20)
    assert len(builds) == 4


def test_characters_the_database_cannot_store_are_refused(client):
    for bad in (r'"a\u0000b"', r'"\ud800"', r'"x\udc00"', r'"\\\u0000"'):
        body = '{"skills_gaps": [%s], "lang": "ru", "filters": {}}' % bad
        assert client.post('/courses/filter', content=body, headers={'content-type': 'application/json'}).status_code == 422
    # A whole pair is an emoji, and an escaped backslash is only text.
    for good in (rb'"\ud83d\ude00"', rb'"C:\\u0000"', '"навык"'.encode()):
        assert not security._UNSTORABLE.search(good)


def test_a_course_search_takes_one_plan_and_small_filters(client):
    def ask(**changes):
        body = {'skills_gaps': ['sql'], 'lang': 'ru', 'filters': {}, **changes}
        return client.post('/courses/filter', content=json.dumps(body), headers={'content-type': 'application/json'}).status_code
    assert ask(skills_gaps=[f'skill {number}' for number in range(101)]) == 422
    assert ask(skills_gaps=['x' * 201]) == 422
    assert ask(lang='xx') == 422
    assert ask(filters={'price': 'x' * 5000}) == 422
    assert ask(filters={'price': float('nan')}) == 422


def test_a_heavy_or_damaged_pdf_ends_and_does_not_stop_the_site(monkeypatch):
    with pytest.raises(resume_parser.UnreadableResume):
        resume_parser.extract_text_from_upload('cv.pdf', b'%PDF-1.4 damaged')
    monkeypatch.setattr(pdf_text, 'TIMEOUT', 0.001)
    with pytest.raises(resume_parser.UnreadableResume):
        resume_parser.extract_text_from_upload('cv.pdf', b'%PDF-1.4 slow')


def test_one_ipv6_subscriber_is_one_visitor():
    def address(value):
        return security.client_address({'headers': [(b'cf-connecting-ip', value)], 'client': ('10.0.0.1', 1)})
    assert address(b'2001:db8:1:2::1') == address(b'2001:db8:1:2:ffff::9') != address(b'2001:db8:1:3::1')
    assert address(b'203.0.113.7') == '203.0.113.7'
    assert address(b'not:an:address') == 'not:an:address'
