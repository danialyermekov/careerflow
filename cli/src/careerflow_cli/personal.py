"""Personal authenticated subcommands: login, logout, whoami, applications, apply, history, roadmap, courses, ask, telegram."""
import argparse
import asyncio
import contextlib
import json
import os
import platform
import time
import webbrowser
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from careerflow_cli.api import ApiError, CareerFlowClient
from careerflow_cli.auth_store import clear_token, save_token
from careerflow_cli.charts import AMBER, GREEN, RED, TEXT_MUTED, skill_label
from careerflow_cli.config import UserConfig
from careerflow_cli.i18n import fmt_short_day
from careerflow_cli.professions import local_profession, resolve_profession

APPLICATION_STATUSES = ('applied', 'interview', 'offer', 'rejected', 'no_response')
REJECTION_REASONS = ('skills', 'experience', 'english', 'other', 'unknown')
STATUS_STYLES = {
    'applied': '#A1A1AA',
    'interview': '#3B82F6',
    'offer': GREEN,
    'rejected': RED,
    'no_response': AMBER,
}


def default_device_name() -> str:
    host = platform.node() or 'terminal'
    system = platform.system() or 'CLI'
    return f'{host} ({system})'[:120]


def resolve_llm_env(provider_arg: str | None) -> tuple[str, str] | None:
    """Read AI provider credentials strictly from environment variables; never from disk."""
    gemini_key = (os.environ.get('GEMINI_API_KEY') or os.environ.get('GOOGLE_API_KEY') or '').strip()
    anthropic_key = (os.environ.get('ANTHROPIC_API_KEY') or '').strip()

    if provider_arg == 'gemini':
        return ('gemini', gemini_key) if gemini_key else None
    if provider_arg == 'anthropic':
        return ('anthropic', anthropic_key) if anthropic_key else None
    if gemini_key:
        return ('gemini', gemini_key)
    if anthropic_key:
        return ('anthropic', anthropic_key)
    return None


def _match_id_prefix(items: list[dict[str, Any]], query: str) -> dict[str, Any]:
    needle = query.strip().lower()
    exact = [item for item in items if str(item.get('id', '')).lower() == needle]
    if exact:
        return exact[0]
    matches = [item for item in items if str(item.get('id', '')).lower().startswith(needle)]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ValueError(f'ID prefix "{query}" matches multiple entries; provide more characters.')
    raise ValueError(f'No entry matches ID "{query}".')


def _find_roadmap_key(roadmap: dict[str, Any], skill_query: str) -> str | None:
    needle = skill_query.strip().lower()
    if '::' in needle:
        target_cat, target_skill = needle.split('::', 1)
    else:
        target_cat, target_skill = None, needle
    for category, entries in roadmap.items():
        if target_cat and category.lower() != target_cat:
            continue
        names = list(entries.keys()) if isinstance(entries, dict) else list(entries or [])
        for name in names:
            if str(name).lower() == target_skill or skill_label(str(name)).lower() == target_skill:
                return f'{category}::{name}'
    return None


async def extract_profile_skills(client: CareerFlowClient) -> list[str]:
    """Read skills from the signed-in user's most recent saved recommendation."""
    history = await client.recommendation_history(limit=1, fresh=True)
    items = history.get('items') or []
    if not items:
        return []
    results = items[0].get('results') or {}
    form_data = results.get('_formData') or {}
    raw = form_data.get('skills') or []
    return [str(s).strip() for s in raw if str(s).strip()]


async def run_login(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    *,
    poll_sleep: Any = asyncio.sleep,
) -> int:
    device_name = args.device_name or default_device_name()
    started = await client.cli_auth_start(device_name)
    user_code = str(started['user_code'])
    device_code = str(started['device_code'])
    url = str(started.get('verification_uri_complete') or f'{client.base_url}/cli?code={user_code}')
    interval = max(1, int(started.get('interval') or 5))
    expires_in = max(30, int(started.get('expires_in') or 600))

    console.print(Panel(
        f'Code: [bold #FAFAFA]{user_code}[/]\n'
        f'Link: [underline #16A34A link={url}]{url}[/]\n'
        f'[{TEXT_MUTED}]Confirm sign-in in your browser. Waiting up to {expires_in // 60} min (Ctrl+C to cancel)...[/]',
        title='CareerFlow CLI sign-in',
        border_style='#3F3F46',
    ))

    if not args.no_browser:
        with contextlib.suppress(webbrowser.Error, OSError):
            webbrowser.open(url)

    deadline = time.monotonic() + expires_in
    token: str | None = None
    try:
        while time.monotonic() < deadline:
            await poll_sleep(interval)
            polled = await client.cli_auth_poll(device_code)
            status = polled.get('status')
            if status == 'pending':
                continue
            if status == 'approved' and polled.get('token'):
                token = str(polled['token'])
                break
            if status == 'denied':
                console.print(f'[bold {RED}]Sign-in was declined in the browser.[/]')
                return 1
            console.print(f'[bold {RED}]Sign-in code expired. Run `careerflow login` again.[/]')
            return 1
    except KeyboardInterrupt:
        console.print(f'[{TEXT_MUTED}]Sign-in cancelled.[/]')
        return 130

    if not token:
        console.print(f'[bold {RED}]Timed out waiting for browser confirmation.[/]')
        return 1

    storage = save_token(token, client.base_url)
    client.set_token(token)
    display_name = 'CareerFlow user'
    try:
        acct = await client.account()
        display_name = str(acct.get('display_name') or display_name)
    except ApiError:
        pass
    where = 'OS keyring' if storage == 'keyring' else 'owner-only credentials file'
    console.print(f'[bold {GREEN}]Signed in[/] as [bold #FAFAFA]{display_name}[/] ({where}).')
    return 0


async def run_logout(console: Console, client: CareerFlowClient) -> int:
    if client.is_authenticated:
        try:
            await client.cli_auth_logout()
        except ApiError as error:
            if error.status_code != 401:
                raise
    clear_token(client.base_url)
    client.set_token(None)
    console.print(f'[bold {GREEN}]Signed out[/] and removed local credentials.')
    return 0


async def run_whoami(args: argparse.Namespace, console: Console, client: CareerFlowClient) -> int:
    if not client.is_authenticated:
        if args.as_json:
            print(json.dumps({'authenticated': False}, indent=2))
            return 1
        console.print(f'[{TEXT_MUTED}]Not signed in.[/] Run [bold #FAFAFA]careerflow login[/] to connect your account.')
        return 1
    acct = await client.account()
    tg: dict[str, Any] = {'linked': False, 'available': False}
    try:
        tg = await client.telegram_link_status(fresh=True)
    except ApiError:
        pass
    payload = {'authenticated': True, 'account': acct, 'telegram': tg}
    if args.as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    tg_text = f'[bold {GREEN}]linked[/]' if tg.get('linked') else f'[{TEXT_MUTED}]not linked[/]'
    console.print(
        f"[bold #FAFAFA]{acct.get('display_name') or 'CareerFlow user'}[/]  "
        f"[{TEXT_MUTED}]({str(acct.get('id', ''))[:8]})[/]\n"
        f'  API:      {client.base_url}\n'
        f'  Telegram: {tg_text}'
    )
    return 0


async def run_applications(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    lang: str,
) -> int:
    action = getattr(args, 'apps_action', None) or 'list'
    if action in {'update', 'delete'}:
        data = await client.list_applications(fresh=True)
        items = data.get('items') or []
        try:
            target = _match_id_prefix(items, args.id)
        except ValueError as error:
            console.print(f'[bold {RED}]Error:[/] {error}')
            return 2

        if action == 'delete':
            await client.delete_application(target['id'])
            console.print(f"[bold {GREEN}]Deleted[/] {target.get('title')} ({target['id'][:8]}).")
            return 0

        changes: dict[str, Any] = {}
        if args.status is not None:
            changes['status'] = args.status
        if args.reason is not None:
            changes['reason'] = args.reason
        if args.note is not None:
            changes['note'] = args.note
        if not changes:
            console.print(f'[bold {RED}]Error:[/] Specify at least one of --status, --reason, or --note.')
            return 2
        updated = await client.update_application(target['id'], changes)
        if args.as_json:
            print(json.dumps(updated, ensure_ascii=False, indent=2))
            return 0
        console.print(
            f"[bold {GREEN}]Updated[/] {updated.get('title')} -> "
            f"[{STATUS_STYLES.get(updated.get('status', ''), '#FAFAFA')}]{updated.get('status')}[/]"
            + (f" ({updated['note']})" if updated.get('note') else '')
        )
        return 0

    data = await client.list_applications(fresh=True)
    items = list(data.get('items') or [])
    if getattr(args, 'status_filter', None):
        items = [item for item in items if item.get('status') == args.status_filter]
    summary = data.get('summary') or {}
    if args.as_json:
        print(json.dumps({'items': items, 'summary': summary}, ensure_ascii=False, indent=2))
        return 0

    total = int(summary.get('total', len(items)))
    reached = summary.get('reached') or {}
    ans = summary.get('answer_rate')
    ans_str = f'{round(float(ans) * 100)}%' if isinstance(ans, (int, float)) else '—'
    console.print(
        f'[bold #FAFAFA]Applications[/] · total: [bold]{total}[/] · '
        f"interviews: [bold #3B82F6]{reached.get('interview', 0)}[/] · "
        f"offers: [bold {GREEN}]{reached.get('offer', 0)}[/] · answer rate: {ans_str}"
    )
    if not items:
        console.print(f'[{TEXT_MUTED}]No tracked applications yet. Add one with `careerflow apply <url>`.[/]')
        return 0

    tbl = Table(border_style='#27272A', header_style='bold #A1A1AA')
    tbl.add_column('ID', style=TEXT_MUTED)
    tbl.add_column('Title', max_width=38)
    tbl.add_column('Company', max_width=22)
    tbl.add_column('Status')
    tbl.add_column('Note / Reason', max_width=32, style=TEXT_MUTED)
    tbl.add_column('Updated', style=TEXT_MUTED)
    for item in items:
        st = str(item.get('status') or '')
        title = str(item.get('title') or '')
        url = str(item.get('url') or '')
        title_cell = Text(title, style=f'link {url}') if url else Text(title)
        detail = ' · '.join(p for p in (item.get('reason'), item.get('note')) if p)
        tbl.add_row(
            str(item.get('id', ''))[:8],
            title_cell,
            str(item.get('company') or '—'),
            Text(st, style=STATUS_STYLES.get(st, '#FAFAFA')),
            detail or '—',
            fmt_short_day(str(item.get('updated_at') or ''), lang) or '—',
        )
    console.print(tbl)

    missing = (summary.get('missing_in_rejections') or [])[:5]
    if missing:
        gaps = ', '.join(f"{skill_label(m['skill'])} ({m['rejections']})" for m in missing)
        console.print(f'[{AMBER}]Missing skills in rejections:[/] {gaps}')
    return 0


async def run_apply(args: argparse.Namespace, console: Console, client: CareerFlowClient) -> int:
    url = args.url.strip()
    if not url.startswith(('http://', 'https://')):
        console.print(f'[bold {RED}]Error:[/] Provide a valid http:// or https:// vacancy link.')
        return 2
    imported = await client.import_application(url)
    payload: dict[str, Any]
    if imported.get('source') and imported.get('source_id'):
        payload = {
            'source': imported['source'],
            'source_id': imported['source_id'],
            'status': args.status,
            **({'note': args.note} if args.note else {}),
            **({'description': imported['description']} if imported.get('description') else {}),
        }
        try:
            item, created = await client.add_application(payload)
        except ApiError as error:
            if error.status_code != 404:
                raise
            payload = {
                'title': imported['title'],
                'company': imported.get('company'),
                'url': imported.get('url') or url,
                'status': args.status,
                **({'note': args.note} if args.note else {}),
                **({'description': imported['description']} if imported.get('description') else {}),
                **({'published_at': imported['published_at']} if imported.get('published_at') else {}),
                **({'skills': imported['skills']} if imported.get('skills') else {}),
            }
            item, created = await client.add_application(payload)
    else:
        payload = {
            'title': imported['title'],
            'company': imported.get('company'),
            'url': imported.get('url') or url,
            'status': args.status,
            **({'note': args.note} if args.note else {}),
            **({'description': imported['description']} if imported.get('description') else {}),
            **({'published_at': imported['published_at']} if imported.get('published_at') else {}),
            **({'skills': imported['skills']} if imported.get('skills') else {}),
        }
        item, created = await client.add_application(payload)

    if args.as_json:
        print(json.dumps({'created': created, 'application': item}, ensure_ascii=False, indent=2))
        return 0
    verb = 'Tracked' if created else 'Already tracked'
    console.print(
        f"[bold {GREEN}]{verb}[/] [{TEXT_MUTED}]{str(item.get('id', ''))[:8]}[/] "
        f"[bold #FAFAFA]{item.get('title')}[/] · {item.get('company') or '—'} "
        f"({item.get('status')})"
    )
    return 0


async def run_history(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    lang: str,
) -> int:
    data = await client.recommendation_history(limit=args.limit, fresh=True)
    items = data.get('items') or []
    if args.as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    if not items:
        console.print(f'[{TEXT_MUTED}]No saved recommendations yet. Run `careerflow match "python, sql"`.[/]')
        return 0
    tbl = Table(title='Saved recommendation history', border_style='#27272A', header_style='bold #A1A1AA')
    tbl.add_column('ID', style=TEXT_MUTED)
    tbl.add_column('Date', style=TEXT_MUTED)
    tbl.add_column('Profession')
    tbl.add_column('Score', justify='right')
    tbl.add_column('Done', justify='right')
    tbl.add_column('Skills', max_width=36, style=TEXT_MUTED)
    for item in items:
        results = item.get('results') or {}
        prof = item.get('selectedProfession') or item.get('top_profession') or results.get('top_profession') or ''
        score = (results.get('final_scores') or {}).get(prof)
        score_str = f'{round(float(score) * 100)}%' if isinstance(score, (int, float)) else '—'
        done = len((item.get('progress') or {}).get('done') or [])
        skills = (results.get('_formData') or {}).get('skills') or []
        tbl.add_row(
            str(item.get('id', ''))[:8],
            fmt_short_day(str(item.get('createdAt') or ''), lang) or '—',
            local_profession(str(prof), lang),
            score_str,
            str(done),
            ', '.join(str(s) for s in skills[:6]) + ('…' if len(skills) > 6 else ''),
        )
    console.print(tbl)
    return 0


async def run_roadmap(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    lang: str,
) -> int:
    history = await client.recommendation_history(limit=20, fresh=True)
    items = history.get('items') or []
    if not items:
        console.print(f'[{TEXT_MUTED}]No saved recommendations yet. Run `careerflow match "python, sql"` first.[/]')
        return 1

    if args.session_id:
        try:
            chosen = _match_id_prefix(items, args.session_id)
        except ValueError as error:
            console.print(f'[bold {RED}]Error:[/] {error}')
            return 2
        session_id = str(chosen['id'])
    else:
        session_id = str(items[0]['id'])

    state = await client.recommendation_state(session_id, fresh=True)
    results = state.get('results') or {}
    progress = dict(state.get('progress') or {})
    profession = (
        resolve_profession(args.profession)
        if args.profession
        else progress.get('selectedProfession') or results.get('top_profession') or ''
    )
    by_prof = (results.get('roadmaps_by_profession') or {}).get(profession) or {}
    roadmap = by_prof.get('roadmap_with_courses') or results.get('roadmap_with_courses') or {}
    if not roadmap:
        full_map = by_prof.get('gap') or by_prof.get('full') or results.get('full_roadmap') or {}
        roadmap = {cat: {s: {'courses': []} for s in (skills or [])} for cat, skills in full_map.items()}

    done_skills: list[str] = list(progress.get('doneSkills') or [])
    changed = False
    for raw_skill in (args.done or []):
        key = _find_roadmap_key(roadmap, raw_skill)
        if not key:
            console.print(f'[bold {RED}]Error:[/] Skill "{raw_skill}" is not in the {profession} roadmap.')
            return 2
        if key not in done_skills:
            done_skills.append(key)
            changed = True
    for raw_skill in (args.undone or []):
        key = _find_roadmap_key(roadmap, raw_skill)
        if not key:
            console.print(f'[bold {RED}]Error:[/] Skill "{raw_skill}" is not in the {profession} roadmap.')
            return 2
        if key in done_skills:
            done_skills.remove(key)
            changed = True

    if changed or (args.profession and progress.get('selectedProfession') != profession):
        saved = await client.save_roadmap_progress(
            session_id,
            {
                'doneSkills': done_skills,
                'categoryOrder': list(progress.get('categoryOrder') or list(roadmap.keys())),
                'skillOrders': dict(progress.get('skillOrders') or {}),
                'selectedProfession': profession,
            },
        )
        progress = saved.get('progress') or progress

    if args.as_json:
        print(json.dumps({
            'session_id': session_id,
            'profession': profession,
            'done_skills': done_skills,
            'roadmap': roadmap,
        }, ensure_ascii=False, indent=2))
        return 0

    done_set = set(done_skills)
    total_steps = sum(len(entries or {}) for entries in roadmap.values())
    done_count = sum(
        1 for cat, entries in roadmap.items() for sk in (entries or {}) if f'{cat}::{sk}' in done_set
    )
    lines: list[str] = [
        (
            f'[bold #FAFAFA]{local_profession(str(profession), lang)}[/]  ·  '
            f'[bold {GREEN}]{done_count}/{total_steps}[/] completed  '
            f'[{TEXT_MUTED}](session {session_id[:8]})[/]'
        )
    ]
    for category, entries in roadmap.items():
        if not entries:
            continue
        lines.append(f'\n[bold #A1A1AA]{category.replace("_", " ").upper()}[/]')
        for skill, info in entries.items():
            key = f'{category}::{skill}'
            mark = f'[bold {GREEN}][x][/]' if key in done_set else f'[{TEXT_MUTED}][ ][/]'
            courses = (info or {}).get('courses') or [] if isinstance(info, dict) else []
            course_str = ''
            if courses:
                first = courses[0]
                title = str(first.get('title') or '')[:46]
                url = str(first.get('course_url') or '')
                course_str = f'  [{TEXT_MUTED}]→[/] [underline #A1A1AA link={url}]{title}[/]' if url else f'  → {title}'
            lines.append(f'  {mark} {skill_label(skill)}{course_str}')
    lines.append(f'\n[{TEXT_MUTED}]Toggle steps: careerflow roadmap --done <skill> | --undone <skill>[/]')
    console.print(Panel('\n'.join(lines), title='Learning roadmap', border_style='#27272A'))
    return 0


async def run_courses(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    lang: str,
) -> int:
    skill = args.skill.strip()
    if not skill:
        console.print(f'[bold {RED}]Error:[/] Provide a skill name, e.g. `careerflow courses "power bi"`.')
        return 2
    filters = {'price': 'free'} if args.free else {}
    data = await client.filter_courses([skill], lang=lang, filters=filters)
    by_skill = data.get('courses_by_skills') or {}
    courses = by_skill.get(skill) or by_skill.get(skill.lower()) or next(iter(by_skill.values()), [])
    if args.as_json:
        print(json.dumps({'skill': skill, 'courses': courses}, ensure_ascii=False, indent=2))
        return 0
    if not courses:
        console.print(f'[{TEXT_MUTED}]No courses found for "{skill}".[/]')
        return 0
    tbl = Table(title=f'Courses for {skill_label(skill)}', border_style='#27272A', header_style='bold #A1A1AA')
    tbl.add_column('Course', max_width=50)
    tbl.add_column('Platform', max_width=18)
    tbl.add_column('Price')
    tbl.add_column('Rating', justify='right')
    for course in courses[:10]:
        title = str(course.get('title') or '')
        url = str(course.get('course_url') or '')
        cell = Text(title, style=f'link {url}') if url else Text(title)
        price = str(course.get('price_type') or '—')
        rating = f"{float(course['rating']):.1f}" if course.get('rating') else '—'
        tbl.add_row(cell, str(course.get('platform') or '—'), price, rating)
    console.print(tbl)
    return 0


async def run_ask(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
) -> int:
    question = args.question.strip()
    if not question:
        console.print(f'[bold {RED}]Error:[/] Provide a career question, e.g. `careerflow ask "What should I learn next?"`.')
        return 2
    creds = resolve_llm_env(args.provider)
    if creds is None:
        console.print(
            f'[bold {RED}]Missing AI API key in environment.[/] Set [bold #FAFAFA]GEMINI_API_KEY[/] '
            f'or [bold #FAFAFA]ANTHROPIC_API_KEY[/] in your shell (keys are never saved to disk).'
        )
        return 2
    provider, api_key = creds

    session_id = args.session
    if not session_id and client.is_authenticated:
        history = await client.recommendation_history(limit=1, fresh=True)
        items = history.get('items') or []
        if items:
            session_id = str(items[0]['id'])
    if not session_id:
        if cfg.skills:
            rec = await client.recommend(cfg.skills, lang=lang)
            session_id = str(rec['session_id'])
        else:
            console.print(
                f'[bold {RED}]No recommendation session found.[/] Run `careerflow match "python, sql"` '
                f'or sign in with `careerflow login` first.'
            )
            return 2

    answer = await client.chat_stream(
        session_id,
        question,
        provider=provider,
        api_key=api_key,
        lang=lang,
        deep=bool(args.deep),
    )
    if args.as_json:
        print(json.dumps({'provider': provider, 'session_id': session_id, 'response': answer}, ensure_ascii=False, indent=2))
        return 0
    console.print(Panel(answer or '(empty response)', title=f'CareerFlow Assistant ({provider})', border_style='#3F3F46'))
    return 0


async def run_telegram(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
) -> int:
    action = getattr(args, 'tg_action', None) or 'status'
    if action == 'link':
        data = await client.telegram_link_start()
        if args.as_json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return 0
        url = str(data['url'])
        mins = max(1, int(data.get('expires_in', 900)) // 60)
        console.print(
            f'Open this link and press [bold #FAFAFA]Start[/] in Telegram (expires in {mins} min):\n'
            f'  [underline {GREEN} link={url}]{url}[/]'
        )
        if not args.no_browser:
            with contextlib.suppress(webbrowser.Error, OSError):
                webbrowser.open(url)
        return 0

    if action == 'unlink':
        await client.telegram_link_delete()
        if args.as_json:
            print(json.dumps({'linked': False}, indent=2))
            return 0
        console.print(f'[bold {GREEN}]Unlinked[/] Telegram reminders from your account.')
        return 0

    data = await client.telegram_link_status(fresh=True)
    if args.as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    if not data.get('available'):
        console.print(f'[{TEXT_MUTED}]Telegram reminders bot is not configured on this server.[/]')
        return 0
    if data.get('linked'):
        console.print(f'Telegram reminders: [bold {GREEN}]linked[/]. Run `careerflow telegram unlink` to disconnect.')
    else:
        console.print(f'Telegram reminders: [{TEXT_MUTED}]not linked[/]. Run [bold #FAFAFA]careerflow telegram link[/] to connect.')
    return 0
