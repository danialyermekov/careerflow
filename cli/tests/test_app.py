import json

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.app import CareerFlowApp, SplashScreen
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


def mock_client() -> CareerFlowClient:
    def handler(request: httpx.Request) -> httpx.Response:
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

    return CareerFlowClient('https://careerflow.live', transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_tui_splash_navigation_filters_and_match_workflow():
    client = mock_client()
    app = CareerFlowApp(client=client, show_splash=True)
    async with app.run_test(size=(120, 38)) as pilot:
        await pilot.pause()
        assert isinstance(app.screen, SplashScreen)
        # Any key dismisses the pixel logo splash into the multi-zone dashboard.
        await pilot.press('enter')
        await pilot.pause()
        assert not isinstance(app.screen, SplashScreen)

        # Market tab loaded professions & ticker
        assert len(app.query_one('#market-prof-table').rows) == 3  # All + 2 professions

        # Switch to Juniors tab with key '2' and toggle 1-3 years
        await pilot.press('2')
        await pilot.pause()
        assert app.query_one('#switcher').current == 'pane-juniors'
        await pilot.click('#jf-1-3')
        await pilot.pause()
        assert '472' in str(app.query_one('#jkpi-open').render())

        # Switch to Vacancies tab with key '3'
        await pilot.press('3')
        await pilot.pause()
        assert app.query_one('#switcher').current == 'pane-vacancies'
        assert len(app.query_one('#vac-table').rows) == 2
        assert 'Kaspi.kz' in str(app.query_one('#vac-detail-body').render())

        # Switch to Match tab with key '4' and trigger a preset match
        await pilot.press('4')
        await pilot.pause()
        assert app.query_one('#switcher').current == 'pane-match'
        await pilot.click('#preset-data')
        await pilot.pause()
        assert len(app.query_one('#match-table').rows) == 3
        gap_text = str(app.query_one('#match-gap-body').render())
        assert 'Data Analyst' in gap_text and 'Power BI' in gap_text and 'Power BI Free' in gap_text
    await client.aclose()


def test_cli_json_and_rich_subcommands(capsys):
    for argv, key in (
        (['market', '--json'], 'snapshot'),
        (['juniors', '--experience', '1-3', '--json'], 'junior'),
        (['vacancies', '--level', 'junior', '--json'], 'items'),
        (['match', 'python, sql', '--json'], 'top_profession'),
    ):
        client = mock_client()
        assert main(argv, client=client) == 0
        parsed = json.loads(capsys.readouterr().out)
        assert key in parsed
