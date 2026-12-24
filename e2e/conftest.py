"""End-to-end checks: the built site, the API and the released CLI against one server on a throwaway Postgres.

    npm --prefix frontend run build     (with the public test fixtures of .github/workflows/ci.yml)
    E2E_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/e2e uv run --project backend pytest e2e

The database must be local: the run fills it with made-up vacancies. Sign-in is a stand-in for Supabase that knows
the people in TOKENS; nothing here talks to the internet.
"""
import hashlib
import http.server
import json
import os
import random
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest

BACKEND = Path(__file__).parents[1] / 'backend'
PORT, AUTH_PORT = 8765, 8766
URL = f'http://localhost:{PORT}'
TOKENS = ('user-guest', 'user-searches', 'user-cli', 'user-applications', 'user-plan')
CITIES = {'KZ': ['almaty', 'astana'], 'RU': ['moscow', 'kazan']}


def user_of(token: str) -> dict:
    return {'id': str(uuid.UUID(hashlib.md5(token.encode()).hexdigest())), 'email': f'{token}@example.test', 'aud': 'authenticated',
            'app_metadata': {'provider': 'google'}, 'user_metadata': {'full_name': token}}


class Auth(http.server.BaseHTTPRequestHandler):
    """Supabase's /auth/v1/user."""

    def do_GET(self):
        token = self.headers.get('authorization', '').removeprefix('Bearer ')
        known = token in TOKENS
        body = json.dumps(user_of(token) if known else {'msg': 'invalid token'}).encode()
        self.send_response(200 if known else 401)
        self.send_header('content-type', 'application/json')
        self.send_header('content-length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass


def postings(country: str, count: int, now: datetime) -> list[dict]:
    """Made-up open postings of the market: every third states a salary, half are Data Analyst jobs."""
    rng = random.Random(country)
    rows = []
    for number in range(count):
        first = now - timedelta(days=rng.random() * 25)
        profession = 'Data Analyst' if number % 2 else 'Backend Developer'
        skills = ['sql', 'python', 'excel', 'power bi'] if number % 2 else ['go', 'sql', 'docker', 'kubernetes']
        low = rng.randrange(150, 300) * 1000 if country == 'RU' else rng.randrange(400, 900) * 1000
        rows.append({
            'source': 'hh', 'source_id': f'{country}{number}', 'title': f'{"Junior " if number % 5 == 0 else ""}{profession} {country}{number}',
            'company': f'Company {country}{number % 7}', 'url': f'https://hh.{"ru" if country == "RU" else "kz"}/vacancy/{number}',
            'profession': profession, 'skills': skills[:rng.randint(1, 4)], 'nice_skills': [], 'is_remote': False, 'worldwide': False,
            'location_country': country, 'location_city': CITIES[country][number // 2 % 2], 'work_format': rng.choice(['office', 'hybrid']),
            'eligible_countries': [], 'seniority': None, 'experience': rng.choice(['none', '1-3', '3-6']),
            'salary_min': None if number % 3 else low, 'salary_max': None, 'salary_currency': None if number % 3 else {'KZ': 'KZT', 'RU': 'RUB'}[country],
            'salary_period': None if number % 3 else 'month', 'published_at': first, 'first_seen_at': first, 'last_seen_at': now,
            'description': None, 'skills_partial': False})
    return rows


# What every Supabase database has and the migrations refer to.
SUPABASE = """
import sys
import sqlalchemy as sa
from infrastructure.database import get_engine
with get_engine().begin() as connection:
    for role in ('anon', 'authenticated', 'service_role'):
        if not connection.scalar(sa.text('SELECT 1 FROM pg_roles WHERE rolname = :role'), {'role': role}):
            connection.execute(sa.text(f'CREATE ROLE {role}'))
    connection.execute(sa.text('CREATE SCHEMA IF NOT EXISTS auth'))
    connection.execute(sa.text('CREATE TABLE IF NOT EXISTS auth.users (id uuid PRIMARY KEY)'))
    # Users of an earlier run go with everything they saved.
    connection.execute(sa.text('DELETE FROM auth.users'))
    connection.execute(sa.text('INSERT INTO auth.users VALUES (:id)'), [{'id': id} for id in sys.argv[1:]])
"""

SEED = """
import json, sys
from datetime import datetime
import sqlalchemy as sa
from infrastructure.database import get_connection
from infrastructure.tables import vacancies
from ingestion import analytics, history
data = json.load(sys.stdin)
now = datetime.fromisoformat(data['now'])
rows = [{key: datetime.fromisoformat(value) if key.endswith('_at') else value for key, value in row.items()} for row in data['rows']]
with get_connection() as connection:
    connection.execute(sa.delete(vacancies))
    connection.execute(sa.insert(vacancies), rows)
    history.record_places(connection, now, rebuild=True)
    analytics.record_analytics(connection, ('KZ', 'RU'), now, rebuild=True, hh_complete=True)
    history.record(connection, ('KZ', 'RU'), now, rebuild=True)
"""


@pytest.fixture(scope='session')
def server(tmp_path_factory):
    database = os.environ.get('E2E_DATABASE_URL', '')
    if urlsplit(database).hostname not in {'localhost', '127.0.0.1'}:
        pytest.exit('Set E2E_DATABASE_URL to a throwaway database on localhost: its vacancies are replaced.', returncode=2)
    env = {**os.environ, 'DATABASE_URL': database, 'SUPABASE_URL': f'http://127.0.0.1:{AUTH_PORT}', 'SUPABASE_PUBLISHABLE_KEY': 'sb_publishable_e2e',
           'SUPABASE_SECRET_KEY': 'sb_secret_e2e', 'CANONICAL_ORIGIN': URL, 'TELEGRAM_BOT_USERNAME': 'e2e_bot'}

    def python(*args: str, **kwargs) -> None:
        subprocess.run([sys.executable, *args], cwd=BACKEND, env=env, check=True, **kwargs)
    python('-c', SUPABASE, *(user_of(token)['id'] for token in TOKENS))
    python('-m', 'alembic', 'upgrade', 'head')
    now = datetime.now(timezone.utc)
    rows = [*postings('KZ', 60, now), *postings('RU', 60, now)]
    python('-c', SEED, input=json.dumps({'now': now.isoformat(), 'rows': rows}, default=lambda value: value.isoformat()).encode())

    auth = http.server.ThreadingHTTPServer(('127.0.0.1', AUTH_PORT), Auth)
    threading.Thread(target=auth.serve_forever, daemon=True).start()
    log = tmp_path_factory.mktemp('server') / 'uvicorn.log'
    with log.open('wb') as output:
        process = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'main:app', '--port', str(PORT)], cwd=BACKEND, env=env,
                                   stdout=output, stderr=subprocess.STDOUT)
    try:
        for _ in range(120):
            if process.poll() is not None:
                break
            try:
                if httpx.get(f'{URL}/ready', timeout=2).status_code == 200:
                    yield URL
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        pytest.fail(f'The server did not start:\n{log.read_text(errors="replace")[-4000:]}')
    finally:
        process.terminate()
        process.wait(timeout=20)
        auth.shutdown()
