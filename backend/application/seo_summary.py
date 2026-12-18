"""Live market figures written into the public pages' HTML, so search engines that do not run JavaScript see the
numbers, skills and vacancies, not only the page shell. The React app replaces this block when it starts.

The text is English, like the prerendered pages. It is built from the open postings behind /market/professions and
/market/juniors, reposts counted once, so it can differ by a few vacancies from a figure the page computes its own way.
"""
import html
from collections import Counter
from collections.abc import Iterable
from datetime import date

from application.junior_market import junior_market
from application.profession_pages import PROFESSIONS_BY_SLUG, professions_overview, salary_summary
from application.telegram_bot import skill_label
from domain.postings import distinct_postings, is_junior

LISTED = 10  # latest vacancies and top skills shown per page
ORIGIN = 'https://careerflow.live'


def _money(group: dict | None) -> str:
    if not group:
        return ''
    return f"{group['median']:,} {group['currency']} a month (median of {group['count']} postings that state a salary)"


def _skills(rows: list[dict]) -> list[tuple[str, int]]:
    counts = Counter(skill for row in rows for skill in set(row.get('skills') or []))
    total = len(rows) or 1
    return [(skill_label(skill), round(100 * count / total))
            for skill, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:LISTED]]


def _vacancies(rows: list[dict]) -> str:
    items = []
    for row in rows[:LISTED]:
        company = f" — {html.escape(row['company'])}" if row.get('company') else ''
        items.append(f'<li><a href="{html.escape(row["url"], quote=True)}" rel="nofollow noopener">'
                     f'{html.escape(row["title"])}</a>{company}</li>')
    return f'<h2>Latest vacancies</h2><ul>{"".join(items)}</ul>' if items else ''


def _skill_list(rows: list[dict], heading: str) -> str:
    skills = _skills(rows)
    if not skills:
        return ''
    return f'<h2>{heading}</h2><ul>' + ''.join(f'<li>{html.escape(name)}: {share}% of vacancies</li>'
                                               for name, share in skills) + '</ul>'


def _day(rows: list[dict]) -> str:
    latest = max((row['last_seen_at'] for row in rows), default=None)
    return latest.date().strftime('%d %B %Y').lstrip('0') if latest else date.today().strftime('%d %B %Y')


def summary(page: str, postings: Iterable[dict], country: str = 'KZ') -> tuple[str, dict] | None:
    """(HTML block, JSON-LD Dataset) for a public page, or None for pages without market figures.
    `postings`: MarketVacancies.open_postings(None), newest first."""
    rows = distinct_postings(postings)
    day = _day(rows)
    if page == 'market':
        overview = [item for item in professions_overview(rows) if item['open']]
        in_country = sum(row.get('location_country') == country for row in rows)
        lines = ''.join(f'<li><a href="/professions/{item["slug"]}">{html.escape(item["profession"])}</a>: '
                        f'{item["open"]} open' + (f', {html.escape(_money(item["salary"]))}' if item['salary'] else '')
                        + '</li>' for item in overview)
        body = (f'<p>On {day}, {len(rows)} IT vacancies were open to residents of Kazakhstan: {in_country} in '
                f'Kazakhstan and {len(rows) - in_country} remote.</p><h2>Open vacancies by profession</h2>'
                f'<ul>{lines}</ul>' + _skill_list(rows, 'Most requested skills') + _vacancies(rows))
        name = 'IT vacancies open to Kazakhstan'
    elif page == 'professions':
        overview = professions_overview(rows)
        lines = ''.join(f'<li><a href="/professions/{item["slug"]}">{html.escape(item["profession"])}</a>: '
                        f'{item["open"]} open vacancies' + (f', top skills {html.escape(", ".join(skill_label(s) for s in item["top_skills"]))}'
                                                            if item['top_skills'] else '') + '</li>' for item in overview)
        body = f'<p>Open IT vacancies in Kazakhstan by profession on {day}.</p><ul>{lines}</ul>'
        name = 'IT professions in Kazakhstan'
    elif page == 'juniors':
        juniors = junior_market(rows, country)
        junior_rows = [row for row in rows if is_junior(row)]
        top = ''.join(f'<li>{html.escape(item["profession"])}: {item["junior"]} of {item["open"]} open</li>'
                      for item in juniors['professions'][:LISTED] if item['junior'])
        money = _money((juniors['salary']['groups'] or [None])[0])
        body = (f'<p>On {day}, {juniors["junior"]} of {juniors["open"]} open IT vacancies in Kazakhstan were open to '
                f'juniors: {juniors["in_country"]} in Kazakhstan and {juniors["remote"]} remote.'
                + (f' Salary: {html.escape(money)}.' if money else '') + '</p>'
                + (f'<h2>Junior vacancies by profession</h2><ul>{top}</ul>' if top else '')
                + _skill_list(junior_rows, 'Skills juniors are asked for') + _vacancies(junior_rows))
        name = 'Junior IT vacancies in Kazakhstan'
    elif page.startswith('professions/') and page.split('/', 1)[1] in PROFESSIONS_BY_SLUG:
        profession = PROFESSIONS_BY_SLUG[page.split('/', 1)[1]]
        mine = [row for row in rows if row.get('profession') == profession]
        juniors = sum(is_junior(row) for row in mine)
        money = _money((salary_summary(mine)['groups'] or [None])[0])
        body = (f'<p>On {day}, {len(mine)} {html.escape(profession)} vacancies were open to residents of Kazakhstan; '
                f'{juniors} of them were open to juniors.' + (f' Salary: {html.escape(money)}.' if money else '') + '</p>'
                + _skill_list(mine, f'Skills {html.escape(profession)} vacancies ask for') + _vacancies(mine))
        name = f'{profession} vacancies in Kazakhstan'
    else:
        return None
    block = f'<section class="marketSummary" aria-label="Market figures">{body}</section>'
    dataset = {
        '@context': 'https://schema.org', '@type': 'Dataset', 'name': name,
        'description': f'Daily count of {name.lower()}, with requested skills and stated salaries, from hh.kz, '
                       'freehire.me, Himalayas and Remote OK.',
        'url': f'{ORIGIN}/{page}', 'isAccessibleForFree': True, 'spatialCoverage': 'Kazakhstan',
        'temporalCoverage': day, 'creator': {'@type': 'Organization', 'name': 'CareerFlow', 'url': ORIGIN},
        'license': f'{ORIGIN}/terms',
    }
    return block, dataset
