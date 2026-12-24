"""The site's connections to PostgreSQL: how many, and how long a query or a wait may last."""
from contextlib import nullcontext

import pytest
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from infrastructure import database, tables


@pytest.fixture
def engine(monkeypatch):
    monkeypatch.setattr(database, 'DATABASE_URL', 'postgresql://user:secret@localhost/db')
    build = database.get_engine.__wrapped__  # not the cached engine other tests replace

    def make(web: bool) -> sa.Engine:
        monkeypatch.setattr(database, '_web_limits', web)
        return build()
    return make


class Connection:
    def __init__(self):
        self.executed, self.commits = [], 0

    def cursor(self):
        return nullcontext(self)

    def execute(self, statement):
        self.executed.append(statement)

    def commit(self):
        self.commits += 1


def limits(engine: sa.Engine):
    return [listener for listener in engine.pool.dispatch.connect if getattr(listener, '__name__', '') == 'limit_connection']


def test_site_connections_give_up_on_stuck_queries_and_jobs_do_not(engine):
    connection = Connection()
    [limit] = limits(engine(True))
    limit(connection, None)
    assert connection.executed == ["SET statement_timeout = '15s'", "SET lock_timeout = '5s'",
                                   "SET idle_in_transaction_session_timeout = '30s'"]
    assert connection.commits == 1  # or the pool's rollback would undo the settings
    assert limits(engine(False)) == []


def test_two_servers_and_the_collector_fit_the_session_pooler(engine):
    pool = engine(True).pool
    assert 2 * (pool.size() + pool._max_overflow) + 1 <= 15
    assert pool.timeout() <= 10


def test_daily_totals_are_asked_for_the_way_the_index_is_written():
    """PostgreSQL uses a partial index only for a condition it can see in the query, not for a value sent apart."""
    assert str(tables.NO_SKILL.compile(dialect=postgresql.dialect())) == "careerflow.vacancy_daily.skill = ''"
