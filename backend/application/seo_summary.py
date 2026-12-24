"""Live market figures written into the public pages' HTML, so search engines that do not run JavaScript see the
numbers, skills and vacancies, not only the page shell. The React app replaces this block when it starts.

Pages exist in English (no prefix), Russian (/ru/...) and Kazakh (/kk/...); the block is written in the page's language.
It is built from the open postings behind /market/professions and /market/juniors, reposts counted once, so it can
differ by a few vacancies from a figure the page computes its own way.
"""
import html
from collections import Counter
from collections.abc import Iterable

from application.junior_market import junior_market
from application.profession_pages import PAGES_BY_SLUG, languages_overview, professions_overview, salary_summary
from application.telegram_bot import local_name
from domain.languages import is_counted_as
from domain.postings import distinct_postings, is_junior, market_day
from domain.skill_labels import skill_label

LISTED = 10  # latest vacancies and top skills shown per page
ORIGIN = 'https://careerflow.live'
MONTHS = {
    'en': ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
           'November', 'December'),
    'ru': ('января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября',
           'декабря'),
    'kk': ('қаңтар', 'ақпан', 'наурыз', 'сәуір', 'мамыр', 'маусым', 'шілде', 'тамыз', 'қыркүйек', 'қазан', 'қараша',
           'желтоқсан'),
}
TEXT = {
    'en': {
        'label': 'Market figures',
        'money': '{median} {currency} a month (median of {count} postings that state a salary)',
        'skill': '{name}: {share}% of vacancies',
        'latest': 'Latest vacancies',
        'market': 'On {day}, {open} IT vacancies were open to residents of Kazakhstan: {country} in Kazakhstan and {remote} remote.',
        'by_profession': 'Open vacancies by profession',
        'profession_line': '{open} open',
        'top_skills': 'Most requested skills',
        'professions': 'Open IT vacancies in Kazakhstan by profession on {day}.',
        'professions_line': '{open} open vacancies',
        'professions_skills': 'top skills {skills}',
        'juniors': 'On {day}, {junior} of {open} open IT vacancies in Kazakhstan were open to juniors: {country} in Kazakhstan and {remote} remote.',
        'juniors_by_profession': 'Junior vacancies by profession',
        'juniors_line': '{junior} of {open} open',
        'juniors_skills': 'Skills juniors are asked for',
        'profession': 'On {day}, {open} {name} vacancies were open to residents of Kazakhstan; {junior} of them were open to juniors.',
        'profession_skills': 'Skills {name} vacancies ask for',
        'salary': 'Salary: {money}.',
        'names': {'market': 'IT vacancies open to Kazakhstan', 'professions': 'IT professions in Kazakhstan',
                  'juniors': 'Junior IT vacancies in Kazakhstan', 'profession': '{name} vacancies in Kazakhstan'},
        'dataset': 'Daily count of {name}, with requested skills and stated salaries, from hh.kz, freehire.me, Himalayas and Remote OK.',
    },
    'ru': {
        'label': 'Цифры рынка',
        'money': '{median} {currency} в месяц (медиана; вакансий с указанной зарплатой: {count})',
        'skill': '{name}: {share}% вакансий',
        'latest': 'Свежие вакансии',
        'market': 'IT-вакансий, открытых для жителей Казахстана на {day}: {open}, из них в Казахстане: {country}, удалённых: {remote}.',
        'by_profession': 'Открытые вакансии по профессиям',
        'profession_line': 'открыто {open}',
        'top_skills': 'Самые востребованные навыки',
        'professions': 'Открытые IT-вакансии в Казахстане по профессиям на {day}.',
        'professions_line': 'открытых вакансий: {open}',
        'professions_skills': 'главные навыки: {skills}',
        'juniors': 'IT-вакансий, открытых для джуниоров в Казахстане на {day}: {junior} из {open}, из них в Казахстане: {country}, удалённых: {remote}.',
        'juniors_by_profession': 'Вакансии для джуниоров по профессиям',
        'juniors_line': '{junior} из {open} открытых',
        'juniors_skills': 'Какие навыки требуют от джуниоров',
        'profession': 'Вакансий «{name}», открытых для жителей Казахстана на {day}: {open}, из них для джуниоров: {junior}.',
        'profession_skills': 'Какие навыки требуют в вакансиях «{name}»',
        'salary': 'Зарплата: {money}.',
        'names': {'market': 'IT-вакансии, доступные из Казахстана', 'professions': 'IT-профессии в Казахстане',
                  'juniors': 'IT-вакансии для джуниоров в Казахстане', 'profession': '{name}: вакансии в Казахстане'},
        'dataset': 'Ежедневный подсчёт: {name}, с требуемыми навыками и указанными зарплатами, по данным hh.kz, freehire.me, Himalayas и Remote OK.',
    },
    'kk': {
        'label': 'Нарық сандары',
        'money': 'айына {median} {currency} (жалақысы көрсетілген {count} бос орынның медианасы)',
        'skill': '{name}: бос орындардың {share}%',
        'latest': 'Соңғы бос орындар',
        'market': '{day} Қазақстан тұрғындары үшін {open} IT бос орны ашық болды: Қазақстанда {country} және қашықтан {remote}.',
        'by_profession': 'Мамандықтар бойынша ашық бос орындар',
        'profession_line': '{open} ашық',
        'top_skills': 'Ең көп сұралатын дағдылар',
        'professions': '{day} мамандықтар бойынша Қазақстандағы ашық IT бос орындары.',
        'professions_line': '{open} ашық бос орын',
        'professions_skills': 'негізгі дағдылар: {skills}',
        'juniors': '{day} Қазақстандағы {open} ашық IT бос орнының {junior} джуниорларға ашық болды: Қазақстанда {country} және қашықтан {remote}.',
        'juniors_by_profession': 'Мамандықтар бойынша джуниорларға арналған бос орындар',
        'juniors_line': '{open} ашықтың {junior}',
        'juniors_skills': 'Джуниорлардан қандай дағдылар талап етіледі',
        'profession': '{day} Қазақстан тұрғындары үшін «{name}» бойынша {open} бос орын ашық болды; оның {junior} джуниорларға ашық.',
        'profession_skills': '«{name}» бос орындарында қандай дағдылар талап етіледі',
        'salary': 'Жалақы: {money}.',
        'names': {'market': 'Қазақстаннан қолжетімді IT бос орындары', 'professions': 'Қазақстандағы IT мамандықтары',
                  'juniors': 'Қазақстандағы джуниорларға арналған IT бос орындары', 'profession': '{name}: Қазақстандағы бос орындар'},
        'dataset': 'Күнделікті есеп: {name}, талап етілетін дағдылар мен көрсетілген жалақылар, hh.kz, freehire.me, Himalayas және Remote OK деректері бойынша.',
    },
}


def split_language(page: str) -> tuple[str, str]:
    """'ru/market' -> ('ru', 'market'); 'kk' -> ('kk', ''); 'market' -> ('en', 'market')."""
    head, _, rest = page.partition('/')
    return (head, rest) if head in {'ru', 'kk'} else ('en', page)


def _number(value: int, lang: str) -> str:
    return f'{value:,}' if lang == 'en' else f'{value:,}'.replace(',', ' ')


def _money(group: dict | None, text: dict, lang: str) -> str:
    if not group:
        return ''
    return text['money'].format(median=_number(group['median'], lang), currency=group['currency'], count=_number(group['count'], lang))


def _skill_list(rows: list[dict], heading: str, text: dict) -> str:
    counts = Counter(skill for row in rows for skill in set(row.get('skills') or []))
    if not counts:
        return ''
    total = len(rows)
    items = ''.join(f'<li>{html.escape(text["skill"].format(name=skill_label(skill), share=round(100 * count / total)))}</li>'
                    for skill, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:LISTED])
    return f'<h2>{html.escape(heading)}</h2><ul>{items}</ul>'


def _vacancies(rows: list[dict], text: dict) -> str:
    items = []
    for row in rows[:LISTED]:
        company = f" — {html.escape(row['company'])}" if row.get('company') else ''
        items.append(f'<li><a href="{html.escape(row["url"], quote=True)}" rel="nofollow noopener">'
                     f'{html.escape(row["title"])}</a>{company}</li>')
    return f'<h2>{html.escape(text["latest"])}</h2><ul>{"".join(items)}</ul>' if items else ''


def summary(page: str, postings: Iterable[dict], country: str = 'KZ') -> tuple[str, dict] | None:
    """(HTML block, JSON-LD Dataset) for a public page, or None for pages without market figures.
    `postings`: MarketVacancies.open_postings(None), newest first."""
    lang, base = split_language(page)
    text = TEXT[lang]
    prefix = '' if lang == 'en' else f'/{lang}'
    rows = distinct_postings(postings)
    latest = market_day(max(row['last_seen_at'] for row in rows)) if rows else None
    month = MONTHS[lang][latest.month - 1] if latest else ''
    day = '' if latest is None else {
        'en': f'{latest.day} {month} {latest.year}', 'ru': f'{latest.day} {month} {latest.year} года',
        'kk': f'{latest.year} жылғы {latest.day} {month}'}[lang]

    def count(value: int) -> str:
        return _number(value, lang)

    def name(profession: str) -> str:
        return local_name(profession, lang)

    def salary(group: dict | None) -> str:
        money = _money(group, text, lang)
        return ' ' + html.escape(text['salary'].format(money=money)) if money else ''

    if base == 'market':
        overview = [item for item in professions_overview(rows) if item['open']]
        in_country = sum(row.get('location_country') == country for row in rows)
        lines = ''.join(f'<li><a href="{prefix}/professions/{item["slug"]}">{html.escape(name(item["profession"]))}</a>: '
                        + html.escape(text['profession_line'].format(open=count(item['open'])))
                        + (f'; {html.escape(_money(item["salary"], text, lang))}' if item['salary'] else '') + '</li>'
                        for item in overview)
        body = (f'<p>{html.escape(text["market"].format(day=day, open=count(len(rows)), country=count(in_country), remote=count(len(rows) - in_country)))}</p>'
                f'<h2>{html.escape(text["by_profession"])}</h2><ul>{lines}</ul>'
                + _skill_list(rows, text['top_skills'], text) + _vacancies(rows, text))
        title = text['names']['market']
    elif base == 'professions':
        lines = ''.join(f'<li><a href="{prefix}/professions/{item["slug"]}">{html.escape(name(item["profession"]))}</a>: '
                        + html.escape(text['professions_line'].format(open=count(item['open'])))
                        + (f'; {html.escape(text["professions_skills"].format(skills=", ".join(skill_label(s) for s in item["top_skills"])))}'
                           if item['top_skills'] else '') + '</li>' for item in professions_overview(rows) + languages_overview(rows))
        body = f'<p>{html.escape(text["professions"].format(day=day))}</p><ul>{lines}</ul>'
        title = text['names']['professions']
    elif base == 'juniors':
        juniors = junior_market(rows, country)
        junior_rows = [row for row in rows if is_junior(row)]
        top = ''.join(f'<li>{html.escape(name(item["profession"]))}: '
                      f'{html.escape(text["juniors_line"].format(junior=count(item["junior"]), open=count(item["open"])))}</li>'
                      for item in juniors['professions'][:LISTED] if item['junior'])
        body = (f'<p>{html.escape(text["juniors"].format(day=day, junior=count(juniors["junior"]), open=count(juniors["open"]), country=count(juniors["in_country"]), remote=count(juniors["remote"])))}'
                + salary((juniors['salary']['groups'] or [None])[0]) + '</p>'
                + (f'<h2>{html.escape(text["juniors_by_profession"])}</h2><ul>{top}</ul>' if top else '')
                + _skill_list(junior_rows, text['juniors_skills'], text) + _vacancies(junior_rows, text))
        title = text['names']['juniors']
    elif base.startswith('professions/') and base.split('/', 1)[1] in PAGES_BY_SLUG:
        profession = PAGES_BY_SLUG[base.split('/', 1)[1]]
        mine = [row for row in rows if is_counted_as(row, profession)]
        local = name(profession)
        body = (f'<p>{html.escape(text["profession"].format(day=day, open=count(len(mine)), name=local, junior=count(sum(is_junior(row) for row in mine))))}'
                + salary((salary_summary(mine)['groups'] or [None])[0]) + '</p>'
                + _skill_list(mine, text['profession_skills'].format(name=local), text) + _vacancies(mine, text))
        title = text['names']['profession'].format(name=local)
    else:
        return None
    block = f'<section class="marketSummary" aria-label="{html.escape(text["label"], quote=True)}">{body}</section>'
    dataset = {
        '@context': 'https://schema.org', '@type': 'Dataset', 'name': title, 'inLanguage': lang,
        'description': text['dataset'].format(name=title),
        'url': f'{ORIGIN}/{page}', 'isAccessibleForFree': True, 'spatialCoverage': 'Kazakhstan',
        'temporalCoverage': latest.isoformat() if latest else None,
        'creator': {'@type': 'Organization', 'name': 'CareerFlow', 'url': ORIGIN},
        'license': f'{ORIGIN}/terms',
    }
    return block, dataset
