"""What the database spends its space, time and connections on. Reads only; needs DATABASE_URL.

    uv run python -m scripts.db_report

Slow queries need the pg_stat_statements extension (Supabase has it on).
"""
import sqlalchemy as sa

from infrastructure.database import get_engine

SIZES = """
SELECT relname AS name, n_live_tup AS rows, pg_total_relation_size(relid) AS bytes, pg_indexes_size(relid) AS indexes, n_dead_tup AS dead
FROM pg_stat_user_tables WHERE schemaname = 'careerflow' ORDER BY bytes DESC LIMIT 15"""
# Tables with a row per day keep every day; the rest is limited by users or by retention.
DAILY = ('vacancy_daily', 'salary_daily', 'market_breakdown_daily', 'profession_metrics_daily')
RECENT = "SELECT count(*) / 14.0 FROM careerflow.{table} WHERE day > current_date - 14"
UNUSED = """
SELECT s.indexrelname AS name, pg_relation_size(s.indexrelid) AS bytes FROM pg_stat_user_indexes s
JOIN pg_index i USING (indexrelid) WHERE s.schemaname = 'careerflow' AND s.idx_scan = 0 AND NOT i.indisunique
ORDER BY bytes DESC LIMIT 10"""
CONNECTIONS = "SELECT coalesce(usename, '-') AS name, coalesce(state, '-') AS state, count(*) AS n FROM pg_stat_activity GROUP BY 1, 2 ORDER BY 3 DESC"
SLOW = """
SELECT calls, round(mean_exec_time::numeric, 1) AS mean, round(max_exec_time::numeric, 1) AS max,
       round((total_exec_time / 1000)::numeric, 1) AS total, left(regexp_replace(query, '\\s+', ' ', 'g'), 140) AS query
FROM {schema}.pg_stat_statements WHERE query LIKE '%careerflow.%' ORDER BY total_exec_time DESC LIMIT 15"""


def mb(size: float) -> str:
    return f'{size / 1024 / 1024:,.1f} MB'


def main() -> None:
    with get_engine().connect() as conn:
        print('Database:', mb(conn.scalar(sa.text('SELECT pg_database_size(current_database())')) or 0))
        print('\nTables (rows, total, of it indexes, dead rows)')
        sizes = {row.name: row for row in conn.execute(sa.text(SIZES))}
        for row in sizes.values():
            print(f'  {row.name:28}{row.rows:>10,}{mb(row.bytes):>12}{mb(row.indexes):>12}{row.dead:>10,}')
        print('\nGrowth of the daily tables at the pace of the last two weeks')
        for table in DAILY:
            per_day = float(conn.scalar(sa.text(RECENT.format(table=table))) or 0)
            stored = sizes.get(table)
            year = per_day * 365 * stored.bytes / stored.rows if stored and stored.rows else 0
            print(f'  {table:28}{per_day:>10,.0f} rows a day, {mb(year)} a year')
        print('\nIndexes never used since the statistics were reset')
        for row in conn.execute(sa.text(UNUSED)):
            print(f'  {row.name:40}{mb(row.bytes):>12}')
        print('\nConnections')
        for row in conn.execute(sa.text(CONNECTIONS)):
            print(f'  {row.name:28}{row.state:24}{row.n:>4}')
        schema = conn.scalar(sa.text("SELECT n.nspname FROM pg_extension e JOIN pg_namespace n ON n.oid = e.extnamespace "
                                     "WHERE e.extname = 'pg_stat_statements'"))
        if not schema:
            print('\nNo pg_stat_statements: slow queries are not recorded.')
            return
        print('\nQueries that took the most time (calls, mean ms, max ms, total s)')
        for row in conn.execute(sa.text(SLOW.format(schema=schema))):
            print(f'  {row.calls:>8,}{row.mean:>9}{row.max:>9}{row.total:>9}  {row.query}')


if __name__ == '__main__':
    main()
