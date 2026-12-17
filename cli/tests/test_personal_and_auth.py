"""Tests for CLI device login, token storage, personal commands, and TUI Applications tab."""
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from textual.widgets import ContentSwitcher, DataTable, Static

from careerflow_cli import auth_store
from careerflow_cli.api import CareerFlowClient
from careerflow_cli.app import CareerFlowApp
from careerflow_cli.config import UserConfig
from careerflow_cli.main import main
from careerflow_cli.personal import run_login

SAMPLE_HISTORY = {
    'updated': '2026-12-17',
    'snapshot': {'open': 3439, 'country': 1173, 'remote': 2266, 'sources': {'hh': 980, 'freehire': 2459}},
    'series': [{'day': '2026-12-16', 'open': 3400}, {'day': '2026-12-17', 'open': 3439}],
    'skills': [{'skill': 'python', 'share': 0.31}],
    'professions': [{'profession': 'Data Analyst', 'open': 285, 'change': 12}],
}

SAMPLE_JUNIORS = {
    'open': 3439,
    'junior': 692,
    'in_country': 520,
    'remote': 172,
    'experience': {'none': 490, 'one_to_three': 312},
    'professions': [{'profession': 'Data Analyst', 'junior': 64, 'open': 285, 'share': 0.22}],
    'skills': [{'skill': 'sql', 'share': 0.48}],
    'salary': {'groups': []},
    'companies': [],
}

SAMPLE_VACANCIES = {
    'total': 1,
    'offset': 0,
    'items': [
        {
            'source': 'hh',
            'source_id': 'hh-555',
            'title': 'Junior Data Analyst',
            'company': 'Kaspi.kz',
            'profession': 'Data Analyst',
            'location_country': 'KZ',
            'is_remote': False,
            'skills': ['sql', 'python'],
            'url': 'https://hh.kz/vacancy/555',
            'published_at': '2026-12-17T08:00:00Z',
        }
    ],
}

SAMPLE_APP = {
    'id': '11111111-2222-3333-4444-555555555555',
    'source': 'hh',
    'source_id': 'hh-555',
    'title': 'Junior Data Analyst',
    'company': 'Kaspi.kz',
    'url': 'https://hh.kz/vacancy/555',
    'profession': 'Data Analyst',
    'skills': ['sql', 'python', 'tableau'],
    'status': 'applied',
    'reason': None,
    'note': 'Applied on site',
    'updated_at': '2026-12-17T10:00:00Z',
    'history': [{'status': 'applied'}],
}

SAMPLE_REC_SESSION = {
    'id': 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee',
    'createdAt': '2026-12-17T09:00:00Z',
    'top_profession': 'Data Analyst',
    'selectedProfession': 'Data Analyst',
    'results': {
        'session_id': 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee',
        'top_profession': 'Data Analyst',
        'final_scores': {'Data Analyst': 0.85, 'Data Scientist': 0.61},
        '_formData': {'skills': ['python', 'sql'], 'lang': 'en'},
        'roadmaps_by_profession': {
            'Data Analyst': {
                'full': {'analytics': ['sql', 'tableau']},
                'gap': {'analytics': ['tableau']},
                'roadmap_with_courses': {
                    'analytics': {
                        'tableau': {
                            'courses': [
                                {
                                    'title': 'Tableau Free Basics',
                                    'platform': 'Coursera',
                                    'price_type': 'free',
                                    'course_url': 'https://example.com/tableau',
                                }
                            ]
                        }
                    }
                },
            }
        },
        'roadmap_with_courses': {},
    },
    'progress': {'done': []},
}


def test_auth_store_fallback_file_roundtrip_when_keyring_unavailable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import keyring

    def broken(*_a: Any, **_kw: Any) -> Any:
        raise RuntimeError('No OS keychain')

    monkeypatch.setattr(keyring, 'set_password', broken)
    monkeypatch.setattr(keyring, 'get_password', broken)
    monkeypatch.setattr(keyring, 'delete_password', broken)

    cred_file = tmp_path / 'credentials.json'
    storage = auth_store.save_token('cf_cli_secret_value_123456', 'https://careerflow.live', fallback_path=cred_file)
    assert storage == 'file'
    assert cred_file.is_file()
    assert auth_store.get_token('https://careerflow.live', fallback_path=cred_file) == 'cf_cli_secret_value_123456'
    assert auth_store.clear_token('https://careerflow.live', fallback_path=cred_file) is True
    assert auth_store.get_token('https://careerflow.live', fallback_path=cred_file) is None


async def test_login_polls_saves_token_and_never_prints_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from argparse import Namespace

    from rich.console import Console

    saved_calls: list[tuple[str, str]] = []
    monkeypatch.setattr(
        'careerflow_cli.personal.save_token',
        lambda tok, url: (saved_calls.append((tok, url)) or 'keyring'),
    )

    poll_count = 0
    secret_token = 'cf_cli_never_print_this_token_999'

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal poll_count
        if request.url.path == '/cli/auth/start':
            return httpx.Response(200, json={
                'device_code': 'dev-secret-1234567890',
                'user_code': 'ABCD-EFGH',
                'verification_uri': 'https://careerflow.live/cli',
                'verification_uri_complete': 'https://careerflow.live/cli?code=ABCD-EFGH',
                'expires_in': 600,
                'interval': 5,
            })
        if request.url.path == '/cli/auth/poll':
            poll_count += 1
            if poll_count == 1:
                return httpx.Response(200, json={'status': 'pending'})
            return httpx.Response(200, json={'status': 'approved', 'token': secret_token, 'token_id': 't1'})
        if request.url.path == '/account':
            assert request.headers.get('Authorization') == f'Bearer {secret_token}'
            return httpx.Response(200, json={'id': 'u1', 'display_name': 'Danial', 'deletion_pending': False})
        return httpx.Response(404)

    async def no_sleep(_: float) -> None:
        return None

    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    try:
        console = Console(no_color=True)
        args = Namespace(no_browser=True, device_name='TestPC')
        rc = await run_login(args, console, client, poll_sleep=no_sleep)
    finally:
        await client.aclose()

    out = capsys.readouterr().out
    assert rc == 0
    assert saved_calls == [(secret_token, 'https://careerflow.live')]
    assert 'ABCD-EFGH' in out
    assert 'Danial' in out
    assert secret_token not in out


def test_personal_subcommands_end_to_end(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    recorded: list[tuple[str, str, Any]] = []
    state_done: list[str] = []
    apps_list = [dict(SAMPLE_APP)]

    monkeypatch.setattr('careerflow_cli.personal.clear_token', lambda _url: True)
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode()) if request.content else None
        recorded.append((request.method, request.url.path, body))
        p = request.url.path
        if p == '/account':
            return httpx.Response(200, json={'id': 'u1-abcd', 'display_name': 'Danial', 'deletion_pending': False})
        if p == '/telegram/link' and request.method == 'GET':
            return httpx.Response(200, json={'linked': False, 'available': True})
        if p == '/telegram/link' and request.method == 'POST':
            return httpx.Response(200, json={'url': 'https://t.me/careerflow_live_bot?start=link_abc', 'expires_in': 900})
        if p == '/telegram/link' and request.method == 'DELETE':
            return httpx.Response(204)
        if p == '/applications' and request.method == 'GET':
            return httpx.Response(200, json={
                'items': apps_list,
                'summary': {'total': len(apps_list), 'reached': {'interview': 0, 'offer': 0}, 'answer_rate': 0.5, 'missing_in_rejections': []},
            })
        if p == '/applications/import':
            return httpx.Response(200, json={
                'source': 'hh', 'source_id': 'hh-777', 'title': 'ML Engineer', 'company': 'Kolesa',
                'url': body['url'], 'skills': ['python', 'pytorch'],
            })
        if p == '/applications' and request.method == 'POST':
            return httpx.Response(201, json={
                'id': '22222222-2222-3333-4444-555555555555', 'title': 'ML Engineer', 'company': 'Kolesa', 'status': 'applied',
            })
        if p.startswith('/applications/') and request.method == 'PATCH':
            updated = {**apps_list[0], **body}
            apps_list[0] = updated
            return httpx.Response(200, json=updated)
        if p == '/recommendation/history':
            return httpx.Response(200, json={'items': [SAMPLE_REC_SESSION]})
        if p == f"/recommendation/{SAMPLE_REC_SESSION['id']}/state":
            return httpx.Response(200, json={
                'results': SAMPLE_REC_SESSION['results'],
                'progress': {'doneSkills': list(state_done), 'selectedProfession': 'Data Analyst'},
                'filters': {},
            })
        if p == f"/recommendation/{SAMPLE_REC_SESSION['id']}/progress":
            state_done.clear()
            state_done.extend(body['doneSkills'])
            return httpx.Response(200, json={'saved': True, 'progress': body})
        if p == '/recommend':
            return httpx.Response(200, json=SAMPLE_REC_SESSION['results'])
        if p == '/courses/filter':
            return httpx.Response(200, json={
                'courses_by_skills': {
                    'power bi': [{'title': 'Power BI Free', 'platform': 'YouTube', 'price_type': 'free', 'rating': 4.8, 'course_url': 'https://example.com/pbi'}]
                }
            })
        if p == '/chat/stream':
            assert request.headers.get('X-LLM-Provider') == 'gemini'
            assert request.headers.get('X-LLM-API-Key') == 'env-only-gemini-key'
            sse = 'data: {"type": "text", "content": "Learn Tableau next."}\n\ndata: [DONE]\n\n'
            return httpx.Response(200, content=sse, headers={'content-type': 'text/event-stream'})
        if p == '/cli/auth/logout':
            return httpx.Response(200, json={'revoked': True})
        return httpx.Response(404)

    def make_client() -> CareerFlowClient:
        return CareerFlowClient(token='cf_cli_test_tok_123456', transport=httpx.MockTransport(handler), retries=0)

    # whoami
    assert main(['whoami'], client=make_client()) == 0
    out = capsys.readouterr().out
    assert 'Danial' in out and 'cf_cli_test_tok_123456' not in out

    # applications list & update by prefix
    assert main(['applications'], client=make_client()) == 0
    apps_out = capsys.readouterr().out
    assert 'Junior Data' in apps_out and 'Kaspi' in apps_out
    assert main(['applications', 'update', '11111111', '--status', 'interview', '--note', 'Tech screen'], client=make_client()) == 0
    assert 'interview' in capsys.readouterr().out

    # apply <url>
    assert main(['apply', 'https://hh.kz/vacancy/777'], client=make_client()) == 0
    assert 'ML Engineer' in capsys.readouterr().out

    # history & match --from-profile
    assert main(['history'], client=make_client()) == 0
    assert 'Data Analyst' in capsys.readouterr().out
    assert main(['match', '--from-profile'], client=make_client()) == 0
    assert 'Data Analyst' in capsys.readouterr().out

    # roadmap --done
    assert main(['roadmap', '--done', 'tableau'], client=make_client()) == 0
    assert '1/1' in capsys.readouterr().out
    assert state_done == ['analytics::tableau']

    # courses
    assert main(['courses', 'power bi', '--free'], client=make_client()) == 0
    assert 'Power BI Free' in capsys.readouterr().out

    # ask without env key -> exit 2
    monkeypatch.delenv('GEMINI_API_KEY', raising=False)
    monkeypatch.delenv('GOOGLE_API_KEY', raising=False)
    monkeypatch.delenv('ANTHROPIC_API_KEY', raising=False)
    assert main(['ask', 'What should I learn?'], client=make_client()) == 2
    assert 'GEMINI_API_KEY' in capsys.readouterr().out

    # ask with env key -> calls /chat/stream
    monkeypatch.setenv('GEMINI_API_KEY', 'env-only-gemini-key')
    assert main(['ask', 'What should I learn?'], client=make_client()) == 0
    ask_out = capsys.readouterr().out
    assert 'Learn Tableau next.' in ask_out
    assert 'env-only-gemini-key' not in ask_out

    # telegram status / link / unlink
    assert main(['telegram'], client=make_client()) == 0
    assert 'not linked' in capsys.readouterr().out
    assert main(['telegram', 'link', '--no-browser'], client=make_client()) == 0
    assert 'https://t.me/careerflow_live_bot?start=link_abc' in capsys.readouterr().out
    assert main(['telegram', 'unlink'], client=make_client()) == 0
    assert 'Unlinked' in capsys.readouterr().out

    # logout
    assert main(['logout'], client=make_client()) == 0
    assert any(path == '/cli/auth/logout' for _, path, _ in recorded)


async def test_tui_applications_tab_and_track_hotkey() -> None:
    tracked_payloads: list[dict[str, Any]] = []
    status_updates: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        p = request.url.path
        if p == '/market/history':
            return httpx.Response(200, json=SAMPLE_HISTORY)
        if p == '/market/juniors':
            return httpx.Response(200, json=SAMPLE_JUNIORS)
        if p == '/market/vacancies':
            return httpx.Response(200, json=SAMPLE_VACANCIES)
        if p == '/applications' and request.method == 'GET':
            return httpx.Response(200, json={
                'items': [SAMPLE_APP],
                'summary': {'total': 1, 'reached': {'interview': 0, 'offer': 0}, 'answer_rate': 0.0, 'missing_in_rejections': []},
            })
        if p == '/applications' and request.method == 'POST':
            body = json.loads(request.content.decode())
            tracked_payloads.append(body)
            return httpx.Response(201, json=SAMPLE_APP)
        if p.startswith('/applications/') and request.method == 'PATCH':
            body = json.loads(request.content.decode())
            status_updates.append(body)
            return httpx.Response(200, json={**SAMPLE_APP, **body})
        return httpx.Response(404)

    client = CareerFlowClient(token='cf_cli_tui_token_123456', transport=httpx.MockTransport(handler), retries=0)
    app = CareerFlowApp(client=client, show_splash=False, config=UserConfig(lang='en'))
    async with app.run_test(size=(100, 32)) as pilot:
        await pilot.pause(0.25)

        # Go to Vacancies (3) and press `a` to track the selected vacancy
        await pilot.press('3')
        await pilot.pause(0.25)
        assert app.query_one('#switcher', ContentSwitcher).current == 'pane-vacancies'
        await pilot.press('a')
        await pilot.pause(0.2)
        assert tracked_payloads == [{'source': 'hh', 'source_id': 'hh-555', 'status': 'applied'}]

        # Go to Applications (5) and verify loaded row + status button update
        await pilot.press('5')
        await pilot.pause(0.25)
        assert app.query_one('#switcher', ContentSwitcher).current == 'pane-applications'
        assert app.query_one('#apps-table', DataTable).row_count == 1
        assert 'Junior Data Analyst' in str(app.query_one('#apps-detail-body', Static).render())

        await pilot.click('#ast-interview')
        await pilot.pause(0.2)
        assert status_updates == [{'status': 'interview'}]

    await client.aclose()


async def test_tui_vacancies_profession_picker_and_jump_from_match(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr('careerflow_cli.app.save_config', lambda cfg: tmp_path / 'config.toml')
    vacancy_queries: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        p = request.url.path
        if p == '/market/history':
            return httpx.Response(200, json=SAMPLE_HISTORY)
        if p == '/market/juniors':
            return httpx.Response(200, json=SAMPLE_JUNIORS)
        if p == '/market/vacancies':
            vacancy_queries.append(dict(request.url.params))
            return httpx.Response(200, json=SAMPLE_VACANCIES)
        if p == '/recommend':
            return httpx.Response(200, json=SAMPLE_REC_SESSION['results'])
        return httpx.Response(404)

    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    app = CareerFlowApp(client=client, show_splash=False, config=UserConfig(lang='en'))
    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.pause(0.25)

        # 1. On Vacancies (3), press `p`, type alias `ml`, press Enter -> filters by Machine Learning Engineer
        await pilot.press('3')
        await pilot.pause(0.2)
        await pilot.press('p')
        await pilot.pause(0.15)
        await pilot.press('m', 'l', 'enter')
        await pilot.pause(0.25)
        assert app._vac_profession == 'Machine Learning Engineer'
        assert vacancy_queries[-1].get('profession') == 'Machine Learning Engineer'

        # Reset filter via ✕ button (served from cache or fresh)
        await pilot.click('#vf-prof-reset')
        await pilot.pause(0.2)
        assert app._vac_profession is None
        assert 'ALL PROFESSIONS' in str(app.query_one('#vac-list-zone').border_title)

        # 2. On Match (4), run preset Data -> press `v` -> jumps directly to Vacancies filtered by Data Analyst
        await pilot.press('4')
        await pilot.pause(0.15)
        await pilot.click('#preset-data')
        await pilot.pause(0.25)
        assert app._match_selected_prof == 'Data Analyst'
        await pilot.press('v')
        await pilot.pause(0.25)
        assert app.query_one('#switcher', ContentSwitcher).current == 'pane-vacancies'
        assert app._vac_profession == 'Data Analyst'
        assert vacancy_queries[-1].get('profession') == 'Data Analyst'

        # 3. Combine KZ + Junior filters and wait past Textual's 0.2s Button -active effect
        from textual.widgets import Button

        await pilot.click('#vf-place-kz')
        await pilot.click('#vf-level-junior')
        await pilot.pause(0.35)
        assert app._vac_place == 'country' and app._vac_level == 'junior'
        assert '-selected' in app.query_one('#vf-place-kz', Button).classes
        assert '-selected' in app.query_one('#vf-level-junior', Button).classes
        assert vacancy_queries[-1].get('place') == 'country'
        assert vacancy_queries[-1].get('level') == 'junior'

        # 4. Sort button shows full sort mode without wrapping/clipping
        sort_btn = app.query_one('#vf-sort-btn', Button)
        await pilot.click('#vf-sort-btn')
        await pilot.pause(0.35)
        assert str(sort_btn.label) == 'Sort: Salary'
        assert sort_btn.region.width >= 18
        await pilot.click('#vf-sort-btn')
        await pilot.pause(0.15)
        assert str(sort_btn.label) == 'Sort: Match'

    await client.aclose()


async def test_tui_picker_alias_priority_and_in_tui_login_modal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    saved_tokens: list[str] = []
    monkeypatch.setattr('careerflow_cli.app.save_token', lambda tok, _url: (saved_tokens.append(tok) or 'keyring'))
    monkeypatch.setattr('careerflow_cli.app.clear_token', lambda _url: True)
    monkeypatch.setattr('careerflow_cli.app.webbrowser.open', lambda _url: True)

    # Make Data Engineer have MORE open vacancies than Data Analyst to verify exact alias `da` still wins.
    hist_with_de = {
        **SAMPLE_HISTORY,
        'professions': [
            {'profession': 'Data Engineer', 'open': 400, 'change': 20},
            {'profession': 'Data Analyst', 'open': 95, 'change': 5},
        ],
    }
    poll_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal poll_calls
        p = request.url.path
        if p == '/market/history':
            return httpx.Response(200, json=hist_with_de)
        if p == '/market/juniors':
            return httpx.Response(200, json=SAMPLE_JUNIORS)
        if p == '/market/vacancies':
            return httpx.Response(200, json=SAMPLE_VACANCIES)
        if p == '/cli/auth/start':
            return httpx.Response(200, json={
                'device_code': 'tui-dev-code-1234567890',
                'user_code': 'WXYZ-2345',
                'verification_uri_complete': 'https://careerflow.live/cli?code=WXYZ-2345',
                'expires_in': 600,
                'interval': 1,
            })
        if p == '/cli/auth/poll':
            poll_calls += 1
            return httpx.Response(200, json={'status': 'approved', 'token': 'cf_cli_tui_login_ok_999', 'token_id': 't9'})
        if p == '/applications':
            return httpx.Response(200, json={
                'items': [SAMPLE_APP],
                'summary': {'total': 1, 'reached': {'interview': 0, 'offer': 0}, 'answer_rate': 0.0, 'missing_in_rejections': []},
            })
        if p == '/recommendation/history':
            return httpx.Response(200, json={'items': []})
        if p == '/cli/auth/logout':
            return httpx.Response(200, json={'revoked': True})
        return httpx.Response(404)

    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    app = CareerFlowApp(client=client, show_splash=False, config=UserConfig(lang='ru'))
    async with app.run_test(size=(120, 32)) as pilot:
        await pilot.pause(0.25)

        # Exact alias `da` picks Data Analyst even though Data Engineer has more vacancies
        await pilot.press('3')
        await pilot.pause(0.15)
        await pilot.press('p')
        await pilot.pause(0.15)
        await pilot.press('d', 'a', 'enter')
        await pilot.pause(0.2)
        assert app._vac_profession == 'Data Analyst'

        # Signed-out Applications tab hides status buttons and shows Login button
        await pilot.press('5')
        await pilot.pause(0.15)
        from textual.widgets import Button

        assert '-hidden' not in app.query_one('#apps-login-btn', Button).classes
        assert '-hidden' in app.query_one('#apps-open-btn', Button).classes

        # Click Login -> opens LoginScreen -> polls (interval=1s) -> signs in & loads Applications
        await pilot.click('#apps-login-btn')
        await pilot.pause(1.3)
        assert client.is_authenticated is True
        assert saved_tokens == ['cf_cli_tui_login_ok_999']
        assert app.query_one('#apps-table', DataTable).row_count == 1
        assert '-hidden' in app.query_one('#apps-login-btn', Button).classes
        assert '-hidden' not in app.query_one('#apps-logout-btn', Button).classes

        # Sign out inside TUI
        await pilot.click('#apps-logout-btn')
        await pilot.pause(0.2)
        assert client.is_authenticated is False
        assert '-hidden' not in app.query_one('#apps-login-btn', Button).classes

    await client.aclose()


async def test_tui_market_left_panel_updates_on_filter_and_login_handles_405() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        p = request.url.path
        if p == '/market/history':
            if request.url.params.get('level') == 'junior':
                return httpx.Response(200, json={
                    **SAMPLE_HISTORY,
                    'snapshot': {'open': 163, 'country': 61, 'remote': 102, 'sources': {'hh': 64}},
                    'professions': [
                        {'profession': 'Data Analyst', 'open': 18, 'change': 2},
                        {'profession': 'QA Engineer', 'open': 14, 'change': 0},
                    ],
                })
            return httpx.Response(200, json={
                **SAMPLE_HISTORY,
                'professions': [
                    {'profession': 'Data Analyst', 'open': 285, 'change': 12},
                    {'profession': 'QA Engineer', 'open': 175, 'change': 3},
                ],
            })
        if p == '/market/juniors':
            return httpx.Response(200, json=SAMPLE_JUNIORS)
        if p == '/cli/auth/start':
            return httpx.Response(405, json={'detail': 'Method Not Allowed'})
        return httpx.Response(404)

    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    app = CareerFlowApp(client=client, show_splash=False, config=UserConfig(lang='ru'))
    async with app.run_test(size=(120, 32)) as pilot:
        await pilot.pause(0.25)
        table = app.query_one('#market-prof-table', DataTable)
        assert table.get_row('Data Analyst')[1] == '285'

        # Click Junior filter -> left professions table updates to filtered counts (18, 14)
        await pilot.click('#mf-level-junior')
        await pilot.pause(0.25)
        assert table.get_row('Data Analyst')[1] == '18'
        assert table.get_row('__all__')[1] == '32'

        # Press `u` when backend returns 405 -> shows clear undeployed explanation and hides Open browser button
        await pilot.press('u')
        await pilot.pause(0.2)
        from textual.widgets import Button

        assert 'PR #115' in str(app.screen.query_one('#login-prompt', Static).render())
        assert '-hidden' in app.screen.query_one('#login-open-btn', Button).classes

    await client.aclose()
