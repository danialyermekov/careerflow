"""Benchmark POST /recommend latency and Server-Timing stages across cold, startup, warm, and signed-in paths.

Usage:
    # Local reproducible benchmark (startup contention, warm guest, warm signed-in user + SQL statement count):
    uv run python scripts/bench_recommend.py --local

    # Local benchmark reading live vacancy profiles from a dotenv file (writes stay isolated in-memory SQLite):
    uv run python scripts/bench_recommend.py --local --env-file .env

    # Measure a live or sleeping HTTP deployment (a: cold wake after 15+ min idle, c: warm guest):
    uv run python scripts/bench_recommend.py --url https://careerflow.live --scenario cold
    uv run python scripts/bench_recommend.py --url https://careerflow.live --scenario warm --runs 5

    # Measure a signed-in test account against a running server (token via CAREERFLOW_ACCESS_TOKEN or --token):
    uv run python scripts/bench_recommend.py --url http://127.0.0.1:8077 --scenario user --cleanup
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import statistics
import sys
import time
from typing import Any
from uuid import uuid4

import httpx
import sqlalchemy as sa
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from application.market_profiles import MARKET_MIN_SHARE, SKILL_CATEGORIES  # noqa: E402
from core.logging import RECOMMEND_STAGES  # noqa: E402

BENCH_PROFILE: dict[str, Any] = {
    'skills': ['Python', 'SQL', 'Pandas', 'Scikit-learn', 'Git'],
    'lang': 'ru',
}

SYNTHETIC_PROFESSIONS: dict[str, tuple[str, ...]] = {
    'Software Engineer': ('python', 'java', 'javascript', 'typescript', 'sql', 'docker', 'postgresql', 'ci/cd'),
    'Backend Developer': ('python', 'go', 'java', 'postgresql', 'redis', 'docker', 'kubernetes', 'kafka'),
    'Frontend Developer': ('javascript', 'typescript', 'react.js', 'html', 'css', 'vue.js', 'next.js', 'figma'),
    'Full-stack Developer': ('javascript', 'typescript', 'react.js', 'node.js', 'postgresql', 'docker', 'html', 'css'),
    'Data Analyst': ('sql', 'excel', 'python', 'powerbi', 'tableau', 'statistics', 'product analytics', 'a/b testing'),
    'Data Scientist': ('python', 'sql', 'machine learning', 'statistics', 'pandas', 'scikit-learn', 'pytorch', 'nlp'),
    'Machine Learning Engineer': ('python', 'pytorch', 'tensorflow', 'machine learning', 'deep learning', 'llm', 'docker', 'mlops'),
    'Data Engineer': ('python', 'sql', 'spark', 'airflow', 'kafka', 'dbt', 'snowflake', 'etl'),
    'Cloud Engineer': ('docker', 'kubernetes', 'aws', 'terraform', 'ci/cd', 'linux', 'ansible', 'monitoring'),
    'QA Engineer': ('test automation', 'manual testing', 'selenium', 'playwright', 'postman', 'python', 'sql', 'jmeter'),
    'Business Analyst': ('sql', 'bpmn', 'uml', 'requirements', 'jira', 'confluence', 'agile', 'excel'),
    'Product Manager': ('product management', 'agile', 'jira', 'product analytics', 'a/b testing', 'stakeholder management', 'figma', 'sql'),
    'Project Manager': ('agile', 'jira', 'confluence', 'risk management', 'stakeholder management', 'pmp', 'ms project', 'requirements'),
    'Security Engineer': ('siem', 'soc', 'iam', 'owasp', 'iso 27001', 'penetration testing', 'vulnerability management', 'linux'),
}


def parse_server_timing(header: str) -> dict[str, float]:
    parsed: dict[str, float] = {}
    for entry in header.split(','):
        parts = [part.strip() for part in entry.split(';') if part.strip()]
        if not parts:
            continue
        name = parts[0]
        for param in parts[1:]:
            if param.startswith('dur='):
                try:
                    parsed[name] = float(param[4:])
                except ValueError:
                    pass
    return parsed


def synthetic_vacancy_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    all_known = {skill for skills in SKILL_CATEGORIES.values() for skill in skills}
    for profession, skills in SYNTHETIC_PROFESSIONS.items():
        valid = [skill for skill in skills if skill in all_known]
        count = 40
        min_hits = max(1, int(count * MARKET_MIN_SHARE) + 2)
        for index in range(count):
            job_skills = [skill for pos, skill in enumerate(valid) if index < count - pos * 2 or index < min_hits]
            rows.append({'profession': profession, 'skills': job_skills})
    return rows


def format_row(label: str, client_ms: float, timings: dict[str, float], extra: str = '-') -> str:
    cells = [f'{timings.get(stage, 0.0):.1f}' if stage in timings else '-' for stage in RECOMMEND_STAGES]
    return f'| {label} | {client_ms:.1f} | ' + ' | '.join(cells) + f' | {extra} |'


def print_table(rows: list[str]) -> None:
    headers = ['Scenario', 'Client (ms)', *[f'{s} (ms)' for s in RECOMMEND_STAGES], 'Notes']
    sep = ['---', *(['---:'] * (len(RECOMMEND_STAGES) + 1)), '---']
    print('| ' + ' | '.join(headers) + ' |')
    print('| ' + ' | '.join(sep) + ' |')
    for row in rows:
        print(row)


def run_http_benchmark(base_url: str, scenario: str, runs: int, token: str | None, cleanup: bool, timeout: float) -> list[str]:
    url = base_url.rstrip('/') + '/recommend'
    guest_token = secrets.token_hex(32)
    headers: dict[str, str] = {}
    if scenario == 'user':
        if not token:
            raise SystemExit('Signed-in HTTP benchmark requires --token or CAREERFLOW_ACCESS_TOKEN.')
        headers['Authorization'] = f'Bearer {token}'
    else:
        headers['X-Guest-Token'] = guest_token

    rows: list[str] = []
    client_times: list[float] = []
    stage_samples: list[dict[str, float]] = []
    iterations = 1 if scenario in {'cold', 'startup'} else max(1, runs)

    with httpx.Client(timeout=timeout) as client:
        for idx in range(iterations):
            t0 = time.perf_counter()
            resp = client.post(url, json=BENCH_PROFILE, headers=headers)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            if resp.status_code != 200:
                raise SystemExit(f'POST /recommend failed with HTTP {resp.status_code}: {resp.text[:200]}')
            timings = parse_server_timing(resp.headers.get('server-timing', ''))
            client_times.append(elapsed_ms)
            stage_samples.append(timings)
            if iterations == 1:
                top = resp.json().get('top_profession', '')
                rows.append(format_row(f'{scenario} (HTTP)', elapsed_ms, timings, f'top={top}'))
        if iterations > 1:
            med_idx = sorted(range(iterations), key=lambda i: client_times[i])[iterations // 2]
            note = f'median of {iterations} (min={min(client_times):.1f}ms, max={max(client_times):.1f}ms)'
            rows.append(format_row(f'{scenario} (HTTP)', statistics.median(client_times), stage_samples[med_idx], note))
        if cleanup and scenario == 'user':
            del_resp = client.delete(base_url.rstrip('/') + '/recommendation/history', headers=headers)
            if del_resp.status_code != 200:
                print(f'Warning: history cleanup returned HTTP {del_resp.status_code}', file=sys.stderr)
    return rows


@contextmanager
def isolated_sqlite_for_writes(database_mod: Any, simulated_rtt_ms: float = 0.0):
    engine = sa.create_engine(
        'sqlite://',
        connect_args={'check_same_thread': False},
        poolclass=StaticPool,
        execution_options={'schema_translate_map': {'careerflow': None}},
    )
    counter = {'statements': 0, 'active': False}

    @sa.event.listens_for(engine, 'connect')
    def _fk(dbapi_conn, _record):
        dbapi_conn.execute('PRAGMA foreign_keys=ON')

    @sa.event.listens_for(engine, 'before_cursor_execute')
    def _count(_conn, _cursor, statement, _params, _context, _executemany):
        if counter['active'] and not statement.lstrip().upper().startswith('PRAGMA'):
            counter['statements'] += 1
            if simulated_rtt_ms > 0:
                time.sleep(simulated_rtt_ms / 1000.0)

    from infrastructure import tables

    tables.metadata.create_all(engine)
    original_get_engine = database_mod.get_engine
    database_mod.get_engine = lambda: engine
    try:
        yield counter
    finally:
        database_mod.get_engine = original_get_engine
        engine.dispose()


def configure_local_env(env_file: Path | None) -> bool:
    from core import settings as settings_mod
    from dotenv import dotenv_values

    if env_file is not None:
        resolved = env_file.resolve()
        if not resolved.is_file():
            raise SystemExit(f'Env file not found: {resolved}')
        loaded = dotenv_values(resolved)
        if loaded.get('DATABASE_URL'):
            os.environ.setdefault('DATABASE_URL', str(loaded['DATABASE_URL']))
    settings_mod.get_settings.cache_clear()
    has_db = bool(settings_mod.get_settings().database_url.get_secret_value())
    if has_db:
        import core.config as config_mod
        import infrastructure.database as database_mod

        db_url = settings_mod.get_settings().database_url.get_secret_value()
        config_mod.DATABASE_URL = db_url
        database_mod.DATABASE_URL = db_url
        database_mod.get_engine.cache_clear()
    return has_db


_BENCH_FINDER: Any = None


def seed_sqlite_skill_courses(profiles: dict[str, Any] | None, lang: str) -> None:
    global _BENCH_FINDER
    from infrastructure import content_store
    from infrastructure.ml.course_finder import CourseFinderService

    skills = sorted({skill for item in (profiles or {}).values() for skill in item.shares})
    if not skills:
        return
    if _BENCH_FINDER is None:
        _BENCH_FINDER = CourseFinderService()
    entries = [(skill, lang, _BENCH_FINDER.find_courses(skill, lang)) for skill in skills]
    content_store.upsert_skill_courses(entries)


def run_local_benchmark(runs: int, env_file: Path | None, simulated_rtt_ms: float,
                        precomputed_sqlite: bool = False) -> list[str]:
    from contextlib import ExitStack
    from fastapi.testclient import TestClient

    has_db = configure_local_env(env_file)
    from api import auth
    from application import market_profiles
    from core import security, settings as settings_mod
    from infrastructure import account_store, database, guest_sessions
    import main as app_main

    original_load_recent = market_profiles._load_recent
    market_note = 'live DB profiles'
    if precomputed_sqlite:
        cached_rows = market_profiles._load_recent() if has_db else synthetic_vacancy_rows()
        market_profiles._load_recent = lambda: cached_rows
        market_note = 'precomputed skill_courses (migrated)'
    elif not has_db:
        synthetic_rows = synthetic_vacancy_rows()
        market_profiles._load_recent = lambda: synthetic_rows
        market_note = 'synthetic 14-profession profiles'

    rows: list[str] = []
    os.environ['WARM_UP_ON_START'] = 'true'
    settings_mod.get_settings.cache_clear()
    guest_headers = {'X-Guest-Token': 'a' * 64}

    with ExitStack() as stack:
        if precomputed_sqlite:
            stack.enter_context(isolated_sqlite_for_writes(database, simulated_rtt_ms=0.0))
            built = market_profiles.build_profiles(market_profiles._load_recent())
            seed_sqlite_skill_courses(built, BENCH_PROFILE['lang'])

        app = app_main.create_app()
        try:
            t_boot = time.perf_counter()
            with TestClient(app) as client:
                # (b) First request immediately after startup while warm_up_in_background is running.
                t0 = time.perf_counter()
                first = client.post('/recommend', json=BENCH_PROFILE, headers=guest_headers)
                first_ms = (time.perf_counter() - t0) * 1000.0
                if first.status_code != 200:
                    raise SystemExit(f'Startup POST /recommend failed: {first.status_code} {first.text}')
                first_timings = parse_server_timing(first.headers.get('server-timing', ''))

                warm_thread = getattr(app.state.runtime, '_warm_up_thread', None)
                if warm_thread is not None:
                    warm_thread.join(timeout=120)
                full_warmup_ms = (time.perf_counter() - t_boot) * 1000.0
                loaded_models = sorted(app.state.runtime.instances.keys())
                rows.append(format_row(
                    'b. First request post-startup',
                    first_ms,
                    first_timings,
                    f'{market_note}; bg warm-up={full_warmup_ms:.0f}ms; loaded={",".join(loaded_models)}',
                ))

                # (c) Warm guest requests.
                guest_times: list[float] = []
                guest_timings: list[dict[str, float]] = []
                for _ in range(max(1, runs)):
                    security.buckets.clear()
                    t0 = time.perf_counter()
                    resp = client.post('/recommend', json=BENCH_PROFILE, headers=guest_headers)
                    elapsed = (time.perf_counter() - t0) * 1000.0
                    assert resp.status_code == 200, resp.text
                    guest_times.append(elapsed)
                    guest_timings.append(parse_server_timing(resp.headers.get('server-timing', '')))
                med = sorted(range(len(guest_times)), key=lambda i: guest_times[i])[len(guest_times) // 2]
                rows.append(format_row(
                    'c. Warm guest',
                    statistics.median(guest_times),
                    guest_timings[med],
                    f'median of {len(guest_times)} runs',
                ))

                # (d) Signed-in user request against isolated in-memory SQLite (never mutates remote DATABASE_URL).
                test_user = {'id': str(uuid4()), 'display_name': 'Bench User'}
                original_verify = auth.verify_access_token
                auth.verify_access_token = lambda _token: test_user
                current_profiles = app.state.runtime.get('market').get()
                try:
                    for label, rtt in [('d1. Warm user (local SQLite)', 0.0), (f'd2. Warm user (sim {simulated_rtt_ms:.0f}ms pooler RTT)', simulated_rtt_ms)]:
                        if rtt < 0:
                            continue
                        with isolated_sqlite_for_writes(database, simulated_rtt_ms=rtt) as sql_counter:
                            app.state.runtime.skill_courses_retry_at = 0.0
                            seed_sqlite_skill_courses(current_profiles, BENCH_PROFILE['lang'])
                            account_store.ensure_user(test_user)
                            security.buckets.clear()
                            sql_counter['statements'] = 0
                            sql_counter['active'] = True
                            t0 = time.perf_counter()
                            user_resp = client.post(
                                '/recommend',
                                json=BENCH_PROFILE,
                                headers={'Authorization': 'Bearer bench-token'},
                            )
                            user_ms = (time.perf_counter() - t0) * 1000.0
                            sql_counter['active'] = False
                            assert user_resp.status_code == 200, user_resp.text
                            user_timings = parse_server_timing(user_resp.headers.get('server-timing', ''))
                            rows.append(format_row(
                                label,
                                user_ms,
                                user_timings,
                                f'total SQL ops={sql_counter["statements"]} (save + 1 courses + 2 auth)',
                            ))
                finally:
                    auth.verify_access_token = original_verify
                    guest_sessions.sessions.clear()
        finally:
            market_profiles._load_recent = original_load_recent
            os.environ.pop('WARM_UP_ON_START', None)
            settings_mod.get_settings.cache_clear()
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--local', action='store_true', help='run reproducible in-process benchmark scenarios (b, c, d)')
    parser.add_argument('--url', help='base URL of a running CareerFlow deployment (e.g. https://careerflow.live)')
    parser.add_argument('--scenario', choices=('cold', 'startup', 'warm', 'user'), default='warm',
                        help='HTTP scenario when --url is used')
    parser.add_argument('--runs', type=int, default=5, help='repetitions for warm scenarios (default: 5)')
    parser.add_argument('--env-file', type=Path, help='optional dotenv file for read-only live vacancy profile loading in --local')
    parser.add_argument('--precomputed-sqlite', action='store_true',
                        help='benchmark post-migration path by pre-populating skill_courses in isolated SQLite')
    parser.add_argument('--simulated-rtt-ms', type=float, default=5.0,
                        help='simulated per-statement pooler RTT in ms for local signed-in comparison (default: 5.0)')
    parser.add_argument('--token', default=os.environ.get('CAREERFLOW_ACCESS_TOKEN'),
                        help='Supabase access token for --scenario user (or set CAREERFLOW_ACCESS_TOKEN)')
    parser.add_argument('--cleanup', action='store_true', help='call DELETE /recommendation/history after --scenario user')
    parser.add_argument('--timeout', type=float, default=90.0, help='HTTP timeout in seconds (default: 90 for cold wake)')
    args = parser.parse_args(argv)

    if args.url:
        rows = run_http_benchmark(args.url, args.scenario, args.runs, args.token, args.cleanup, args.timeout)
    else:
        rows = run_local_benchmark(args.runs, args.env_file, args.simulated_rtt_ms, args.precomputed_sqlite)
    print_table(rows)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
