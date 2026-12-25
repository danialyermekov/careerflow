"""1200x630 Open Graph preview PNGs for the home page, /juniors, /salaries, /skills, /cities and every /professions/<slug>
page, in the three languages of the site: 'juniors' is the English card, 'ru-juniors' and 'kk-juniors' are its translations.

Built from the same visual tokens as ingestion/digest_card.py (and frontend/src/index.css) and photographed by
headless Chromium (Playwright, installed with the `digest` extra). Stored in Postgres (`careerflow.og_images`) by
the weekly telegram-digest workflow and served from GET /og/<slug>.png, falling back to careerflow-og.png when a
card has not been generated yet.
"""
import argparse
import base64
import html
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from application.city_pages import cities_overview, city_name
from application.junior_market import junior_market
from application.profession_pages import PAGES_BY_SLUG, salary_summary
from application.salary_page import salaries_overview
from application.skill_pages import skills_overview
from application.telegram_bot import local_name
from domain.languages import is_counted_as
from domain.postings import distinct_postings, is_fresh, market_day
from domain.skill_labels import skill_label

COUNTRY = 'KZ'
OPEN_WINDOW = timedelta(days=30)
WIDTH, HEIGHT = 1200, 630
SKILLS_SHOWN = 6
PROFESSIONS_SHOWN = 6
CITIES_SHOWN = 6
HOME_SLUG = 'home'
CARD_SAMPLE = 10  # salaries a profession needs to be named among the best paid: a picture has no room for the sample
JOIN = '\u2060'  # no line break beside the dash of a range
CURRENCY_SIGNS = {'KZT': '₸', 'RUB': '₽', 'USD': '$', 'EUR': '€'}
MARK = Path(__file__).parents[2] / 'frontend/public/icon-192.png'

TEXT = {
    'en': {
        'kicker': 'CareerFlow · Kazakhstan IT job market', 'updated': 'Updated {day}', 'daily': 'Updated daily',
        'no_salary': 'Too few open postings state a salary to show a fair median.',
        'salary': 'Stated salary', 'median': 'a month, median · middle half {p25}–{p75}', 'sample': 'From {count} postings in {currency}',
        'places': '{country} in Kazakhstan · {remote} remote', 'open': 'Open vacancies', 'open_junior': 'Open for juniors',
        'skills': 'Top skills asked for', 'no_skills': 'No skill breakdown yet.', 'professions': 'Where most vacancies are',
        'home': 'Which IT profession fits your stack', 'home_note': 'Your skills against the vacancies open to candidates in Kazakhstan',
        'juniors': 'IT vacancies for juniors', 'juniors_note': 'Entry-level tech jobs open to candidates in Kazakhstan',
        'profession_note': 'Open vacancies and stated salaries for candidates in Kazakhstan',
        'salaries': 'IT salaries in Kazakhstan', 'salaries_note': 'What open vacancies state, by profession, level, skill and city',
        'best_paid': 'Best-paid professions, median a month', 'skills_page': 'Skills IT vacancies ask for',
        'skills_note': 'Counted over every vacancy open to candidates in Kazakhstan', 'share': 'Share of vacancies',
        'cities': 'IT vacancies by city of Kazakhstan', 'cities_note': 'Who is wanted in each city and what it pays', 'cities_bars': 'Open vacancies in the city',
        'months': ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'),
    },
    'ru': {
        'kicker': 'CareerFlow · рынок IT в Казахстане', 'updated': 'Обновлено {day}', 'daily': 'Обновляется каждый день',
        'no_salary': 'Зарплату указывают слишком мало вакансий, чтобы показать честную медиану.',
        'salary': 'Зарплата в вакансиях', 'median': 'в месяц, медиана · средняя половина {p25}–{p75}', 'sample': 'По {count} вакансиям в {currency}',
        'places': '{country} в Казахстане · {remote} удалённо', 'open': 'Открытые вакансии', 'open_junior': 'Открыто для джуниоров',
        'skills': 'Какие навыки требуют', 'no_skills': 'Разбивки по навыкам пока нет.', 'professions': 'Где больше всего вакансий',
        'home': 'Какая IT-профессия ближе к вашему стеку', 'home_note': 'Ваши навыки против вакансий, доступных из Казахстана',
        'juniors': 'IT-вакансии для джуниоров', 'juniors_note': 'Начальный уровень, доступно кандидатам из Казахстана',
        'profession_note': 'Открытые вакансии и зарплаты для кандидатов из Казахстана',
        'salaries': 'Зарплаты в IT в Казахстане', 'salaries_note': 'Что указывают в открытых вакансиях: по профессиям, уровням, навыкам и городам',
        'best_paid': 'Где платят больше, медиана в месяц', 'skills_page': 'Какие навыки требуют в IT-вакансиях',
        'skills_note': 'По всем вакансиям, доступным из Казахстана', 'share': 'Доля вакансий',
        'cities': 'IT-вакансии по городам Казахстана', 'cities_note': 'Кто нужен в каждом городе и сколько платят', 'cities_bars': 'Открытые вакансии в городе',
        'months': ('янв', 'фев', 'мар', 'апр', 'мая', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'),
    },
    'kk': {
        'kicker': 'CareerFlow · Қазақстандағы IT нарығы', 'updated': '{day} жаңартылды', 'daily': 'Күн сайын жаңартылады',
        'no_salary': 'Әділ медиананы көрсету үшін жалақыны көрсеткен бос орындар тым аз.',
        'salary': 'Бос орындардағы жалақы', 'median': 'айына, медиана · ортаңғы жартысы {p25}–{p75}', 'sample': '{currency} валютасындағы {count} бос орын бойынша',
        'places': '{country} Қазақстанда · {remote} қашықтан', 'open': 'Ашық бос орындар', 'open_junior': 'Джуниорларға ашық',
        'skills': 'Қандай дағдылар талап етіледі', 'no_skills': 'Дағдылар бойынша дерек әзірге жоқ.', 'professions': 'Бос орын ең көп мамандықтар',
        'home': 'Қай IT мамандығы сіздің стекке жақын', 'home_note': 'Дағдыларыңыз бен Қазақстаннан қолжетімді бос орындар',
        'juniors': 'Джуниорларға арналған IT бос орындар', 'juniors_note': 'Бастапқы деңгей, Қазақстандағы кандидаттарға ашық',
        'profession_note': 'Қазақстандағы кандидаттарға ашық бос орындар мен жалақылар',
        'salaries': 'Қазақстандағы IT жалақылары', 'salaries_note': 'Ашық бос орындарда көрсетілген: мамандық, деңгей, дағды және қала бойынша',
        'best_paid': 'Көбірек төленетін мамандықтар, айлық медиана', 'skills_page': 'IT бос орындарында талап етілетін дағдылар',
        'skills_note': 'Қазақстаннан қолжетімді барлық бос орын бойынша', 'share': 'Бос орындардағы үлесі',
        'cities': 'Қазақстан қалалары бойынша IT бос орындары', 'cities_note': 'Әр қалада кім қажет және қанша төленеді', 'cities_bars': 'Қаладағы ашық бос орындар',
        'months': ('қаң', 'ақп', 'нау', 'сәу', 'мам', 'мау', 'шіл', 'там', 'қыр', 'қаз', 'қар', 'жел'),
    },
}

STYLE = '''
:root { --bg:#FAFAFA; --panel:#FFFFFF; --panel-strong:#F4F4F5; --border:#E4E4E7; --text:#09090B; --text-soft:#52525B;
  --text-3:#56565E; --data-positive:#16A34A; }
* { box-sizing:border-box; }
html, body { margin:0; padding:0; width:%(width)dpx; height:%(height)dpx; overflow:hidden; background:var(--bg); }
body { padding:48px 56px 40px; font-family:Inter, "Segoe UI", Arial, sans-serif; color:var(--text);
  display:flex; flex-direction:column; justify-content:space-between; -webkit-font-smoothing:antialiased; }
.metric, .share { font-variant-numeric:tabular-nums; }
.kicker { font-size:18px; font-weight:500; color:var(--text-3); display:flex; align-items:center; gap:12px; }
.mark { width:32px; height:32px; border-radius:7px; }
h1 { margin:12px 0 6px; font-size:44px; font-weight:650; letter-spacing:-.025em; line-height:1.1; }
.subtitle { font-size:19px; color:var(--text-soft); margin:0; }
.grid-2 { display:grid; grid-template-columns:1fr 1fr; gap:24px; align-items:stretch; }
.grid-juniors { display:grid; grid-template-columns:1fr 1.15fr; gap:24px; align-items:stretch; }
.stack { display:flex; flex-direction:column; gap:16px; }
.card { border:1px solid var(--border); border-radius:14px; background:var(--panel); padding:26px 30px;
  display:flex; flex-direction:column; justify-content:center; }
.grid-juniors .stack .card { padding:18px 26px; }
.card-top { justify-content:flex-start; }
.label { font-size:15px; font-weight:550; color:var(--text-3); text-transform:none; margin-bottom:10px; }
.metric { font-size:56px; font-weight:650; letter-spacing:-.03em; line-height:1.05; }
.metric-md { font-size:44px; font-weight:650; letter-spacing:-.025em; line-height:1.08; }
.note { font-size:16px; color:var(--text-soft); line-height:1.45; margin-top:10px; }
.note-muted { font-size:16px; color:var(--text-3); line-height:1.45; margin-top:4px; }
.skills { margin:6px 0 0; padding:0; list-style:none; }
.skills li { display:grid; grid-template-columns:156px 1fr 56px; align-items:center; gap:14px; padding:10px 0;
  border-top:1px solid var(--border); font-size:17px; }
.skills li:first-child { border-top:0; padding-top:4px; }
.skills b { font-weight:550; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.track { height:9px; border-radius:5px; background:var(--panel-strong); overflow:hidden; }
.skills-wide li { grid-template-columns:270px 1fr 56px; }
.skills-money li { grid-template-columns:236px 1fr 116px; }
.track i { display:block; height:100%%; border-radius:5px; background:var(--text-3); }
.share { text-align:right; font-weight:600; color:var(--text); }
.footer { display:flex; justify-content:space-between; align-items:center; font-size:16px; color:var(--text-3);
  border-top:1px solid var(--border); padding-top:18px; }
.brand { font-weight:600; color:var(--text); }
'''


def _count(value: float) -> str:
    return f'{round(value):,}'.replace(',', '\u202f')


def _day(value: date | str | None, lang: str = 'en') -> str:
    if isinstance(value, str):
        try:
            value = date.fromisoformat(value)
        except ValueError:
            return ''
    if not isinstance(value, date):
        return ''
    return f'{value.day} {TEXT[lang]["months"][value.month - 1]} {value.year}'


def card_slug(slug: str, lang: str) -> str:
    return slug if lang == 'en' else f'{lang}-{slug}'


def _mark() -> str:
    # The mark is inlined because the card is drawn from a string and has no address to load files from.
    return f'<img class="mark" alt="" src="data:image/png;base64,{base64.b64encode(MARK.read_bytes()).decode()}">' if MARK.is_file() else ''


def _open_block(text: dict, label: str, metric: str, count: int, data: dict) -> str:
    places = text['places'].format(country=_count(data.get('in_country', 0)), remote=_count(data.get('remote', 0)))
    return (f'<section class="card"><div class="label">{label}</div><div class="{metric}">{_count(count)}</div>'
            f'<div class="note">{places}</div></section>')


def _salary_block(text: dict, salary: dict | None, compact: bool = False) -> str:
    esc = html.escape
    groups = (salary or {}).get('groups') or []
    if not groups:
        body = f'<div class="note-muted">{text["no_salary"]}</div>'
    else:
        group = groups[0]
        sign = esc(str(CURRENCY_SIGNS.get(group['currency'], group['currency'])))
        body = (f'<div class="{"metric-md" if compact else "metric"}">{_count(group["median"])} {sign}</div>'
                f'<div class="note">{text["median"].format(p25=_count(group["p25"]) + JOIN, p75=JOIN + _count(group["p75"]))}<br>'
                f'{text["sample"].format(count=_count(group["count"]), currency=sign)}</div>')
    return f'<section class="card"><div class="label">{text["salary"]}</div>{body}</section>'


def _bars(label: str, rows: list[tuple[str, float, str]], empty: str = '', layout: str = '') -> str:
    """A titled list of bars, each measured against the longest one."""
    top = max((value for _, value, _ in rows), default=0) or 1
    items = ''.join(f'<li><b>{html.escape(name)}</b><span class="track"><i style="width:{value / top * 100:.0f}%"></i></span>'
                    f'<span class="share">{shown}</span></li>' for name, value, shown in rows)
    body = f'<ul class="skills{f" skills-{layout}" if layout else ""}">{items}</ul>' if items else f'<div class="note-muted">{empty}</div>'
    return f'<section class="card card-top"><div class="label">{label}</div>{body}</section>'


def _document(lang: str, title: str, subtitle: str, body: str, path: str, updated: date | str | None) -> str:
    esc = html.escape
    text = TEXT[lang]
    stamp = _day(updated, lang)
    right = text['updated'].format(day=esc(stamp)) if stamp else text['daily']
    address = path if lang == 'en' else f'/{lang}{path}'
    return (f'<!DOCTYPE html><html lang="{lang}"><head><meta charset="utf-8">'
            '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
            '<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400..700&display=swap" rel="stylesheet">'
            f'<style>{STYLE % {"width": WIDTH, "height": HEIGHT}}</style></head><body>'
            f'<header><div class="kicker">{_mark()}{text["kicker"]}</div>'
            f'<h1>{esc(title)}</h1><p class="subtitle">{esc(subtitle)}</p></header>'
            f'<main>{body}</main>'
            f'<footer class="footer"><span class="brand">careerflow.live{esc(address)}</span><span>{right}</span></footer>'
            '</body></html>')


def home_html(data: dict, lang: str = 'en') -> str:
    """1200x630 Open Graph HTML card for the home page."""
    text = TEXT[lang]
    professions = [(local_name(name, lang), count, _count(count)) for name, count in data['professions'][:PROFESSIONS_SHOWN]]
    body = (f'<div class="grid-juniors">{_open_block(text, text["open"], "metric", data["open"], data)}'
            f'{_bars(text["professions"], professions, layout="wide")}</div>')
    return _document(lang, text['home'], text['home_note'], body, '', data.get('updated'))


def juniors_html(data: dict, lang: str = 'en') -> str:
    """1200x630 Open Graph HTML card for /juniors."""
    text = TEXT[lang]
    skills = [(skill_label(row['skill'], lang), row['share'], f'{round(row["share"] * 100)}%') for row in (data.get('skills') or [])[:SKILLS_SHOWN]]
    body = (f'<div class="grid-juniors"><div class="stack">{_open_block(text, text["open_junior"], "metric-md", data.get("junior", 0), data)}'
            f'{_salary_block(text, data.get("salary"), compact=True)}</div>{_bars(text["skills"], skills, text["no_skills"])}</div>')
    return _document(lang, text['juniors'], text['juniors_note'], body, '/juniors', data.get('updated'))


def salaries_html(data: dict, lang: str = 'en') -> str:
    """1200x630 Open Graph HTML card for /salaries; `data`: application.salary_page."""
    text = TEXT[lang]
    sign = CURRENCY_SIGNS.get(data['currency'], data['currency'])
    best = [(local_name(row['profession'], lang), row['salary']['median'], f'{_count(row["salary"]["median"])} {sign}')
            for row in data['professions'] if row['salary']['count'] >= CARD_SAMPLE][:PROFESSIONS_SHOWN]
    groups = [{'currency': data['currency'], **data['salary']}] if data['salary'] else []
    body = f'<div class="grid-juniors">{_salary_block(text, {"groups": groups}, compact=True)}{_bars(text["best_paid"], best, text["no_salary"], layout="money")}</div>'
    return _document(lang, text['salaries'], text['salaries_note'], body, '/salaries', data.get('updated'))


def skills_html(data: dict, skills: list[dict], lang: str = 'en') -> str:
    """1200x630 Open Graph HTML card for /skills; `skills`: the items of application.skill_pages.skills_overview."""
    text = TEXT[lang]
    rows = [(skill_label(row['skill'], lang), row['share'], f'{round(row["share"] * 100)}%') for row in skills[:SKILLS_SHOWN] if row['open']]
    body = f'<div class="grid-juniors">{_open_block(text, text["open"], "metric", data["open"], data)}{_bars(text["share"], rows, text["no_skills"])}</div>'
    return _document(lang, text['skills_page'], text['skills_note'], body, '/skills', data.get('updated'))


def cities_html(data: dict, cities: list[dict], lang: str = 'en') -> str:
    """1200x630 Open Graph HTML card for /cities; `cities`: the items of application.city_pages.cities_overview."""
    text = TEXT[lang]
    rows = [(city_name(row['city'], lang), row['open'], _count(row['open'])) for row in cities[:CITIES_SHOWN] if row['open']]
    body = f'<div class="grid-juniors">{_open_block(text, text["open"], "metric", data["open"], data)}{_bars(text["cities_bars"], rows, layout="wide")}</div>'
    return _document(lang, text['cities'], text['cities_note'], body, '/cities', data.get('updated'))


def profession_html(profession: str, slug: str, data: dict, lang: str = 'en') -> str:
    """1200x630 Open Graph HTML card for /professions/<slug>."""
    text = TEXT[lang]
    body = f'<div class="grid-2">{_open_block(text, text["open"], "metric", data.get("open", 0), data)}{_salary_block(text, data.get("salary"))}</div>'
    return _document(lang, local_name(profession, lang), text['profession_note'], body, f'/professions/{slug}', data.get('updated'))


def latest_open_rows(rows: list[dict]) -> list[dict]:
    """Keep postings seen on the latest collected day, matching MarketVacancies.open_postings()."""
    if not rows:
        return []
    latest_day = max(market_day(row['last_seen_at']) for row in rows)
    return [row for row in rows if market_day(row['last_seen_at']) == latest_day]


def build_cards(open_rows: list[dict], country: str = COUNTRY) -> list[tuple[str, str]]:
    """Build `(slug, html)` pairs for the home page, the overviews and every profession page in every language."""
    rows = latest_open_rows(open_rows)
    latest = max((row['last_seen_at'] for row in rows), default=None)
    current = distinct_postings(row for row in rows if latest is not None and is_fresh(row, latest))
    updated = market_day(latest).isoformat() if latest else None

    def figures(postings: list[dict]) -> dict:
        in_country = sum(row.get('location_country') == country for row in postings)
        return {'updated': updated, 'open': len(postings), 'in_country': in_country, 'remote': len(postings) - in_country}

    home = {**figures(current), 'professions': Counter(row['profession'] for row in current if row.get('profession')).most_common()}
    juniors = junior_market(rows, country)
    salaries = {**salaries_overview(current, country), 'updated': updated}
    skills, cities = skills_overview(current)['items'], cities_overview(current, country)['items']
    professions = []
    for slug, profession in sorted(PAGES_BY_SLUG.items()):
        postings = [row for row in current if is_counted_as(row, profession)]
        professions.append((slug, profession, {**figures(postings), 'salary': salary_summary(postings)}))

    cards: list[tuple[str, str]] = []
    for lang in TEXT:
        cards.append((card_slug(HOME_SLUG, lang), home_html(home, lang)))
        cards.append((card_slug('juniors', lang), juniors_html(juniors, lang)))
        cards.append((card_slug('salaries', lang), salaries_html(salaries, lang)))
        cards.append((card_slug('skills', lang), skills_html(figures(current), skills, lang)))
        cards.append((card_slug('cities', lang), cities_html(figures(current), cities, lang)))
        cards += [(card_slug(slug, lang), profession_html(profession, slug, data, lang)) for slug, profession, data in professions]
    return cards


def render_all(pages: list[tuple[str, str]]) -> list[tuple[str, bytes]]:
    """Photograph every `(slug, html)` card at exact 1200x630 using one headless Chromium instance."""
    from playwright.sync_api import Error, sync_playwright

    with sync_playwright() as playwright:
        browser = None
        for channel in (None, 'chrome', 'msedge'):
            try:
                browser = playwright.chromium.launch(channel=channel) if channel else playwright.chromium.launch()
                break
            except Error:
                continue
        if browser is None:
            raise RuntimeError('no Chromium to draw the OG cards with')
        try:
            page = browser.new_page(viewport={'width': WIDTH, 'height': HEIGHT}, device_scale_factor=1)
            rendered: list[tuple[str, bytes]] = []
            for slug, page_html in pages:
                page.set_content(page_html, wait_until='load', timeout=20000)
                page.evaluate('document.fonts.ready')
                png = page.screenshot(type='png', clip={'x': 0, 'y': 0, 'width': WIDTH, 'height': HEIGHT})
                rendered.append((slug, png))
            return rendered
        finally:
            browser.close()


def main(argv: list[str] | None = None) -> int:
    from infrastructure import content_store, market_store

    parser = argparse.ArgumentParser(description='Generate and store 1200x630 Open Graph preview PNGs.')
    parser.add_argument('--dry-run', action='store_true', help='render PNGs without writing to the database')
    args = parser.parse_args(argv)

    now = datetime.now(timezone.utc)
    rows = market_store.list_recent_vacancies(None, COUNTRY, now - OPEN_WINDOW)
    pages = build_cards(rows, COUNTRY)
    rendered = render_all(pages)
    if args.dry_run:
        print(f'og cards: rendered {len(rendered)} PNGs (dry run, nothing written)')
        return 0
    written = content_store.upsert_og_images(rendered, updated_at=now)
    print(f'og cards: stored {written} PNGs')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
