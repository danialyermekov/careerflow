"""The test database gives each thread its own transaction, as Postgres does.

Requests start background writes (usage events, course lookups). With one shared SQLite connection, a rollback in
the background thread also discarded the request's uncommitted rows, which made signed-in tests fail at random in CI.
"""
import threading
import time

import sqlalchemy as sa

from infrastructure import database


def test_a_background_rollback_keeps_the_rows_of_another_transaction(isolated_db):
    inserted, finished = threading.Event(), threading.Event()

    def background():
        inserted.wait(5)
        try:
            with database.get_connection() as conn:
                conn.execute(database.usage_events.insert().values(id='e1', name='page_view', visitor='v', created_at=database.now()))
                raise RuntimeError('background write fails')
        except RuntimeError:
            pass
        finally:
            finished.set()

    thread = threading.Thread(target=background)
    thread.start()
    with database.get_connection() as conn:
        conn.execute(database.vacancies.insert().values(
            source='himalayas', source_id='1', title='Data Analyst', profession='Data Analyst', url='https://example.com/1', skills=[], nice_skills=[],
            is_remote=True, worldwide=True, eligible_countries=[], first_seen_at=database.now(), last_seen_at=database.now()))
        inserted.set()
        finished.wait(0.3)  # the background transaction either waits for this one or, on a shared connection, rolls it back
        time.sleep(0.05)
    thread.join(5)
    with database.get_connection() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(database.vacancies)) == 1
        assert conn.scalar(sa.select(sa.func.count()).select_from(database.usage_events)) == 0
