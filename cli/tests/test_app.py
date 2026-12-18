import csv
import io
import json

import httpx
import pytest
from textual.widgets import Input

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.app import CareerFlowApp, HelpScreen, SplashScreen
from careerflow_cli.config import UserConfig
from careerflow_cli.main import main

MARKET_HISTORY = {
    'country': 'KZ',
    'updated': '2026-12-17',
    'days': 30,
    'snapshot': {'open': 3439, 'country': 940, 'remote': 2499, 'sources': {'hh': 849, 'freehire': 2036, 'himalayas': 553}},
    'series': [
        {'day': '2026-12-15', 'open': 2800, 'new': 40, 'reconstructed': True},
        {'day': '2026-12-16', 'open': 2950, 'new': 55, 'reconstructed': False},
        {'day': '2026-12-17', 'open': 3439, 'new': 120, 'reconstructed': False},
    ],
    'professions': [
        {'profession': 'Software Engineer', 'open': 437, 'change': 12},
        {'profession': 'Data Analyst', 'open': 97, 'change': -3},
    ],
    'skills': [
        {'skill': 'python', 'open': 877, 'share': 0.26, 'change': 0.01},
        {'skill': 'sql', 'open': 792, 'share': 0.23, 'change': 0.0},
    ],
}

JUNIORS_DATA = {
    'country': 'KZ',
    'updated': '2026-12-17',
    'open': 3436,
    'junior': 160,
    'in_country': 58,
    'remote': 102,
    'experience': {'none': 40, 'one_to_three': 312},
    'professions': [
        {'profession': 'IT Support Specialist', 'junior': 24, 'open': 197, 'share': 0.122},
        {'profession': 'Data Analyst', 'junior': 8, 'open': 97, 'share': 0.082},
    ],
    'skills': [{'skill': 'python', 'share': 0.263}, {'skill': 'sql', 'share': 0.237}],
    'companies': [{'company': 'Beeline, ТМ', 'open': 4}, {'company': 'Kcell', 'open': 4}],
    'salary': {'open': 160, 'with_salary': 39, 'period': 'month', 'groups': [{'currency': 'KZT', 'count': 28, 'median': 270000, 'p25': 240125, 'p75': 300000}]},
}

SALARIES_DATA = {
    'profession': 'Data Analyst',
    'open': 97,
    'with_salary': 11,
    'period': 'month',
    'groups': [{'currency': 'KZT', 'count': 7, 'median': 800000, 'p25': 625000, 'p75': 1300000}],
}

VACANCIES_DATA = {
    'total': 2,
    'offset': 0,
    'items': [
        {
            'title': 'Junior Data Analyst',
            'company': 'Kaspi.kz',
            'url': 'https://hh.kz/vacancy/12345',
            'source': 'hh',
            'location_country': 'KZ',
            'seniority': 'Entry-level',
            'salary_min': 300000,
            'salary_max': 400000,
            'salary_currency': 'KZT',
            'salary_period': 'month',
            'published_at': '2026-12-17T10:00:00+00:00',
            'profession': 'Data Analyst',
            'skills': ['sql', 'python', 'excel'],
        },
        {
            'title': 'Backend Engineer',
            'company': 'Remote Co',
            'url': 'https://himalayas.app/jobs/1',
            'source': 'himalayas',
            'location_country': None,
            'seniority': 'Mid-level',
            'published_at': '2026-12-16T08:00:00+00:00',
            'profession': 'Backend Developer',
            'skills': ['python', 'docker'],
        },
    ],
}

RECOMMEND_DATA = {
    'top_profession': 'Data Analyst',
    'alternative_profession': 'Data Scientist',
    'final_scores': {'Data Analyst': 0.86, 'Data Scientist': 0.72, 'Backend Developer': 0.45},
    'demand_scores': {'Data Analyst': {'vacancies': 97, 'market_share': 0.05}},
    'roadmap_with_courses': {
        'bi': {'powerbi': {'courses': [{'title': 'Power BI Free', 'platform': 'Stepik', 'price_type': 'free', 'course_url': 'https://stepik.org/1'}]}}
    },
    'roadmaps_by_profession': {
        'Data Analyst': {
            'full': {'core': ['sql', 'python'], 'bi': ['powerbi']},
            'gap': {'bi': ['powerbi']},
            'roadmap_with_courses': {
                'bi': {'powerbi': {'courses': [{'title': 'Power BI Free', 'platform': 'Stepik', 'price_type': 'free', 'course_url': 'https://stepik.org/1'}]}}
            },
        },
    },
}


def mock_client(recorded: list[tuple[str, str, dict[str, str]]] | None = None) -> CareerFlowClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if recorded is not None:
            recorded.append((request.method, request.url.path, dict(request.url.params)))
        path = request.url.path
        if path == '/market/history':
            return httpx.Response(200, json=MARKET_HISTORY)
        if path == '/market/juniors':
            if request.url.params.get('experience') == '1-3':
                return httpx.Response(200, json={**JUNIORS_DATA, 'junior': 472})
            return httpx.Response(200, json=JUNIORS_DATA)
        if path == '/market/salaries':
            return httpx.Response(200, json=SALARIES_DATA)
        if path == '/market/vacancies':
            return httpx.Response(200, json=VACANCIES_DATA)
        if path == '/recommend':
            return httpx.Response(200, json=RECOMMEND_DATA)
        return httpx.Response(404)

    return CareerFlowClient('https://careerflow.live', retry_delay=0.0, transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_tui_wide_workflow_vim_keys_help_and_decoupled_vacancies(monkeypatch, tmp_path):
    monkeypatch.setattr('careerflow_cli.app.save_config', lambda cfg: tmp_path / 'config.toml')
    recorded: list[tuple[str, str, dict[str, str]]] = []
    client = mock_client(recorded)
    app = CareerFlowApp(client=client, show_splash=True, config=UserConfig())
    async with app.run_test(size=(150, 45)) as pilot:
        await pilot.pause()
        assert isinstance(app.screen, SplashScreen)
        await pilot.press('enter')
        await pilot.pause()
        assert not isinstance(app.screen, SplashScreen)

        # `e` (1-3 yrs) is hidden on Market tab.
        assert app.check_action('toggle_experience', ()) is False

        # Filter bug check: "install" must NOT match "All professions".
        await pilot.press('slash')
        assert isinstance(app.focused, Input)
        app.query_one('#market-prof-search', Input).value = 'install'
        await pilot.pause()
        assert len(app.query_one('#market-prof-table').rows) == 0
        app.query_one('#market-prof-search', Input).value = ''
        await pilot.press('escape')
        await pilot.pause()
        assert not isinstance(app.focused, Input)

        # Vim j/k navigation works on the profession table.
        table = app.query_one('#market-prof-table')
        assert table.cursor_row == 0
        await pilot.press('j')
        await pilot.pause()
        assert table.cursor_row == 1
        await pilot.press('k')
        await pilot.pause()
        assert table.cursor_row == 0

        # Help modal opens on `?` and closes on `Esc`.
        await pilot.press('question_mark')
        await pilot.pause()
        assert isinstance(app.screen, HelpScreen)
        await pilot.press('escape')
        await pilot.pause()
        assert not isinstance(app.screen, HelpScreen)

        # Switch to Juniors tab -> `e` is enabled and toggles 1-3 years!
        await pilot.press('2')
        await pilot.pause()
        assert app.check_action('toggle_experience', ()) is True
        await pilot.press('e')
        await pilot.pause()
        assert '472' in str(app.query_one('#jkpi-open').render())

        # Vacancies tab stays independent of Market selection (profession param is absent).
        await pilot.press('3')
        await pilot.pause()
        vac_calls = [params for _, path, params in recorded if path == '/market/vacancies']
        assert vac_calls and 'profession' not in vac_calls[-1]
        assert len(app.query_one('#vac-table').rows) == 2

        # Salary-only filter narrows to the 1 posting with a salary.
        await pilot.click('#vf-salary-only')
        await pilot.pause()
        assert len(app.query_one('#vac-table').rows) == 1

        # Match tab preset & language cycle.
        await pilot.press('4')
        await pilot.pause()
        await pilot.click('#preset-data')
        await pilot.pause()
        assert 'Power BI Free' in str(app.query_one('#match-gap-body').render())
        await pilot.press('l')
        await pilot.pause()
        assert app._lang == 'ru'
    await client.aclose()


@pytest.mark.asyncio
async def test_tui_narrow_100x32_and_network_error_state():
    client = mock_client()
    app = CareerFlowApp(client=client, show_splash=False, config=UserConfig())
    async with app.run_test(size=(100, 32)) as pilot:
        await pilot.pause()
        assert app.screen.has_class('-narrow')
        assert app.screen.has_class('-short')
        assert 'upd 17 Dec' in str(app.query_one('#hud-ticker').render())
        for key in ('2', '3', '4'):
            await pilot.press(key)
            await pilot.pause()
    await client.aclose()

    def failing_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError('down', request=request)

    offline = CareerFlowClient('https://careerflow.live', retries=0, retry_delay=0.0, transport=httpx.MockTransport(failing_handler))
    offline_app = CareerFlowApp(client=offline, show_splash=True, config=UserConfig())
    async with offline_app.run_test(size=(100, 32)) as pilot:
        await pilot.pause(0.2)
        assert isinstance(offline_app.screen, SplashScreen)
        assert 'error:' in str(offline_app.screen.query_one('#splash-status').render())
    await offline.aclose()


def test_cli_subcommands_validation_aliases_csv_and_json(capsys):
    # Empty match returns exit code 2 without hitting the server.
    assert main(['match', '   '], client=mock_client()) == 2
    assert 'Provide at least one skill' in capsys.readouterr().out

    # Unknown profession returns exit code 2 with suggestions.
    assert main(['market', 'data analist'], client=mock_client()) == 2
    assert 'Data Analyst' in capsys.readouterr().out

    # Case-insensitive alias + --place KZ work cleanly.
    recorded: list[tuple[str, str, dict[str, str]]] = []
    assert main(['market', 'da', '--place', 'KZ', '--json'], client=mock_client(recorded)) == 0
    _ = json.loads(capsys.readouterr().out)
    assert ('GET', '/market/history', {'profession': 'Data Analyst', 'days': '30', 'place': 'country'}) in recorded

    # Professions, profession, juniors, learn, vacancies --csv.
    assert main(['professions', '--json'], client=mock_client()) == 0
    assert len(json.loads(capsys.readouterr().out)) == 20

    assert main(['profession', 'аналитик данных', '--json'], client=mock_client()) == 0
    prof_out = json.loads(capsys.readouterr().out)
    assert prof_out['profession'] == 'Data Analyst' and prof_out['url'].endswith('/professions/data-analyst')

    assert main(['juniors'], client=mock_client()) == 0
    jun_text = capsys.readouterr().out
    assert 'Where entry is easier' in jun_text and 'Beeline' in jun_text

    assert main(['vacancies', '--csv'], client=mock_client()) == 0
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    assert rows[0][0] == 'title' and len(rows) == 3

    assert main(['learn'], client=mock_client()) == 0
    assert '/learn/python' in capsys.readouterr().out
