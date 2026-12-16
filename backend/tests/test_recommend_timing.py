import logging
from uuid import uuid4

from api import auth
from application.market_profiles import build_profiles
from conftest import TEST_PROFILE
from core.logging import RECOMMEND_STAGES, format_server_timing
import main
from scripts.bench_recommend import parse_server_timing

LIVE_ROWS = (
    [{'profession': 'Frontend Developer', 'skills': ['react.js', 'javascript', 'css', 'git']}] * 30
    + [{'profession': 'Data Scientist', 'skills': ['python', 'sql', 'pandas', 'statistics']}] * 30
)


class _LiveMarket:
    def get(self):
        return build_profiles(LIVE_ROWS, min_jobs=25)


class _CourseStub:
    def find_courses(self, skill, lang='en'):
        return [{'title': f'{skill} course', 'platform': 'Test', 'rating': 4.7, 'reviews': 50, 'course_url': 'https://example.com'}]


def test_recommend_emits_server_timing_and_safe_single_log_line_for_guest(client, caplog):
    guest_token = 'f' * 64
    profile = {'skills': ['unique-secret-skill-marker', 'python', 'sql'], 'lang': 'en'}
    with caplog.at_level(logging.INFO, logger='careerflow'):
        response = client.post('/recommend', json=profile, headers={'X-Guest-Token': guest_token})
    assert response.status_code == 200
    body = response.json()

    header = response.headers.get('Server-Timing', '')
    parsed = parse_server_timing(header)
    assert tuple(parsed) == RECOMMEND_STAGES
    assert all(value >= 0.0 for value in parsed.values())

    records = [rec for rec in caplog.records if rec.name == 'careerflow' and 'POST /recommend' in rec.getMessage()]
    assert len(records) == 1
    message = records[0].getMessage()
    assert 'mode=guest' in message
    for stage in RECOMMEND_STAGES:
        assert f'{stage}=' in message

    for sensitive in ('unique-secret-skill-marker', guest_token, body['session_id']):
        assert sensitive not in header
        assert sensitive not in message


def test_recommend_emits_server_timing_and_user_mode_log_on_live_path(client, monkeypatch, caplog):
    user_id = str(uuid4())
    user = {'id': user_id, 'display_name': 'PrivateDisplayName'}
    monkeypatch.setattr(auth, 'verify_access_token', lambda _token: user)
    monkeypatch.setitem(main.app.state.runtime.instances, 'market', _LiveMarket())
    monkeypatch.setitem(main.app.state.runtime.instances, 'course_finder', _CourseStub())

    bearer = 'secret-bearer-token-value'
    profile = {'skills': ['private-skill-token', 'Python', 'SQL'], 'lang': 'ru'}
    with caplog.at_level(logging.INFO, logger='careerflow'):
        response = client.post('/recommend', json=profile, headers={'Authorization': f'Bearer {bearer}'})
    assert response.status_code == 200
    body = response.json()

    header = response.headers.get('Server-Timing', '')
    parsed = parse_server_timing(header)
    assert tuple(parsed) == RECOMMEND_STAGES
    assert all(value >= 0.0 for value in parsed.values())

    records = [rec for rec in caplog.records if rec.name == 'careerflow' and 'POST /recommend' in rec.getMessage()]
    assert len(records) == 1
    message = records[0].getMessage()
    assert 'mode=user' in message

    for sensitive in ('private-skill-token', user_id, 'PrivateDisplayName', bearer, body['session_id']):
        assert sensitive not in header
        assert sensitive not in message


def test_server_timing_formatting_round_trips():
    sample = {stage: idx * 1.25 for idx, stage in enumerate(RECOMMEND_STAGES, start=1)}
    header = format_server_timing({**sample, 'unexpected_user_field': 99.0})  # type: ignore[dict-item]
    assert 'unexpected_user_field' not in header
    assert parse_server_timing(header) == sample
    assert TEST_PROFILE['skills'][0] not in header
