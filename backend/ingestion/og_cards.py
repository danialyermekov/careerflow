"""1200x630 Open Graph preview PNGs for /juniors and every /professions/<slug> page.

Built from the same visual tokens as ingestion/digest_card.py (and frontend/src/index.css) and photographed by
headless Chromium (Playwright, installed with the `digest` extra). Stored in Postgres (`careerflow.og_images`) by
the weekly telegram-digest workflow and served from GET /og/<slug>.png, falling back to careerflow-og.png when a
card has not been generated yet.
"""
import argparse
import html
from datetime import date, datetime, timedelta, timezone

from application.junior_market import junior_market
from application.profession_pages import PROFESSIONS_BY_SLUG, salary_summary
from application.telegram_bot import skill_label
from domain.postings import distinct_postings, is_fresh

COUNTRY = 'KZ'
OPEN_WINDOW = timedelta(days=30)
WIDTH, HEIGHT = 1200, 630
SKILLS_SHOWN = 6
MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')

STYLE = '''
:root { --bg:#FAFAFA; --panel:#FFFFFF; --panel-strong:#F4F4F5; --border:#E4E4E7; --text:#09090B; --text-soft:#52525B;
  --text-3:#56565E; --data-positive:#16A34A; }
* { box-sizing:border-box; }
html, body { margin:0; padding:0; width:%(width)dpx; height:%(height)dpx; overflow:hidden; background:var(--bg); }
body { padding:48px 56px 40px; font-family:Inter, "Segoe UI", Arial, sans-serif; color:var(--text);
  display:flex; flex-direction:column; justify-content:space-between; -webkit-font-smoothing:antialiased; }
.metric, .share { font-variant-numeric:tabular-nums; }
.kicker { font-size:16px; font-weight:500; color:var(--text-3); letter-spacing:.01em; display:flex; align-items:center; gap:10px; }
.dot { width:10px; height:10px; border-radius:999px; background:var(--data-positive); display:inline-block; }
h1 { margin:12px 0 6px; font-size:46px; font-weight:650; letter-spacing:-.025em; line-height:1.1; }
.subtitle { font-size:19px; color:var(--text-soft); margin:0; }
.grid-2 { display:grid; grid-template-columns:1fr 1fr; gap:24px; align-items:stretch; }
.grid-juniors { display:grid; grid-template-columns:1fr 1.15fr; gap:24px; align-items:stretch; }
.stack { display:flex; flex-direction:column; gap:20px; }
.card { border:1px solid var(--border); border-radius:14px; background:var(--panel); padding:26px 30px;
  display:flex; flex-direction:column; justify-content:center; }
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
.track i { display:block; height:100%%; border-radius:5px; background:var(--text-3); }
.share { text-align:right; font-weight:600; color:var(--text); }
.footer { display:flex; justify-content:space-between; align-items:center; font-size:16px; color:var(--text-3);
  border-top:1px solid var(--border); padding-top:18px; }
.brand { font-weight:600; color:var(--text); }
'''


def _count(value: float) -> str:
    return f'{round(value):,}'.replace(',', '\u202f')


def _day(value: date | str | None) -> str:
    if isinstance(value, str):
        try:
            value = date.fromisoformat(value)
        except ValueError:
            return ''
    if not isinstance(value, date):
        return ''
    return f'{value.day} {MONTHS[value.month - 1]} {value.year}'


def _salary_block(salary: dict | None, compact: bool = False) -> str:
    esc = html.escape
    groups = (salary or {}).get('groups') or []
    if not groups:
        return '<div class="note-muted">Too few open postings state a salary to show a fair median.</div>'
    group = groups[0]
    metric_cls = 'metric-md' if compact else 'metric'
    return (f'<div class="{metric_cls}">{_count(group["median"])} {esc(group["currency"])}</div>'
            f'<div class="note">a month, median · middle half {_count(group["p25"])}–{_count(group["p75"])}<br>'
            f'From {_count(group["count"])} postings in {esc(group["currency"])}</div>')


def _document(title: str, subtitle: str, body: str, path: str, updated: date | str | None) -> str:
    esc = html.escape
    stamp = _day(updated)
    right = f'Updated {esc(stamp)}' if stamp else 'Updated daily'
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
            '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
            '<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400..700&display=swap" rel="stylesheet">'
            f'<style>{STYLE % {"width": WIDTH, "height": HEIGHT}}</style></head><body>'
            f'<header><div class="kicker"><span class="dot"></span>CareerFlow · Kazakhstan IT job market</div>'
            f'<h1>{esc(title)}</h1><p class="subtitle">{esc(subtitle)}</p></header>'
            f'<main>{body}</main>'
            f'<footer class="footer"><span class="brand">careerflow.live{esc(path)}</span><span>{right}</span></footer>'
            '</body></html>')


def juniors_html(data: dict) -> str:
    """1200x630 Open Graph HTML card for /juniors."""
    esc = html.escape
    open_card = (f'<section class="card"><div class="label">Open for juniors</div>'
                 f'<div class="metric-md">{_count(data.get("junior", 0))}</div>'
                 f'<div class="note">{_count(data.get("in_country", 0))} in Kazakhstan · '
                 f'{_count(data.get("remote", 0))} remote</div></section>')
    salary_card = f'<section class="card"><div class="label">Stated salary</div>{_salary_block(data.get("salary"), compact=True)}</section>'
    skills = (data.get('skills') or [])[:SKILLS_SHOWN]
    top = max((row['share'] for row in skills), default=1) or 1
    skill_rows = ''.join(
        f'<li><b>{esc(skill_label(row["skill"]))}</b><span class="track"><i style="width:{row["share"] / top * 100:.0f}%">'
        f'</i></span><span class="share">{round(row["share"] * 100)}%</span></li>'
        for row in skills
    )
    skills_card = (f'<section class="card card-top"><div class="label">Top skills asked for</div>'
                   f'{f"<ul class=skills>{skill_rows}</ul>" if skill_rows else "<div class=note-muted>No skill breakdown yet.</div>"}'
                   '</section>')
    body = f'<div class="grid-juniors"><div class="stack">{open_card}{salary_card}</div>{skills_card}</div>'
    return _document('IT vacancies for juniors', 'Entry-level tech jobs open to candidates in Kazakhstan',
                     body, '/juniors', data.get('updated'))


def profession_html(profession: str, slug: str, data: dict) -> str:
    """1200x630 Open Graph HTML card for /professions/<slug>."""
    open_card = (f'<section class="card"><div class="label">Open vacancies</div>'
                 f'<div class="metric">{_count(data.get("open", 0))}</div>'
                 f'<div class="note">{_count(data.get("in_country", 0))} in Kazakhstan · '
                 f'{_count(data.get("remote", 0))} remote</div></section>')
    salary_card = f'<section class="card"><div class="label">Stated salary</div>{_salary_block(data.get("salary"))}</section>'
    body = f'<div class="grid-2">{open_card}{salary_card}</div>'
    return _document(profession, 'Open vacancies and stated salaries for candidates in Kazakhstan',
                     body, f'/professions/{slug}', data.get('updated'))


def latest_open_rows(rows: list[dict]) -> list[dict]:
    """Keep postings seen on the latest collected day, matching MarketVacancies.open_postings()."""
    if not rows:
        return []
    latest_day = max(row['last_seen_at'].date() for row in rows)
    return [row for row in rows if row['last_seen_at'].date() == latest_day]


def build_cards(open_rows: list[dict], country: str = COUNTRY) -> list[tuple[str, str]]:
    """Build `(slug, html)` pairs for /juniors and every profession page."""
    rows = latest_open_rows(open_rows)
    latest = max((row['last_seen_at'] for row in rows), default=None)
    current = distinct_postings(row for row in rows if latest is not None and is_fresh(row, latest))
    updated = latest.date().isoformat() if latest else None

    cards: list[tuple[str, str]] = [('juniors', juniors_html(junior_market(rows, country)))]
    for slug, profession in sorted(PROFESSIONS_BY_SLUG.items()):
        prof_rows = [row for row in current if row.get('profession') == profession]
        data = {
            'updated': updated,
            'open': len(prof_rows),
            'in_country': sum(row.get('location_country') == country for row in prof_rows),
            'remote': sum(row.get('location_country') != country for row in prof_rows),
            'salary': salary_summary(prof_rows),
        }
        cards.append((slug, profession_html(profession, slug, data)))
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
    from infrastructure import database

    parser = argparse.ArgumentParser(description='Generate and store 1200x630 Open Graph preview PNGs.')
    parser.add_argument('--dry-run', action='store_true', help='render PNGs without writing to the database')
    args = parser.parse_args(argv)

    now = datetime.now(timezone.utc)
    rows = database.list_recent_vacancies(None, COUNTRY, now - OPEN_WINDOW)
    pages = build_cards(rows, COUNTRY)
    rendered = render_all(pages)
    if args.dry_run:
        print(f'og cards: rendered {len(rendered)} PNGs (dry run, nothing written)')
        return 0
    written = database.upsert_og_images(rendered, updated_at=now)
    print(f'og cards: stored {written} PNGs')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
