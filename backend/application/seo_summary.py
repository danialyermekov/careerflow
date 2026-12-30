"""Live market figures written into the public pages' HTML, so search engines that do not run JavaScript see the
numbers, skills and vacancies, not only the page shell. The React app replaces this block when it starts.

Pages exist in English (no prefix), Russian (/ru/...) and Kazakh (/kk/...); the block is written in the page's language.
It is built from the open postings behind /market/professions and /market/juniors, reposts counted once, so it can
differ by a few vacancies from a figure the page computes its own way.
"""
import html
import re
from collections import Counter
from collections.abc import Iterable

from application.city_pages import CITY_PAGES, MARKET_OF_CITY, cities_overview, city_name, city_overview, city_postings
from application.junior_market import junior_market
from application.profession_pages import PAGES_BY_SLUG, languages_overview, professions_overview, salary_summary
from application.salary_page import salaries_overview
from application.skill_pages import SKILLS_BY_SLUG, skill_overview, skills_overview
from application.telegram_bot import local_name
from domain.languages import LANGUAGES, is_counted_as
from domain.postings import COUNTRY_NAMES, distinct_postings, is_junior, market_day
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
        'skills': 'On {day}, {open} IT vacancies were open to residents of Kazakhstan. How many of them ask for each skill:',
        'skills_line': '{open} open vacancies ({share}%)',
        'one_skill': 'On {day}, {open} of {total} IT vacancies open to residents of Kazakhstan asked for {name}: {country} in Kazakhstan and {remote} remote; {junior} of them were open to juniors.',
        'one_skill_professions': 'Who is asked for {name}',
        'one_skill_with': 'Skills asked for along with {name}',
        'cities': 'Open IT vacancies by city of {place} on {day}: {open} in the whole country.',
        'places': {'KZ': 'Kazakhstan', 'RU': 'Russia'},
        'one_city': '{name}: {open} open IT vacancies on {day}, {share}% of those located in {place}. Open to juniors: {junior}, hybrid: {hybrid}, remote: {remote}.',
        'city_professions': '{name}: open IT vacancies by profession',
        'city_skills': '{name}: skills IT vacancies ask for',
        'salaries': 'What open IT vacancies available from Kazakhstan state on {day}. {stated} of {open} state a monthly or annual salary in tenge.',
        'salaries_line': '{money}; half of them from {low} to {high}',
        'salaries_levels': 'Median by level',
        'salary': 'Salary: {money}.',
        'names': {'market': 'IT vacancies open to Kazakhstan', 'professions': 'IT professions in Kazakhstan',
                  'juniors': 'Junior IT vacancies in Kazakhstan', 'profession': '{name} vacancies in Kazakhstan',
                  'skills': 'IT skills in vacancies open to Kazakhstan', 'skill': 'vacancies in Kazakhstan that ask for {name}',
                  'cities': 'IT vacancies by city of {place}', 'city': 'IT vacancies in {name}',
                  'salaries': 'IT salaries in vacancies open to Kazakhstan'},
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
        'skills': 'IT-вакансий, открытых для жителей Казахстана на {day}: {open}. Сколько из них требуют каждый навык:',
        'skills_line': 'открытых вакансий: {open} ({share}%)',
        'one_skill': '{name} требуют {open} из {total} IT-вакансий, открытых для жителей Казахстана на {day}: в Казахстане {country}, удалённых {remote}; джуниорам открыто {junior}.',
        'one_skill_professions': 'У кого просят {name}',
        'one_skill_with': 'Что просят вместе с {name}',
        'cities': 'Открытые IT-вакансии по городам {place} на {day}, всего в стране: {open}.',
        'places': {'KZ': 'Казахстана', 'RU': 'России'},
        'one_city': '{name}: открытых IT-вакансий на {day} {open}, это {share}% всех вакансий в городах и регионах {place}. Для джуниоров: {junior}, гибридных: {hybrid}, удалённых: {remote}.',
        'city_professions': '{name}: открытые IT-вакансии по профессиям',
        'city_skills': '{name}: какие навыки требуют в IT-вакансиях',
        'salaries': 'Какие зарплаты указывают в открытых IT-вакансиях, доступных из Казахстана, на {day}. Месячная или годовая зарплата в тенге указана в {stated} из {open}.',
        'salaries_line': '{money}; средняя половина от {low} до {high}',
        'salaries_levels': 'Медиана по уровням',
        'salary': 'Зарплата: {money}.',
        'names': {'market': 'IT-вакансии, доступные из Казахстана', 'professions': 'IT-профессии в Казахстане',
                  'juniors': 'IT-вакансии для джуниоров в Казахстане', 'profession': '{name}: вакансии в Казахстане',
                  'skills': 'IT-навыки в вакансиях, доступных из Казахстана', 'skill': 'вакансии в Казахстане, где требуют {name}',
                  'cities': 'IT-вакансии по городам {place}', 'city': '{name}: IT-вакансии',
                  'salaries': 'Зарплаты в IT-вакансиях, доступных из Казахстана'},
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
        'skills': '{day} Қазақстан тұрғындары үшін {open} IT бос орны ашық болды. Әр дағдыны қаншасы талап етеді:',
        'skills_line': '{open} ашық бос орын ({share}%)',
        'one_skill': '{day} Қазақстан тұрғындарына ашық {total} IT бос орнының {open} {name} білуді талап етті: Қазақстанда {country}, қашықтан {remote}; оның {junior} джуниорларға ашық.',
        'one_skill_professions': '{name} кімнен талап етіледі',
        'one_skill_with': '{name} қатар талап етілетін дағдылар',
        'cities': '{day} {place} қалалары бойынша ашық IT бос орындары, бүкіл ел бойынша: {open}.',
        'places': {'KZ': 'Қазақстан', 'RU': 'Ресей'},
        'one_city': '{name}: {day} {open} IT бос орны ашық, бұл {place} бойынша барлық бос орындардың {share}%. Джуниорларға: {junior}, гибридті: {hybrid}, қашықтан: {remote}.',
        'city_professions': '{name}: мамандықтар бойынша ашық IT бос орындары',
        'city_skills': '{name}: IT бос орындарында талап етілетін дағдылар',
        'salaries': '{day} Қазақстаннан қолжетімді ашық IT бос орындарында көрсетілген жалақылар. {open} бос орынның {stated} айлық немесе жылдық жалақыны теңгемен көрсетеді.',
        'salaries_line': '{money}; ортаңғы жартысы {low} мен {high} аралығында',
        'salaries_levels': 'Деңгейлер бойынша медиана',
        'salary': 'Жалақы: {money}.',
        'names': {'market': 'Қазақстаннан қолжетімді IT бос орындары', 'professions': 'Қазақстандағы IT мамандықтары',
                  'juniors': 'Қазақстандағы джуниорларға арналған IT бос орындары', 'profession': '{name}: Қазақстандағы бос орындар',
                  'skills': 'Қазақстаннан қолжетімді бос орындардағы IT дағдылары', 'skill': 'Қазақстандағы {name} талап етілетін бос орындар',
                  'cities': '{place} қалаларындағы IT бос орындары', 'city': '{name}: IT бос орындары',
                  'salaries': 'Қазақстаннан қолжетімді IT бос орындарындағы жалақылар'},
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


def percent(share: float | None) -> str:
    """A share without its sign, as the pages show it: a few vacancies of thousands are not 0%."""
    return '<1' if share and share < 0.005 else str(round(100 * (share or 0)))


def _skill_list(rows: list[dict], heading: str, text: dict, lang: str) -> str:
    counts = Counter(skill for row in rows for skill in set(row.get('skills') or []))
    if not counts:
        return ''
    total = len(rows)
    items = ''.join(f'<li>{html.escape(text["skill"].format(name=skill_label(skill, lang), share=percent(count / total)))}</li>'
                    for skill, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:LISTED])
    return f'<h2>{html.escape(heading)}</h2><ul>{items}</ul>'


def _vacancies(rows: list[dict], text: dict) -> str:
    items = []
    for row in rows[:LISTED]:
        company = f" — {html.escape(row['company'])}" if row.get('company') else ''
        items.append(f'<li><a href="{html.escape(row["url"], quote=True)}" rel="nofollow noopener">'
                     f'{html.escape(row["title"])}</a>{company}</li>')
    return f'<h2>{html.escape(text["latest"])}</h2><ul>{"".join(items)}</ul>' if items else ''


def market_of(page: str) -> str:
    """The market a page counts: a city's own, Kazakhstan's for the others."""
    kind, _, slug = split_language(page)[1].partition('/')
    return MARKET_OF_CITY.get(slug, 'KZ') if kind == 'cities' else 'KZ'


THIN = 10  # a page about fewer open postings than this says too little to be worth a search result


def thin_pages(rows: list[dict], country: str) -> frozenset[str]:
    """The addresses, without the language, of the skill, language and city pages that hold almost nothing today.
    None of them when there are no postings at all: that is a failed collection, not a small market."""
    if not rows:
        return frozenset()
    pages = {f'cities/{item["city"]}': item['open'] for item in cities_overview(rows, country)['items']}
    if country == 'KZ':  # the only market these pages show to a search engine
        pages |= {f'skills/{item["slug"]}': item['open'] for item in skills_overview(rows)['items']}
        pages |= {f'professions/{item["slug"]}': item['open'] for item in professions_overview(rows, names=LANGUAGES)}
    return frozenset(page for page, count in pages.items() if count < THIN)


def _in_sentence(name: str, lang: str) -> str:
    """A tool's name stands in any Russian sentence as it is; an ordinary word ("Сети") would need its case."""
    return f'навык «{name}»' if lang == 'ru' and re.search('[а-яё]', name, re.IGNORECASE) else name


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
        overview = [item for item in professions_overview(rows, country=country) if item['open']]
        in_country = sum(row.get('location_country') == country for row in rows)
        lines = ''.join(f'<li><a href="{prefix}/professions/{item["slug"]}">{html.escape(name(item["profession"]))}</a>: '
                        + html.escape(text['profession_line'].format(open=count(item['open'])))
                        + (f'; {html.escape(_money(item["salary"], text, lang))}' if item['salary'] else '') + '</li>'
                        for item in overview)
        body = (f'<p>{html.escape(text["market"].format(day=day, open=count(len(rows)), country=count(in_country), remote=count(len(rows) - in_country)))}</p>'
                f'<h2>{html.escape(text["by_profession"])}</h2><ul>{lines}</ul>'
                + _skill_list(rows, text['top_skills'], text, lang) + _vacancies(rows, text))
        title = text['names']['market']
    elif base == 'professions':
        lines = ''.join(f'<li><a href="{prefix}/professions/{item["slug"]}">{html.escape(name(item["profession"]))}</a>: '
                        + html.escape(text['professions_line'].format(open=count(item['open'])))
                        + (f'; {html.escape(text["professions_skills"].format(skills=", ".join(skill_label(s, lang) for s in item["top_skills"])))}'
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
                + _skill_list(junior_rows, text['juniors_skills'], text, lang) + _vacancies(junior_rows, text))
        title = text['names']['juniors']
    elif base.startswith('professions/') and base.split('/', 1)[1] in PAGES_BY_SLUG:
        profession = PAGES_BY_SLUG[base.split('/', 1)[1]]
        mine = [row for row in rows if is_counted_as(row, profession)]
        local = name(profession)
        body = (f'<p>{html.escape(text["profession"].format(day=day, open=count(len(mine)), name=local, junior=count(sum(is_junior(row) for row in mine))))}'
                + salary((salary_summary(mine)['groups'] or [None])[0]) + '</p>'
                + _skill_list(mine, text['profession_skills'].format(name=local), text, lang) + _vacancies(mine, text))
        title = text['names']['profession'].format(name=local)
    elif base == 'skills':
        overview = skills_overview(rows)
        lines = ''.join(f'<li><a href="{prefix}/skills/{item["slug"]}">{html.escape(skill_label(item["skill"], lang))}</a>: '
                        + html.escape(text['skills_line'].format(open=count(item['open']), share=percent(item['share']))) + '</li>'
                        for item in overview['items'] if item['open'])
        body = f'<p>{html.escape(text["skills"].format(day=day, open=count(len(rows))))}</p><ul>{lines}</ul>'
        title = text['names']['skills']
    elif base.startswith('skills/') and base.split('/', 1)[1] in SKILLS_BY_SLUG:
        skill = SKILLS_BY_SLUG[base.split('/', 1)[1]]
        label, found = _in_sentence(skill_label(skill, lang), lang), skill_overview(rows, skill, country)
        with_label = label.replace('навык ', 'навыком ', 1)
        by_profession = ''.join(f'<li><a href="{prefix}/professions/{item["slug"]}">{html.escape(name(item["profession"]))}</a>: '
                                + html.escape(text['professions_line'].format(open=count(item['open']))) + '</li>' for item in found['professions'])
        others = ''.join(f'<li>{html.escape(text["skill"].format(name=skill_label(item["skill"], lang), share=percent(item["share"])))}</li>'
                         for item in found['with'])
        body = (f'<p>{html.escape(text["one_skill"].format(day=day, name=label, open=count(found["open"]), total=count(found["total"]), country=count(found["in_country"]), remote=count(found["remote"]), junior=count(found["junior"])))}'
                + salary((found['groups'] or [None])[0]) + '</p>'
                + (f'<h2>{html.escape(text["one_skill_professions"].format(name=label))}</h2><ul>{by_profession}</ul>' if by_profession else '')
                + (f'<h2>{html.escape(text["one_skill_with"].format(name=with_label))}</h2><ul>{others}</ul>' if others else '')
                + _vacancies([row for row in rows if skill in (row.get('skills') or ())], text))
        title = text['names']['skill'].format(name=label)
    elif base == 'salaries':
        pay = salaries_overview(rows, country)

        def line(item: dict) -> str:
            return html.escape(text['salaries_line'].format(money=_money({**item, 'currency': pay['currency']}, text, lang),
                                                            low=count(item['p25']), high=count(item['p75'])))
        by_profession = ''.join(f'<li><a href="{prefix}/professions/{item["slug"]}">{html.escape(name(item["profession"]))}</a>: '
                                f'{line(item["salary"])}</li>' for item in pay['professions'])
        levels = ''.join(f'<li>{level.replace("junior-1-3", "junior + 1–3").capitalize()}: {line(item)}</li>' for level, item in pay['levels'].items() if item)
        body = (f'<p>{html.escape(text["salaries"].format(day=day, open=count(pay["open"]), stated=count(pay["with_salary"])))}</p>'
                + (f'<ul>{by_profession}</ul>' if by_profession else '')
                + (f'<h2>{html.escape(text["salaries_levels"])}</h2><ul>{levels}</ul>' if levels else ''))
        title = text['names']['salaries']
    elif base == 'cities':
        found, place = cities_overview(rows, country), text['places'][country]
        lines = ''.join(f'<li><a href="{prefix}/cities/{item["city"]}">{html.escape(city_name(item["city"], lang))}</a>: '
                        + html.escape(text['skills_line'].format(open=count(item['open']), share=percent(item['share']))) + '</li>'
                        for item in found['items'] if item['open'])
        body = f'<p>{html.escape(text["cities"].format(day=day, place=place, open=count(found["total"])))}</p><ul>{lines}</ul>'
        title = text['names']['cities'].format(place=place)
    elif base.startswith('cities/') and base.split('/', 1)[1] in CITY_PAGES[country]:
        city = base.split('/', 1)[1]
        local, found = city_name(city, lang), city_overview(rows, city)
        mine = city_postings(rows, city)
        formats = {item['format']: count(item['open']) for item in found['formats']}
        by_profession = ''.join(f'<li><a href="{prefix}/professions/{item["slug"]}">{html.escape(name(item["profession"]))}</a>: '
                                + html.escape(text['professions_line'].format(open=count(item['open']))) + '</li>' for item in found['professions'])
        body = (f'<p>{html.escape(text["one_city"].format(name=local, day=day, open=count(found["open"]), share=percent(found["share"]), place=text["places"][country], junior=count(found["junior"]), hybrid=formats["hybrid"], remote=formats["remote"]))}'
                + salary((found['groups'] or [None])[0]) + '</p>'
                + (f'<h2>{html.escape(text["city_professions"].format(name=local))}</h2><ul>{by_profession}</ul>' if by_profession else '')
                + _skill_list(mine, text['city_skills'].format(name=local), text, lang) + _vacancies(mine, text))
        title = text['names']['city'].format(name=local)
    else:
        return None
    block = f'<section class="marketSummary" aria-label="{html.escape(text["label"], quote=True)}">{body}</section>'
    dataset = {
        '@context': 'https://schema.org', '@type': 'Dataset', 'name': title, 'inLanguage': lang,
        'description': text['dataset'].format(name=title),
        'url': f'{ORIGIN}/{page}', 'isAccessibleForFree': True, 'spatialCoverage': COUNTRY_NAMES[country],
        'temporalCoverage': latest.isoformat() if latest else None,
        'creator': {'@type': 'Organization', 'name': 'CareerFlow', 'url': ORIGIN},
        'license': f'{ORIGIN}/terms',
    }
    return block, dataset
