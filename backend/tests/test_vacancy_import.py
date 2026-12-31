import socket
from threading import BoundedSemaphore
from datetime import datetime, timezone

import gzip
import httpx
import pytest

from api.routes import applications as routes
from application import vacancy_import
from infrastructure import web_page
from infrastructure.web_page import PageError
from test_job_applications import identities, store_vacancy  # noqa: F401

PAGE = '''<html><head><title>Ignored</title>
<script type="application/ld+json">{"@context": "https://schema.org", "@graph": [{"@type": "Organization", "name": "x"},
 {"@type": "JobPosting", "title": "Junior Data Analyst", "datePosted": "2026-12-15",
  "hiringOrganization": {"@type": "Organization", "name": "Kolesa Group"},
  "description": "<p>We need SQL &amp; Python.</p><ul><li>Tableau</li><li>Excel</li></ul>", "skills": ["Power BI"]}]}</script>
</head><body></body></html>'''


def test_a_job_posting_gives_title_company_date_skills_and_readable_text():
    found = vacancy_import.from_page(PAGE)
    assert (found['title'], found['company']) == ('Junior Data Analyst', 'Kolesa Group')
    assert found['published_at'] == datetime(2026, 12, 15, tzinfo=timezone.utc)
    assert {'sql', 'python', 'tableau', 'excel', 'powerbi'} <= set(found['skills'])
    assert found['description'] == 'We need SQL & Python.\n\n• Tableau\n• Excel'


def test_a_page_without_a_job_posting_gives_its_title():
    found = vacancy_import.from_page('<meta property="og:title" content="Python developer – Acme"><title>t</title>')
    assert found['title'] == 'Python developer – Acme' and found['company'] is None
    assert vacancy_import.from_page('<html><body>nothing</body></html>') is None


def test_hh_links_use_the_api_and_the_collected_copy():
    item = {'name': 'Аналитик данных', 'employer': {'name': 'Kaspi.kz'}, 'published_at': '2026-12-16T10:00:00+0500',
            'description': '<p>Нужен SQL</p>', 'key_skills': [{'name': 'Python'}]}
    pages = []
    found = vacancy_import.read('https://almaty.hh.kz/vacancy/555?from=search', stored=lambda url, hh_id: None,
                                hh=lambda hh_id: item if hh_id == '555' else None, page=lambda url: pages.append(url))
    assert not pages
    assert (found['title'], found['company'], found['description']) == ('Аналитик данных', 'Kaspi.kz', 'Нужен SQL')
    assert found['published_at'] == '2026-12-16T05:00:00+00:00' and set(found['skills']) == {'sql', 'python'}
    assert found['profession'] == 'Data Analyst' and found['site'] == 'almaty.hh.kz'

    stored = {'source': 'hh', 'source_id': '555', 'url': 'https://hh.kz/vacancy/555', 'title': 'Data Analyst',
              'company': 'Kaspi.kz', 'skills': ['tableau'], 'profession': 'Data Analyst', 'published_at': None}
    # Without hh's API (no token) the collected copy still fills the form.
    found = vacancy_import.read('https://hh.kz/vacancy/555', stored=lambda url, hh_id: stored, hh=lambda hh_id: None, page=None)
    assert (found['source'], found['source_id'], found['title'], found['skills']) == ('hh', '555', 'Data Analyst', ['tableau'])
    assert vacancy_import.read('https://hh.kz/vacancy/1', stored=lambda url, hh_id: None, hh=lambda hh_id: None, page=None) is None


def test_an_unreadable_page_gives_nothing():
    def fail(url):
        raise PageError('403')
    assert vacancy_import.read('https://example.com/job', stored=lambda url, hh_id: None, hh=None, page=fail) is None


def resolver(addresses):
    def resolve(host, port, type=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (addresses[host], port))]
    return resolve


def test_only_public_addresses_on_standard_ports_are_fetched():
    resolve = resolver({'jobs.example': '93.184.216.34', 'inside.example': '10.0.0.5', 'meta.example': '169.254.169.254'})
    assert web_page.public_url('https://jobs.example/1', resolve)
    for url in ('https://inside.example/', 'http://meta.example/latest', 'https://jobs.example:8080/', 'file:///etc/passwd',
                'https://user:pw@jobs.example/', 'ftp://jobs.example/'):
        assert not web_page.public_url(url, resolve), url


def test_a_redirect_to_a_private_address_is_refused_and_pages_must_be_html():
    resolve = resolver({'jobs.example': '93.184.216.34', 'inside.example': '127.0.0.1'})

    def handler(request):
        if request.url.path == '/moved':
            return httpx.Response(302, headers={'location': 'http://inside.example/admin'})
        if request.url.path == '/pdf':
            return httpx.Response(200, headers={'content-type': 'application/pdf'}, content=b'%PDF')
        return httpx.Response(200, headers={'content-type': 'text/html; charset=utf-8'}, stream=httpx.ByteStream(PAGE.encode()))
    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert web_page.fetch('https://jobs.example/job', client, resolve) == ('https://jobs.example/job', PAGE)
    for path in ('/moved', '/pdf'):
        with pytest.raises(PageError):
            web_page.fetch(f'https://jobs.example{path}', client, resolve)


def test_importing_by_link_fills_the_form_and_saving_keeps_the_details(client, identities, monkeypatch):  # noqa: F811
    a, _ = identities
    monkeypatch.setattr(routes.web_page, 'fetch', lambda url: (url, PAGE))
    assert client.post('/applications/import', json={'url': 'https://jobs.example/1'}).status_code == 401
    assert client.post('/applications/import', json={'url': 'not a link'}, headers=a).status_code == 422
    found = client.post('/applications/import', json={'url': 'https://jobs.example/1'}, headers=a).json()
    assert (found['title'], found['company'], found['published_at']) == ('Junior Data Analyst', 'Kolesa Group', '2026-12-15T00:00:00+00:00')

    saved = client.post('/applications', headers=a, json={key: found[key] for key in ('title', 'company', 'url', 'description', 'published_at', 'skills')})
    assert saved.status_code == 201
    item = saved.json()
    assert item['description'].startswith('We need SQL') and item['published_at'].startswith('2026-12-15')
    assert {'sql', 'python', 'powerbi'} <= set(item['skills']) and item['profession'] == 'Data Analyst'

    def fail(url):
        raise PageError('403')
    monkeypatch.setattr(routes.web_page, 'fetch', fail)
    assert client.post('/applications/import', json={'url': 'https://jobs.example/2'}, headers=a).status_code == 422


def test_a_collected_posting_found_by_its_link_is_tracked_as_that_posting(client, identities, monkeypatch):  # noqa: F811
    a, _ = identities
    store_vacancy(source_id='777')
    monkeypatch.setattr(routes, 'hh_vacancy', lambda vacancy_id: None)
    found = client.post('/applications/import', json={'url': 'https://hh.kz/vacancy/777?query=analyst'}, headers=a).json()
    assert (found['source'], found['source_id'], found['company']) == ('hh', '777', 'Kaspi.kz')
    item = client.post('/applications', headers=a, json={'source': 'hh', 'source_id': '777'}).json()
    assert item['source_id'] == '777' and item['description'] is None


def test_a_malformed_link_is_not_a_page():
    def resolve(host, port, type=0):
        raise socket.gaierror('unknown name')
    for url in ('http://[::1', 'http://[bad]/', 'https://exa mple/', 'http://\ud800/'):
        assert not web_page.public_url(url, resolve), url
        with pytest.raises(PageError):
            web_page.fetch(url, httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200))), resolve)


def test_the_connection_goes_to_the_checked_address():
    answers = iter(['93.184.216.34', '127.0.0.1'])  # a name that turns private right after the check
    seen = []

    def resolve(host, port, type=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (next(answers), port))]

    def handler(request):
        seen.append((request.url.host, request.headers['host'], request.extensions.get('sni_hostname')))
        return httpx.Response(200, headers={'content-type': 'text/html'}, stream=httpx.ByteStream(b'<title>x</title>'))
    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert web_page.fetch('https://jobs.example/job?id=1', client, resolve)[0] == 'https://jobs.example/job?id=1'
    assert seen == [('93.184.216.34', 'jobs.example', 'jobs.example')]


def page_client(body: bytes, **headers):
    return httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, headers={'Content-Type': 'text/html', **headers}, stream=httpx.ByteStream(body))))


def test_a_small_packed_page_cannot_unpack_to_a_huge_one():
    page = '<title>Аналитик</title>'
    packed = {'Content-Encoding': 'gzip'}
    resolve = resolver({'x.kz': '93.184.216.34'})
    assert web_page.fetch('https://x.kz/', page_client(gzip.compress(page.encode()), **packed), resolve)[1] == page
    bomb = gzip.compress(bytes(20 * web_page.MAX_BYTES))
    assert len(bomb) < web_page.MAX_BYTES
    assert len(web_page.fetch('https://x.kz/', page_client(bomb, **packed), resolve)[1]) == web_page.MAX_BYTES
    for body, encoding in ((b'not gzip', 'gzip'), (b'?', 'br')):
        with pytest.raises(web_page.PageError):
            web_page.fetch('https://x.kz/', page_client(body, **{'Content-Encoding': encoding}), resolve)


def test_slow_pages_end_and_never_take_every_thread(monkeypatch):
    resolve = resolver({'x.kz': '93.184.216.34'})
    monkeypatch.setattr(web_page, 'DEADLINE', -1)
    with pytest.raises(web_page.PageError, match='slow'):
        web_page.fetch('https://x.kz/', page_client(b'x'), resolve)
    monkeypatch.setattr(web_page, 'DEADLINE', 15)
    monkeypatch.setattr(web_page, 'AT_ONCE', BoundedSemaphore(1))
    with web_page.AT_ONCE, pytest.raises(web_page.PageError, match='Too many'):
        web_page.fetch('https://x.kz/', page_client(b'x'), resolve)
    assert web_page.fetch('https://x.kz/', page_client(b'x'), resolve)[1] == 'x'  # each read gives its place back


def test_a_page_of_unclosed_tags_is_read_at_once():
    import time
    started = time.perf_counter()
    for piece in ('<meta ', '<script type=', '<title', '<li ', '<p'):
        vacancy_import.from_page(piece * 100_000)
    assert time.perf_counter() - started < 5


def test_from_page_strips_html_entities_and_keeps_apostrophes():
    page = (
        '<html><script type="application/ld+json">'
        '{"@type":"JobPosting","title":"Python Developer",'
        '"description":"&lt;p&gt;We need &lt;b&gt;SQL&lt;/b&gt;&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Docker&lt;/li&gt;&lt;/ul&gt;"}'
        '</script></html>'
    )
    parsed = vacancy_import.from_page(page)
    assert parsed is not None
    assert '<p>' not in parsed['description'] and '<b>' not in parsed['description']
    assert 'SQL' in parsed['description'] and 'Docker' in parsed['description']

    og = vacancy_import.from_page('<meta property="og:title" content="Python Developer at L\'Oreal Kazakhstan">')
    assert og is not None and og['title'] == "Python Developer at L'Oreal Kazakhstan"

    og_single = vacancy_import.from_page("<meta property='og:title' content='Data Analyst'>")
    assert og_single is not None and og_single['title'] == 'Data Analyst'

