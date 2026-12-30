"""A job that asks for two skills, neither of them known, is not a close match: "2 missing" hides that it is all of them."""
import pytest

from application.market_vacancies import MarketVacancies
from application.vacancy_matches import match_vacancies
from tests.test_market_refresh import posting
from tests.test_mcp_remote import _answer, mcp_market_data  # noqa: F401 (a fixture)

ROWS = [{**posting(1), 'skills': ['sql', 'python']}, {**posting(2), 'skills': ['sql', 'python', 'excel']},
        {**posting(3), 'skills': ['figma', 'jira']}]


def match(skills, **options):
    found = MarketVacancies(lambda profession: ROWS, 'RU').match(skills, None, None, None, 0, 20, **options)
    return found['counts'], [item['title'] for item in found['items']]


@pytest.mark.parametrize('options', [{'missing_max': 3}, {'bucket': 'almost'}, {'bucket': 'matched'}])
def test_nothing_known_matches_nothing(options):
    counts, titles = match(['pyhton', 'sqll'], **options)
    assert (counts['almost'], counts['matched'], titles) == (0, 0, [])


def test_one_shared_skill_is_enough():
    counts, titles = match(['excel'], bucket='matched')
    assert (counts['almost'], counts['one'], titles) == (1, 0, ['Post 2'])
    assert match(['sql'])[1] == ['Post 1', 'Post 2', 'Post 3']  # without a limit the list stays the whole market


def test_a_skill_unlocks_the_jobs_that_had_nothing_in_common_before():
    _, titles = match(['sql', 'jira'], missing_max=3, unlocked_by={'jira'})
    assert titles == ['Post 3']


def test_the_result_page_counts_them_the_same_way():
    assert match_vacancies(ROWS, ['word'])['almost'] == []
    assert [item['title'] for item in match_vacancies(ROWS, ['excel'])['almost']] == ['Post 2']


def test_the_tool_does_not_offer_them(client, mcp_market_data):  # noqa: F811
    found = _answer(client, 'match_skills_to_vacancies', {'skills': ['pyhton', 'sqll'], 'profession': 'da', 'missing_max': 3})
    assert (found['matched_count'], found['items'], found['unrecognized_skills']) == (0, [], ['pyhton', 'sqll'])
