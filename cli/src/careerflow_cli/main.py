"""CLI entry point for CareerFlow: launches the pixel TUI or runs fast stdout subcommands."""
import argparse
import asyncio
import json
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from careerflow_cli import __version__
from careerflow_cli.api import DEFAULT_API_URL, ApiError, CareerFlowClient, source_name
from careerflow_cli.app import CareerFlowApp
from careerflow_cli.charts import (
    AMBER,
    GREEN,
    TEXT_MUTED,
    fmt_count,
    fmt_money,
    fmt_signed,
    pixel_bars,
    pixel_line_chart,
    skill_label,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='careerflow',
        description='Terminal dashboard and CLI for Kazakhstan IT vacancies (careerflow.live).',
    )
    parser.add_argument('--version', action='version', version=f'%(prog)s {__version__}')
    parser.add_argument('--api-url', default=None, help=f'API base URL (default: {DEFAULT_API_URL})')
    parser.add_argument('--no-splash', action='store_true', help='skip the full-screen pixel CF logo splash')
    sub = parser.add_subparsers(dest='command')

    p_market = sub.add_parser('market', help='print market snapshot, trend chart and top skills')
    p_market.add_argument('profession', nargs='?', default=None, help='optional profession name (e.g. "Data Analyst")')
    p_market.add_argument('--place', choices=('country', 'remote'), default=None)
    p_market.add_argument('--level', choices=('junior',), default=None)
    p_market.add_argument('--days', type=int, default=30)
    p_market.add_argument('--json', action='store_true', dest='as_json')

    p_juniors = sub.add_parser('juniors', help='print entry-level IT market summary for Kazakhstan')
    p_juniors.add_argument('--experience', choices=('1-3',), default=None, help='include 1-3 years postings on hh.kz')
    p_juniors.add_argument('--json', action='store_true', dest='as_json')

    p_vac = sub.add_parser('vacancies', help='list open IT vacancies with original links')
    p_vac.add_argument('--profession', default=None)
    p_vac.add_argument('--place', choices=('country', 'remote'), default=None)
    p_vac.add_argument('--level', choices=('junior', 'junior-1-3'), default=None)
    p_vac.add_argument('--limit', type=int, default=15)
    p_vac.add_argument('--json', action='store_true', dest='as_json')

    p_match = sub.add_parser('match', help='rank IT professions by your comma-separated skills')
    p_match.add_argument('skills', help='comma-separated skills, e.g. "python, sql, docker"')
    p_match.add_argument('--json', action='store_true', dest='as_json')

    return parser


async def _run_subcommand(args: argparse.Namespace, console: Console, client: CareerFlowClient) -> int:
    if args.command == 'market':
        data = await client.market_history(
            profession=args.profession, days=args.days, place=args.place, level=args.level
        )
        salary = await client.market_salaries(args.profession) if args.profession else None
        if args.as_json:
            payload: dict[str, Any] = {**data, **({'salary': salary} if salary is not None else {})}
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        snap = data.get('snapshot') or {}
        title = args.profession or 'Kazakhstan IT job market'
        header = (
            f"[bold #FAFAFA]{title}[/]  ·  "
            f"[bold #16A34A]{fmt_count(snap.get('open', 0))}[/] open "
            f"(KZ: {fmt_count(snap.get('country', 0))}, remote: {fmt_count(snap.get('remote', 0))})"
        )
        console.print(Panel(pixel_line_chart(data.get('series') or [], width=46, height=6), title=header, border_style='#3F3F46'))
        if salary and salary.get('groups'):
            g = salary['groups'][0]
            console.print(
                f"Median salary: [bold #16A34A]{fmt_money(g['median'], g['currency'])}[/] / month "
                f"(p25–p75: {fmt_count(g['p25'])}–{fmt_count(g['p75'])}, n={g['count']})"
            )
        skills = (data.get('skills') or [])[:8]
        if skills:
            items = [(skill_label(s['skill']), float(s['share']), f"{round(float(s['share']) * 100)}%") for s in skills]
            console.print(Panel(pixel_bars(items, accent=GREEN), title='Top skills', border_style='#27272A'))
        if not args.profession and data.get('professions'):
            tbl = Table(border_style='#27272A', header_style='bold #A1A1AA')
            tbl.add_column('Profession')
            tbl.add_column('Open', justify='right')
            tbl.add_column('Change', justify='right')
            for row in data['professions'][:10]:
                delta, color = fmt_signed(int(row.get('change', 0)))
                tbl.add_row(str(row['profession']), fmt_count(row['open']), Text(delta, style=color))
            console.print(tbl)
        return 0

    if args.command == 'juniors':
        data = await client.market_juniors(experience=args.experience)
        if args.as_json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return 0
        exp = data.get('experience') or {}
        console.print(
            f"[bold #FAFAFA]IT vacancies for juniors (KZ)[/]  ·  "
            f"[bold #16A34A]{fmt_count(data.get('junior', 0))}[/] of {fmt_count(data.get('open', 0))} open "
            f"(KZ: {fmt_count(data.get('in_country', 0))}, remote: {fmt_count(data.get('remote', 0))}, "
            f"1-3 yrs on hh.kz: {fmt_count(exp.get('one_to_three', 0))})"
        )
        skills = (data.get('skills') or [])[:8]
        if skills:
            items = [(skill_label(s['skill']), float(s['share']), f"{round(float(s['share']) * 100)}%") for s in skills]
            console.print(Panel(pixel_bars(items, accent=GREEN), title='Junior skills', border_style='#27272A'))
        groups = (data.get('salary') or {}).get('groups') or []
        for g in groups:
            console.print(
                f"Salary: [bold #16A34A]{fmt_money(g['median'], g['currency'])}[/] / month "
                f"(p25–p75: {fmt_count(g['p25'])}–{fmt_count(g['p75'])}, n={g['count']})"
            )
        return 0

    if args.command == 'vacancies':
        data = await client.market_vacancies(
            profession=args.profession, place=args.place, level=args.level, limit=args.limit
        )
        if args.as_json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return 0
        tbl = Table(title=f"Open vacancies ({fmt_count(data.get('total', 0))} total)", border_style='#27272A')
        tbl.add_column('Title', max_width=42)
        tbl.add_column('Company', max_width=22)
        tbl.add_column('Place')
        tbl.add_column('Source')
        tbl.add_column('URL', overflow='fold', style=TEXT_MUTED)
        for item in data.get('items') or []:
            place = 'KZ' if item.get('location_country') == 'KZ' else 'Remote'
            tbl.add_row(
                str(item.get('title') or ''),
                str(item.get('company') or '—'),
                place,
                source_name(item.get('source')),
                str(item.get('url') or ''),
            )
        console.print(tbl)
        return 0

    if args.command == 'match':
        skills = [s.strip() for s in args.skills.replace(';', ',').split(',') if s.strip()]
        data = await client.recommend(skills, lang='en')
        if args.as_json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return 0
        ranked = sorted((data.get('final_scores') or {}).items(), key=lambda kv: -float(kv[1]))[:8]
        items = [(name, float(score), f'{round(float(score) * 100)}%') for name, score in ranked]
        console.print(Panel(pixel_bars(items, label_width=24, accent=GREEN, max_value=1.0), title='Profession match', border_style='#27272A'))
        top_prof = data.get('top_profession')
        gap = ((data.get('roadmaps_by_profession') or {}).get(top_prof) or {}).get('gap') or {}
        missing = [skill_label(s) for grp in gap.values() for s in (grp or [])]
        if missing:
            console.print(f"[{AMBER}]Top gap for {top_prof}:[/] {', '.join(missing[:10])}")
        return 0

    return 0


def main(argv: list[str] | None = None, *, client: CareerFlowClient | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        app = CareerFlowApp(client=client, api_url=args.api_url, show_splash=not args.no_splash)
        app.run()
        return 0

    console = Console()

    async def runner() -> int:
        if client is not None:
            return await _run_subcommand(args, console, client)
        async with CareerFlowClient(base_url=args.api_url) as managed:
            return await _run_subcommand(args, console, managed)

    try:
        return asyncio.run(runner())
    except ApiError as error:
        console.print(f'[bold #EF4444]Error:[/] {error}')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
