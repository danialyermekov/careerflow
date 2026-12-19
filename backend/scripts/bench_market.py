"""Reproducible local benchmark for CareerFlow backend memory (RSS) and latency.

Runs a temporary local PostgreSQL instance via `pgserver` (installed on the fly with `uv run --with`),
seeds 24,000 synthetic vacancies plus `vacancy_daily`, then spawns a clean worker subprocess pointing
explicitly at that local `DATABASE_URL` so seeding memory never contaminates app RSS measurements.

Usage (from backend/):
    uv run --locked --with pgserver --with psutil python scripts/bench_market.py
    uv run --locked --with pgserver --with psutil python scripts/bench_market.py --profile --explain
"""
from __future__ import annotations

import argparse
import cProfile
import gc
import io
import json
import os
import pstats
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

PROFESSIONS = (
    'Backend Developer', 'Frontend Developer', 'Full Stack Developer', 'Data Analyst',
    'Data Scientist', 'Data Engineer', 'Machine Learning Engineer', 'DevOps Engineer',
    'QA Engineer', 'Mobile Developer', 'System Administrator', 'Cybersecurity Specialist',
    'UI/UX Designer', 'Product Manager', 'Project Manager', 'Business Analyst',
    '1C Developer', 'Game Developer', 'Database Administrator', 'Technical Support Engineer',
)
SKILLS_BY_PROFESSION = {
    'Backend Developer': ('python', 'sql', 'postgresql', 'docker', 'git', 'linux', 'redis', 'kafka', 'go', 'java', 'fastapi', 'ci/cd'),
    'Frontend Developer': ('javascript', 'typescript', 'react.js', 'html', 'css', 'vue.js', 'next.js', 'git', 'figma', 'node.js'),
    'Full Stack Developer': ('javascript', 'typescript', 'react.js', 'node.js', 'python', 'sql', 'postgresql', 'docker', 'git', 'rest api'),
    'Data Analyst': ('sql', 'python', 'excel', 'powerbi', 'tableau', 'statistics', 'a/b testing', 'postgresql', 'clickhouse'),
    'Data Scientist': ('python', 'sql', 'machine learning', 'pandas', 'numpy', 'scikit-learn', 'pytorch', 'statistics', 'docker', 'nlp'),
    'Data Engineer': ('python', 'sql', 'spark', 'airflow', 'kafka', 'postgresql', 'clickhouse', 'docker', 'etl', 'dbt', 'linux'),
    'Machine Learning Engineer': ('python', 'pytorch', 'machine learning', 'deep learning', 'docker', 'kubernetes', 'sql', 'mlops', 'llm', 'linux'),
    'DevOps Engineer': ('linux', 'docker', 'kubernetes', 'terraform', 'ansible', 'ci/cd', 'aws', 'monitoring', 'bash', 'networking'),
    'QA Engineer': ('manual testing', 'test automation', 'python', 'sql', 'postman', 'selenium', 'playwright', 'jira', 'git', 'ci/cd'),
    'Mobile Developer': ('kotlin', 'swift', 'android', 'ios', 'flutter', 'dart', 'git', 'rest api', 'ci/cd'),
    'System Administrator': ('linux', 'windows server', 'active directory', 'networking', 'vmware', 'zabbix', 'vpn', 'bash', 'docker'),
    'Cybersecurity Specialist': ('linux', 'networking', 'siem', 'soc', 'owasp', 'firewalls', 'iso 27001', 'python', 'iam'),
    'UI/UX Designer': ('figma', 'ux research', 'prototyping', 'design systems', 'adobe photoshop', 'adobe illustrator', 'html', 'css'),
    'Product Manager': ('product management', 'product analytics', 'agile', 'jira', 'sql', 'a/b testing', 'stakeholder management', 'figma'),
    'Project Manager': ('agile', 'jira', 'confluence', 'risk management', 'stakeholder management', 'ms project', 'pmp', 'bpmn'),
    'Business Analyst': ('requirements', 'bpmn', 'uml', 'sql', 'jira', 'confluence', 'excel', 'stakeholder management', 'powerbi'),
    '1C Developer': ('1c', 'sql', 'postgresql', 'git', 'rest api', 'requirements'),
    'Game Developer': ('c#', 'c++', 'git', 'python', 'linux', 'sql'),
    'Database Administrator': ('postgresql', 'sql', 'linux', 'monitoring', 'backup', 'redis', 'clickhouse', 'bash'),
    'Technical Support Engineer': ('linux', 'networking', 'sql', 'jira', 'windows server', 'active directory', 'itil'),
}
RU_CITIES = ('moscow', 'saint-petersburg', 'novosibirsk', 'yekaterinburg', 'kazan', 'nizhny-novgorod', 'samara', 'krasnodar', 'innopolis')
KZ_CITIES = ('almaty', 'astana', 'shymkent', 'karaganda', 'atyrau')
SENIORITIES = (None, None, 'junior', 'mid-level', 'senior', 'lead')
EXPERIENCES = (None, 'none', '1-3', '3-6', '6+')
WORK_FORMATS = ('office', 'hybrid', 'remote', None)
SOURCES = ('hh', 'hh', 'hh', 'hh', 'hh', 'freehire', 'himalayas', 'remoteok')


def _rss_mb() -> float:
    import psutil
    return psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)


def seed_database(uri: str, total_vacancies: int = 24_000, seed: int = 42) -> None:
    """Create schema/tables and bulk-insert deterministic synthetic vacancies and daily history."""
    import sqlalchemy as sa

    os.environ['DATABASE_URL'] = uri
    from domain.postings import market_day
    from infrastructure import database

    url = sa.make_url(uri).set(drivername='postgresql+psycopg')
    engine = sa.create_engine(url)
    with engine.begin() as conn:
        conn.execute(sa.text('CREATE SCHEMA IF NOT EXISTS careerflow'))
        database.metadata.create_all(conn)

    rng = random.Random(seed)
    now = datetime(2026, 12, 19, 8, 0, tzinfo=timezone.utc)
    today = market_day(now)
    companies = [f'TechCorp {i}' if i % 5 else f'ООО Компания {i}' for i in range(1, 801)]

    rows: list[dict] = []
    # 18,000 RU in-country, 2,000 remote RU+KZ/worldwide, 4,000 KZ in-country = 24,000 total
    for idx in range(total_vacancies):
        profession = PROFESSIONS[idx % len(PROFESSIONS)]
        pool = SKILLS_BY_PROFESSION[profession]
        k_req = rng.randint(3, min(7, len(pool)))
        skills = rng.sample(pool, k_req)
        nice_skills = rng.sample(pool, rng.randint(0, 2))

        if idx < 18_000:
            loc_country = 'RU'
            city = rng.choice(RU_CITIES)
            source = 'hh' if rng.random() < 0.9 else 'freehire'
            worldwide = False
            eligible = ['RU']
            work_format = rng.choice(WORK_FORMATS)
            is_remote = work_format == 'remote'
            currency = 'RUB'
        elif idx < 20_000:
            loc_country = None
            city = None
            source = rng.choice(('freehire', 'himalayas', 'remoteok'))
            worldwide = rng.random() < 0.65
            eligible = [] if worldwide else ['KZ', 'RU']
            work_format = 'remote'
            is_remote = True
            currency = 'USD'
        else:
            loc_country = 'KZ'
            city = rng.choice(KZ_CITIES)
            source = 'hh' if rng.random() < 0.85 else 'freehire'
            worldwide = False
            eligible = ['KZ']
            work_format = rng.choice(WORK_FORMATS)
            is_remote = work_format == 'remote'
            currency = 'KZT'

        age_days = rng.randint(0, 29)
        first_seen = now - timedelta(days=age_days, hours=rng.randint(0, 12))
        # ~88% open on latest day, ~12% closed earlier in the 30-day window
        if rng.random() < 0.88:
            last_seen = now - timedelta(minutes=rng.randint(0, 180))
        else:
            last_seen = now - timedelta(days=rng.randint(1, max(1, age_days)))
            if last_seen < first_seen:
                last_seen = first_seen
        published = first_seen - timedelta(days=rng.randint(0, 5))

        exp = rng.choice(EXPERIENCES) if source == 'hh' else None
        seniority = rng.choice(SENIORITIES)
        prefix = 'Junior ' if exp == 'none' else ('Senior ' if exp == '6+' else '')
        # ~3% reposts with same company + title
        company = companies[idx % len(companies)]
        title_num = (idx // 30) if (idx % 33 == 0) else idx
        title = f'{prefix}{profession} #{title_num}'

        has_sal = rng.random() < 0.35
        if has_sal:
            if currency == 'RUB':
                sal_min = rng.randint(80, 320) * 1000
                sal_max = sal_min + rng.randint(20, 120) * 1000
                sal_period = 'month'
            elif currency == 'KZT':
                sal_min = rng.randint(300, 1400) * 1000
                sal_max = sal_min + rng.randint(100, 500) * 1000
                sal_period = 'month'
            else:
                sal_min = rng.randint(2500, 7500)
                sal_max = sal_min + rng.randint(500, 2500)
                sal_period = 'month'
        else:
            sal_min = sal_max = None
            currency = sal_period = None

        rows.append({
            'source': source,
            'source_id': f's-{idx}',
            'title': title,
            'company': company,
            'url': f'https://example.test/vacancy/{idx}',
            'profession': profession,
            'skills': skills,
            'nice_skills': nice_skills,
            'location_country': loc_country,
            'location_city': city,
            'work_format': work_format,
            'is_remote': is_remote,
            'worldwide': worldwide,
            'eligible_countries': eligible,
            'seniority': seniority,
            'experience': exp,
            'salary_min': sal_min,
            'salary_max': sal_max,
            'salary_currency': currency,
            'salary_period': sal_period,
            'skills_partial': False,
            'description': None,
            'published_at': published,
            'first_seen_at': first_seen,
            'last_seen_at': last_seen,
        })

    # Bulk insert vacancies in chunks
    with engine.begin() as conn:
        for i in range(0, len(rows), 2000):
            conn.execute(sa.insert(database.vacancies), rows[i:i + 2000])

    # Build realistic vacancy_daily rows for 30 days for RU and KZ
    daily_rows: list[dict] = []
    for country in ('RU', 'KZ'):
        base_mult = 900 if country == 'RU' else 200
        for offset in range(30):
            day = today - timedelta(days=29 - offset)
            for prof in PROFESSIONS:
                open_cnt = base_mult + (offset * 3) + (hash((country, prof)) % 80)
                new_cnt = max(5, open_cnt // 18)
                daily_rows.append({
                    'day': day,
                    'country': country,
                    'profession': prof,
                    'skill': '',
                    'open_vacancies': open_cnt,
                    'new_vacancies': new_cnt,
                    'reconstructed': False,
                })
                for skill in SKILLS_BY_PROFESSION[prof][:6]:
                    daily_rows.append({
                        'day': day,
                        'country': country,
                        'profession': prof,
                        'skill': skill,
                        'open_vacancies': max(10, open_cnt // 2),
                        'new_vacancies': max(2, new_cnt // 2),
                        'reconstructed': False,
                    })

    with engine.begin() as conn:
        for i in range(0, len(daily_rows), 5000):
            conn.execute(sa.insert(database.vacancy_daily), daily_rows[i:i + 5000])
        conn.execute(sa.text('ANALYZE careerflow.vacancies'))
        conn.execute(sa.text('ANALYZE careerflow.vacancy_daily'))
    engine.dispose()


def run_worker(uri: str, do_profile: bool, do_explain: bool, as_json: bool) -> None:
    """Measure clean app startup, endpoint cold/warm times, RSS, peak RSS, and optional profiles."""
    import sqlalchemy as sa

    # Point strictly to local pgserver BEFORE importing any application modules.
    os.environ['DATABASE_URL'] = uri
    os.environ['WARM_UP_ON_START'] = 'false'
    os.environ['SUPABASE_URL'] = ''
    os.environ['SUPABASE_PUBLISHABLE_KEY'] = ''

    peak_rss = [0.0]
    stop_sampler = threading.Event()

    def sampler():
        while not stop_sampler.is_set():
            cur = _rss_mb()
            if cur > peak_rss[0]:
                peak_rss[0] = cur
            time.sleep(0.02)

    t_sampler = threading.Thread(target=sampler, daemon=True)
    t_sampler.start()

    t_import0 = time.perf_counter()
    import main
    from fastapi.testclient import TestClient
    from infrastructure import database
    import_s = time.perf_counter() - t_import0

    # Replace get_engine to connect to local non-SSL pgserver with production pool settings.
    local_url = sa.make_url(uri).set(drivername='postgresql+psycopg')
    local_engine = sa.create_engine(
        local_url,
        pool_size=5,
        max_overflow=5,
        pool_pre_ping=True,
        pool_recycle=300,
        hide_parameters=True,
        connect_args={'connect_timeout': 10},
    )
    database.get_engine.cache_clear()
    database.get_engine = lambda: local_engine  # type: ignore[assignment]
    # Freeze database.now() to match seeded dataset timestamp.
    fixed_now = datetime(2026, 12, 19, 8, 30, tzinfo=timezone.utc)
    database.now = lambda: fixed_now  # type: ignore[assignment]

    gc.collect()
    startup_rss = _rss_mb()
    loaded_heavy = {m: (m in sys.modules) for m in ('numpy', 'pandas', 'sklearn', 'joblib')}

    results: dict = {
        'import_s': round(import_s, 3),
        'startup_rss_mb': round(startup_rss, 1),
        'loaded_at_start': loaded_heavy,
        'endpoints': [],
    }

    if do_profile:
        tracemalloc.start()

    client = TestClient(main.app)

    # Clear rate limits helper so sequential measurements never trip 429
    from core import security

    def reset_limits():
        with security.lock:
            security.buckets.clear()

    def measure(label: str, method: str, path: str, **kwargs):
        reset_limits()
        t0 = time.perf_counter()
        r1 = client.request(method, path, **kwargs)
        cold_ms = (time.perf_counter() - t0) * 1000.0
        assert r1.status_code == 200, f'{label} cold failed: {r1.status_code} {r1.text[:200]}'
        rss_after = _rss_mb()

        reset_limits()
        t1 = time.perf_counter()
        r2 = client.request(method, path, **kwargs)
        warm_ms = (time.perf_counter() - t1) * 1000.0
        assert r2.status_code == 200, f'{label} warm failed: {r2.status_code}'

        entry = {
            'label': label,
            'cold_ms': round(cold_ms, 1),
            'warm_ms': round(warm_ms, 1),
            'rss_mb': round(rss_after, 1),
        }
        results['endpoints'].append(entry)
        return r1

    # 1. Sequential market sections (RU ~20k postings)
    measure('GET /health', 'GET', '/health')
    measure('GET /market/history?country=ru', 'GET', '/market/history?country=ru')
    measure('GET /market/history?place=country&country=ru', 'GET', '/market/history?place=country&country=ru')
    measure('GET /market/skills/history?place=country&country=ru', 'GET', '/market/skills/history?place=country&country=ru')
    measure('GET /market/vacancies?country=ru', 'GET', '/market/vacancies?country=ru')
    measure('POST /market/vacancies/match (ru)', 'POST', '/market/vacancies/match',
            json={'country': 'ru', 'skills': ['python', 'sql', 'docker']})
    measure('GET /market/companies?country=ru', 'GET', '/market/companies?country=ru')
    measure('GET /market/professions?country=ru', 'GET', '/market/professions?country=ru')
    measure('GET /market/juniors?country=ru', 'GET', '/market/juniors?country=ru')
    measure('GET /market/salaries?profession=Backend Developer&country=ru', 'GET',
            '/market/salaries?profession=Backend%20Developer&country=ru')

    gc.collect()
    after_sections_rss = _rss_mb()
    results['after_sections_rss_mb'] = round(after_sections_rss, 1)

    if do_profile:
        snap = tracemalloc.take_snapshot()
        top_mem = []
        for stat in snap.statistics('lineno')[:15]:
            top_mem.append(f'{stat.size / (1024 * 1024):.2f} MB | {stat.count} objs | {stat.traceback}')
        results['tracemalloc_top'] = top_mem
        tracemalloc.stop()

    # 2. Peak RSS under 5 concurrent heavy filtered requests
    reset_limits()
    heavy_urls = [
        '/market/history?place=remote&country=ru',
        '/market/history?level=junior&country=ru',
        '/market/history?level=middle&country=ru',
        '/market/history?level=senior&country=ru',
        '/market/history?level=lead&country=ru',
    ]
    peak_before = _rss_mb()
    t_conc0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=5) as pool:
        resps = list(pool.map(lambda u: client.get(u), heavy_urls))
    conc_ms = (time.perf_counter() - t_conc0) * 1000.0
    assert all(r.status_code == 200 for r in resps)
    results['concurrent_5_heavy_ms'] = round(conc_ms, 1)
    results['peak_rss_before_courses_mb'] = round(max(peak_rss[0], peak_before), 1)

    # 3. Lazy course catalog load
    rss_pre_courses = _rss_mb()
    measure('POST /courses/filter', 'POST', '/courses/filter',
            json={'skills_gaps': ['python', 'sql', 'docker', '1c', 'java'], 'lang': 'ru', 'filters': {}})
    rss_post_courses = _rss_mb()
    results['courses_rss_delta_mb'] = round(rss_post_courses - rss_pre_courses, 1)
    results['overall_peak_rss_mb'] = round(peak_rss[0], 1)

    # 4. Rate limiter micro-benchmark at 1,000 and 9,000 IPs
    rl_stats = {}
    for n_ips in (1000, 9000):
        reset_limits()
        now_t = time.monotonic()
        with security.lock:
            for i in range(n_ips):
                security.buckets[(f'10.0.{i // 256}.{i % 256}', 'market-read')] = security.deque([now_t])
        iters = 200
        t_rl0 = time.perf_counter()
        for j in range(iters):
            security._allowed((f'192.168.1.{j % 50}', 'market-read'), security.MARKET_READ_LIMIT)
        rl_stats[n_ips] = round(((time.perf_counter() - t_rl0) / iters) * 1000.0, 4)
    results['rate_limiter_ms_per_call'] = rl_stats

    # 5. Optional cProfile on hottest paths (fresh cache)
    if do_profile:
        from api.routes import vacancies as vac_routes
        ru_hist, ru_vac = vac_routes.MARKETS['RU']
        ru_hist._cache.clear()
        pr = cProfile.Profile()
        pr.enable()
        client.get('/market/history?place=country&country=ru')
        client.get('/market/juniors?country=ru')
        client.get('/market/professions?country=ru')
        client.get('/market/vacancies?country=ru&q=developer&has_salary=true&sort=salary')
        pr.disable()
        buf = io.StringIO()
        pstats.Stats(pr, stream=buf).sort_stats('cumtime').print_stats(25)
        results['cprofile_top'] = buf.getvalue()

    # 6. Optional SQL EXPLAIN ANALYZE
    if do_explain:
        from domain.postings import day_start, market_day
        since_day = market_day(fixed_now) - timedelta(days=29)
        queries = {
            'max_last_seen_ru': sa.select(sa.func.max(database.vacancies.c.last_seen_at)).where(database._open_to('RU')),
            'list_market_postings_ru': sa.select(
                database.vacancies.c.source, database.vacancies.c.profession, database.vacancies.c.skills,
                database.vacancies.c.company, database.vacancies.c.title, database.vacancies.c.seniority,
                database.vacancies.c.experience, database.vacancies.c.location_country,
                database.vacancies.c.location_city, database.vacancies.c.work_format, database.vacancies.c.is_remote,
                database.vacancies.c.published_at, database.vacancies.c.first_seen_at, database.vacancies.c.last_seen_at,
            ).where(database.vacancies.c.last_seen_at >= day_start(since_day), database._open_to('RU')),
            'list_recent_vacancies_ru': sa.select(
                *[c for c in database.vacancies.c if c.name != 'description']
            ).where(
                database.vacancies.c.last_seen_at >= day_start(market_day(fixed_now)),
                database._fresh(fixed_now),
                database._open_to('RU'),
            ).order_by(database.vacancies.c.published_at.desc().nulls_last()).limit(40000),
            'list_source_first_seen_ru': sa.select(
                database.vacancies.c.source, sa.func.min(database.vacancies.c.first_seen_at)
            ).where(database._open_to('RU')).group_by(database.vacancies.c.source),
            'vacancy_daily_totals_ru': sa.select(
                database.vacancy_daily.c.day, database.vacancy_daily.c.profession,
                database.vacancy_daily.c.open_vacancies, database.vacancy_daily.c.new_vacancies,
                database.vacancy_daily.c.reconstructed,
            ).where(
                database.vacancy_daily.c.country == 'RU',
                database.vacancy_daily.c.skill == '',
                database.vacancy_daily.c.day >= since_day,
            ),
            'vacancy_daily_skills_ru': sa.select(
                database.vacancy_daily.c.day, database.vacancy_daily.c.skill,
                sa.func.sum(database.vacancy_daily.c.open_vacancies),
            ).where(
                database.vacancy_daily.c.country == 'RU',
                database.vacancy_daily.c.skill != '',
                database.vacancy_daily.c.day >= since_day,
            ).group_by(database.vacancy_daily.c.day, database.vacancy_daily.c.skill),
        }
        explains = {}
        with local_engine.connect() as conn:
            for name, stmt in queries.items():
                compiled = stmt.compile(dialect=local_engine.dialect, compile_kwargs={'literal_binds': True})
                plan_rows = conn.execute(sa.text(f'EXPLAIN (ANALYZE, BUFFERS) {compiled}')).scalars().all()
                explains[name] = '\n'.join(plan_rows)
        results['explains'] = explains

    stop_sampler.set()
    t_sampler.join(timeout=1.0)
    local_engine.dispose()

    if as_json:
        print(json.dumps(results, indent=2))
        return

    print(f"Import time: {results['import_s']:.3f}s | Startup RSS: {results['startup_rss_mb']:.1f} MB")
    print(f"Heavy modules imported at startup: {results['loaded_at_start']}")
    print()
    print('| Endpoint | Cold (ms) | Warm (ms) | RSS after (MB) |')
    print('| --- | ---: | ---: | ---: |')
    for ep in results['endpoints']:
        print(f"| {ep['label']} | {ep['cold_ms']:.1f} | {ep['warm_ms']:.1f} | {ep['rss_mb']:.1f} |")
    print()
    print(f"After all market sections RSS: {results['after_sections_rss_mb']:.1f} MB")
    print(f"5 concurrent heavy filters: {results['concurrent_5_heavy_ms']:.1f} ms | Peak RSS (pre-courses): {results['peak_rss_before_courses_mb']:.1f} MB")
    print(f"Courses catalog RSS delta: +{results['courses_rss_delta_mb']:.1f} MB | Overall Peak RSS: {results['overall_peak_rss_mb']:.1f} MB")
    print(f"Rate limiter _allowed(): 1000 IPs = {rl_stats[1000]:.4f} ms, 9000 IPs = {rl_stats[9000]:.4f} ms")

    if do_profile:
        print('\n=== TRACEMALLOC TOP 15 (after market sections) ===')
        for line in results['tracemalloc_top']:
            print(line)
        print('\n=== CPROFILE TOP 25 (cumtime) ===')
        print(results['cprofile_top'])

    if do_explain:
        print('\n=== SQL EXPLAIN (ANALYZE, BUFFERS) ===')
        for name, plan in results['explains'].items():
            print(f'\n--- {name} ---')
            print(plan)


def main_cli() -> None:
    parser = argparse.ArgumentParser(description='CareerFlow backend local memory and latency benchmark')
    parser.add_argument('--vacancies', type=int, default=24_000, help='Number of synthetic vacancies to seed')
    parser.add_argument('--profile', action='store_true', help='Include cProfile and tracemalloc diagnostics')
    parser.add_argument('--explain', action='store_true', help='Run EXPLAIN (ANALYZE, BUFFERS) on market SQL queries')
    parser.add_argument('--json', action='store_true', help='Print raw JSON results')
    parser.add_argument('--worker', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--uri', type=str, default='', help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.worker:
        run_worker(args.uri, args.profile, args.explain, args.json)
        return

    import pgserver

    pg_dir = Path(tempfile.mkdtemp(prefix='cf_bench_pg_'))
    server = None
    try:
        server = pgserver.get_server(str(pg_dir))
        uri = server.get_uri()
        seed_database(uri, total_vacancies=args.vacancies)
        cmd = [sys.executable, str(Path(__file__).resolve()), '--worker', '--uri', uri]
        if args.profile:
            cmd.append('--profile')
        if args.explain:
            cmd.append('--explain')
        if args.json:
            cmd.append('--json')
        env = os.environ.copy()
        env['DATABASE_URL'] = uri
        env['WARM_UP_ON_START'] = 'false'
        proc = subprocess.run(cmd, env=env, cwd=str(BACKEND_DIR), check=False)
        sys.exit(proc.returncode)
    finally:
        if server is not None:
            try:
                server.cleanup()
            except Exception:
                pass
        shutil.rmtree(pg_dir, ignore_errors=True)


if __name__ == '__main__':
    main_cli()
