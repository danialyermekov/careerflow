"""The picture sent with the weekly Telegram digest: one market card in the site's own style.

The card is an HTML page built from the same design tokens as the site (frontend/src/index.css: zinc greys, Inter,
1px borders, 10px radius, the green data line of the market chart) and photographed by headless Chromium, so the
picture looks like a piece of careerflow.live. It shows the week at a glance; the text message that follows has
the links. Chromium comes from Playwright, installed with the `digest` extra (only the digest workflow uses it).
"""
import html
from datetime import date

from domain.postings import compared_since, week_change
from domain.skill_labels import skill_label

from application.telegram_bot import followed_market, local_name, short_day, source_label

WIDTH = 720           # CSS pixels; the PNG is twice that
SKILLS_SHOWN = 6
TREND_MIN_DAYS = 5    # fewer counted days draw a line that says nothing; the panel is left out
CHART_W, CHART_H = 640, 120

TEXT = {
    'en': {
        'kicker': 'CareerFlow · market this week', 'scope': 'Week to {day} · vacancies open to Kazakhstan',
        'open': 'Open now', 'country': 'In Kazakhstan',
        'russia': {'scope': 'Week to {day} · the Russian market', 'country': 'In Russia'}, 'remote': 'Remote', 'junior': 'Open to juniors',
        'week': '{change} in 7 days', 'since': '{change} since {day}', 'new_sources': 'Starting this week we include {sources}',
        'trend': 'Open vacancies by day', 'skills': 'Skills asked for',
        'points': 'pp', 'salary': 'Stated salary', 'per_month': 'a month, median',
        'range': 'Middle half {p25}–{p75}', 'sample': 'From {count} postings in {currency}',
        'no_salary': 'Too few open postings state a salary to show a fair figure.',
        'new': 'New this week', 'new_note': 'published in 7 days and still open',
        'months': ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'),
    },
    'ru': {
        'kicker': 'CareerFlow · рынок за неделю', 'scope': 'Неделя до {day} · вакансии, доступные из Казахстана',
        'open': 'Открыто сейчас', 'country': 'В Казахстане',
        'russia': {'scope': 'Неделя до {day} · рынок России', 'country': 'В России'}, 'remote': 'Удалённо', 'junior': 'Для джуниоров',
        'week': '{change} за 7 дней', 'since': '{change} с {day}', 'new_sources': 'С этой недели учитываем {sources}',
        'trend': 'Открытые вакансии по дням', 'skills': 'Какие навыки требуют',
        'points': 'п.п.', 'salary': 'Зарплата в вакансиях', 'per_month': 'в месяц, медиана',
        'range': 'Средняя половина {p25}–{p75}', 'sample': 'По {count} вакансиям в {currency}',
        'no_salary': 'Зарплату указывают слишком мало открытых вакансий, чтобы показать честную цифру.',
        'new': 'Новых за неделю', 'new_note': 'опубликованы за 7 дней и ещё открыты',
        'months': ('янв', 'фев', 'мар', 'апр', 'мая', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'),
    },
    'kk': {
        'kicker': 'CareerFlow · нарықтағы апта', 'scope': '{day} дейінгі апта · Қазақстаннан қолжетімді бос орындар',
        'open': 'Қазір ашық', 'country': 'Қазақстанда',
        'russia': {'scope': '{day} дейінгі апта · Ресей нарығы', 'country': 'Ресейде'}, 'remote': 'Қашықтан', 'junior': 'Джуниорларға',
        'week': '7 күнде {change}', 'since': '{day} күнінен бастап {change}', 'new_sources': 'Осы аптадан бастап {sources} есепке алынады',
        'trend': 'Күн бойынша ашық бос орындар', 'skills': 'Қандай дағдылар талап етіледі',
        'points': 'п.п.', 'salary': 'Бос орындардағы жалақы', 'per_month': 'айына, медиана',
        'range': 'Ортаңғы жартысы {p25}–{p75}', 'sample': '{currency} валютасындағы {count} бос орын бойынша',
        'no_salary': 'Әділ сан көрсету үшін жалақыны көрсеткен ашық бос орындар тым аз.',
        'new': 'Аптадағы жаңалар', 'new_note': '7 күнде жарияланған және әлі ашық',
        'months': ('қаң', 'ақп', 'нау', 'сәу', 'мам', 'мау', 'шіл', 'там', 'қыр', 'қаз', 'қар', 'жел'),
    },
}

STYLE = '''
:root { --bg:#FAFAFA; --panel:#FFFFFF; --panel-strong:#F4F4F5; --border:#E4E4E7; --text:#09090B; --text-soft:#52525B;
  --text-3:#56565E; --data-positive:#16A34A; --up:#15803D; --down:#BA1A1A; }
* { box-sizing:border-box; }
html, body { margin:0; background:var(--bg); }
body { width:%(width)dpx; padding:28px; font-family:Inter, "Segoe UI", Arial, sans-serif; color:var(--text);
  -webkit-font-smoothing:antialiased; }
.stats dd, .metric, .share, .change, .axis { font-variant-numeric:tabular-nums; }
.kicker { font-size:12px; color:var(--text-3); letter-spacing:.01em; }
h1 { margin:6px 0 4px; font-size:26px; font-weight:650; letter-spacing:-.02em; line-height:1.15; }
.scope { font-size:13px; color:var(--text-soft); margin-bottom:18px; }
.source-note { font-size:12px; color:var(--text-soft); background:var(--panel-strong); border:1px solid var(--border);
  border-radius:8px; padding:8px 12px; margin:-8px 0 14px; }
.stats { display:grid; grid-template-columns:repeat(4, 1fr); border:1px solid var(--border); border-radius:10px;
  background:var(--panel); margin-bottom:14px; }
.stats div { padding:14px 16px; }
.stats div + div { border-left:1px solid var(--border); }
.stats dt { font-size:12px; color:var(--text-3); }
.stats dd { margin:4px 0 0; font-size:24px; font-weight:650; letter-spacing:-.02em; line-height:1.15; }
.stats small { display:block; margin-top:3px; font-size:12px; font-weight:500; letter-spacing:0; }
.up { color:var(--up); } .down { color:var(--down); } .flat { color:var(--text-3); }
.card { border:1px solid var(--border); border-radius:10px; background:var(--panel); padding:16px 18px; }
.card h2 { margin:0 0 10px; font-size:14px; font-weight:650; }
.trend { margin-bottom:14px; }
.trend svg { display:block; width:100%%; height:auto; overflow:visible; }
.axis { display:flex; justify-content:space-between; font-size:12px; color:var(--text-3); margin-top:6px; }
.grid { display:grid; grid-template-columns:1.25fr 1fr; gap:14px; align-items:stretch; }
.skills { margin:0; padding:0; list-style:none; }
.skills li { display:grid; grid-template-columns:128px 1fr 38px 54px; align-items:center; gap:10px; padding:7px 0;
  border-top:1px solid var(--border); font-size:13px; }
.skills.no-change li { grid-template-columns:128px 1fr 38px; }
.skills li:first-child { border-top:0; padding-top:2px; }
.skills b { font-weight:550; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.track { height:6px; border-radius:3px; background:var(--panel-strong); overflow:hidden; }
.track i { display:block; height:100%%; border-radius:3px; background:var(--text-3); }
.share { text-align:right; font-weight:550; }
.change { text-align:right; font-size:12px; }
.side { display:flex; flex-direction:column; gap:14px; }
.metric { font-size:24px; font-weight:650; letter-spacing:-.02em; line-height:1.15; }
.note { font-size:12px; color:var(--text-3); line-height:1.45; margin-top:4px; }
.footer { margin-top:16px; font-size:12px; color:var(--text-3); display:flex; justify-content:space-between; }
'''


def _count(value: float) -> str:
    return f'{round(value):,}'.replace(',', ' ')


def _day(value: date, lang: str) -> str:
    return f'{value.day} {TEXT[lang]["months"][value.month - 1]}'


def _signed(value: float, suffix: str = '') -> tuple[str, str]:
    """('+5', 'up'), ('−3', 'down') or ('0', 'flat'), with a typographic minus."""
    rounded = round(value)
    if rounded > 0:
        return f'+{_count(rounded)}{suffix}', 'up'
    if rounded < 0:
        return f'−{_count(-rounded)}{suffix}', 'down'
    return f'0{suffix}', 'flat'


def _trend(points: list[dict], lang: str) -> str:
    values = [point['open'] for point in points]
    top = max(values) * 1.15 or 1
    step = CHART_W / (len(values) - 1)
    xy = [(index * step, CHART_H - value / top * CHART_H) for index, value in enumerate(values)]
    line = ' '.join(f'{"M" if index == 0 else "L"}{x:.1f},{y:.1f}' for index, (x, y) in enumerate(xy))
    area = f'{line} L{CHART_W},{CHART_H} L0,{CHART_H} Z'
    last_x, last_y = xy[-1]
    ticks = [points[0]['day'], points[len(points) // 2]['day'], points[-1]['day']]
    return (f'<svg viewBox="0 0 {CHART_W} {CHART_H}" aria-hidden="true">'
            f'<line x1="0" x2="{CHART_W}" y1="{CHART_H}" y2="{CHART_H}" stroke="#E4E4E7" stroke-width="1"/>'
            f'<path d="{area}" fill="#16A34A" fill-opacity=".08"/>'
            f'<path d="{line}" fill="none" stroke="#16A34A" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>'
            f'<circle cx="{last_x:.1f}" cy="{last_y:.1f}" r="4.5" fill="#16A34A" stroke="#FFFFFF" stroke-width="3"/>'
            f'<text x="{last_x - 8:.1f}" y="{last_y - 10:.1f}" text-anchor="end" font-size="13" font-weight="650" '
            f'fill="#09090B">{_count(values[-1])}</text></svg>'
            f'<div class="axis">{"".join(f"<span>{_day(day, lang)}</span>" for day in ticks)}</div>')


def card_html(profession: str, lang: str, market: dict, new_count: int) -> str:
    """The card as a standalone HTML page. `market`: what ingestion.telegram_digest.market_week returns (build()
    over 7 days with 'month', 'junior_open' and 'salary')."""
    country = followed_market(profession)[0]
    text = {**TEXT[lang], **TEXT[lang]['russia']} if country == 'RU' else TEXT[lang]
    esc = html.escape
    snapshot = market.get('snapshot') or {}
    updated = market.get('updated')
    added_sources = market.get('new_sources') or []
    change = week_change(market)

    week = ''
    if change is not None:
        label, tone = _signed(change)
        since = compared_since(market)
        label = text['since'].format(change=label, day=short_day(since, lang)) if since else text['week'].format(change=label)
        week = f'<small class="{tone}">{esc(label)}</small>'
    tiles = [(text['open'], snapshot.get('open', 0), week), (text['country'], snapshot.get('country', 0), ''),
             (text['remote'], snapshot.get('remote', 0), '')]
    if 'junior_open' in market:  # left out of the juniors digest, where every vacancy is open to juniors
        tiles.append((text['junior'], market['junior_open'], ''))
    stats = ''.join(f'<div><dt>{esc(title)}</dt><dd>{_count(value)}{extra}</dd></div>' for title, value, extra in tiles)
    columns = len(tiles)

    month = [point for point in market.get('month') or [] if not point.get('reconstructed')]
    trend = (f'<section class="card trend"><h2>{esc(text["trend"])}</h2>{_trend(month, lang)}</section>'
             if len(month) >= TREND_MIN_DAYS else '')

    skills = (market.get('skills') or [])[:SKILLS_SHOWN]
    top = max((row['share'] for row in skills), default=1) or 1
    rows = []
    for row in skills:
        if added_sources:
            change_cell = ''
        else:
            label, tone = _signed(row.get('change', 0) * 100, f' {text["points"]}')
            change_cell = f'<span class="change {tone}">{esc(label) if tone != "flat" else ""}</span>'
        rows.append(f'<li><b>{esc(skill_label(row["skill"], lang))}</b><span class="track"><i style="width:{row["share"] / top * 100:.0f}%">'
                    f'</i></span><span class="share">{round(row["share"] * 100)}%</span>{change_cell}</li>')
    skills_class = 'skills no-change' if added_sources else 'skills'
    skills_card = (f'<section class="card"><h2>{esc(text["skills"])}</h2><ul class="{skills_class}">{"".join(rows)}</ul></section>'
                   if rows else '')

    groups = (market.get('salary') or {}).get('groups') or []
    if groups:
        group = groups[0]
        salary = (f'<div class="metric">{_count(group["median"])} {esc(group["currency"])}</div>'
                  f'<div class="note">{esc(text["per_month"])}<br>{esc(text["range"].format(p25=_count(group["p25"]), p75=_count(group["p75"])))}<br>'
                  f'{esc(text["sample"].format(count=_count(group["count"]), currency=group["currency"]))}</div>')
    else:
        salary = f'<div class="note">{esc(text["no_salary"])}</div>'
    side = (f'<div class="side"><section class="card"><h2>{esc(text["salary"])}</h2>{salary}</section>'
            f'<section class="card"><h2>{esc(text["new"])}</h2><div class="metric">{_count(new_count)}</div>'
            f'<div class="note">{esc(text["new_note"])}</div></section></div>')

    scope = esc(text['scope'].format(day=_day(updated, lang))) if updated else ''
    source_note = ''
    if added_sources:
        names = ', '.join(source_label(source, country) for source in added_sources)
        source_note = f'<div class="source-note">{esc(text["new_sources"].format(sources=names))}</div>'
    return (f'<!DOCTYPE html><html lang="{lang}"><head><meta charset="utf-8">'
            '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
            '<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400..700&display=swap" rel="stylesheet">'
            f'<style>{STYLE % {"width": WIDTH}}</style></head><body>'
            f'<div class="kicker">{esc(text["kicker"])}</div><h1>{esc(local_name(profession, lang))}</h1>'
            f'<div class="scope">{scope}</div>{source_note}<dl class="stats" style="grid-template-columns:repeat({columns}, 1fr)">{stats}</dl>{trend}'
            f'<div class="grid">{skills_card}{side}</div>'
            f'<div class="footer"><span>careerflow.live</span><span>{esc(_day(updated, lang)) if updated else ""}</span></div>'
            '</body></html>')


def render_png(page_html: str) -> bytes:
    """Photograph the card with headless Chromium at twice its CSS size. Playwright's own Chromium is used when it
    is installed; otherwise an installed Chrome or Edge."""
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
            raise RuntimeError('no Chromium to draw the digest card with')
        try:
            page = browser.new_page(viewport={'width': WIDTH, 'height': 400}, device_scale_factor=2)
            page.set_content(page_html, wait_until='load', timeout=20000)
            page.evaluate('document.fonts.ready')
            return page.locator('body').screenshot(type='png')
        finally:
            browser.close()


def render(profession: str, lang: str, market: dict, new_count: int) -> bytes:
    return render_png(card_html(profession, lang, market, new_count))
