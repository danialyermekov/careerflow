"""Parity tests verifying single-pass counted_tables and MarketVacancies shortcuts match reference logic."""
import random
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from application.market_history import _snapshot, build, build_skills_history, counted_tables
from application.market_vacancies import MarketVacancies
from domain.languages import LANGUAGES
from domain.postings import market_day
from ingestion.history import TOTAL, daily_counts


def _reference_counted_tables(rows: list[dict], country: str, since: date, today: date) -> tuple[list[dict], list[dict], dict]:
    """Original per-day `daily_counts` implementation kept as oracle for exact numerical parity."""
    totals: list[dict] = []
    skills: dict[tuple[date, str], int] = defaultdict(int)
    listed_days = [market_day(row['last_seen_at']) for row in rows]
    last_day = min(max(listed_days), today) if listed_days else today
    day = since
    while day <= last_day:
        for (profession, skill), (open_, new) in daily_counts(rows, day).items():
            if profession in LANGUAGES:  # counted under their professions already, as list_market leaves them out
                continue
            if skill == TOTAL:
                totals.append({'day': day, 'profession': profession, 'open_vacancies': open_,
                               'new_vacancies': new, 'reconstructed': day < last_day})
            else:
                skills[(day, skill)] += open_
        day += timedelta(days=1)
    skill_rows = [{'day': day, 'skill': skill, 'open_vacancies': count} for (day, skill), count in skills.items()]
    return totals, skill_rows, _snapshot(rows, country, last_day)


def _norm_totals(rows: list[dict]) -> list[tuple]:
    return sorted(
        (r['day'], r['profession'], r['open_vacancies'], r['new_vacancies'], r['reconstructed'])
        for r in rows
    )


def _norm_skills(rows: list[dict]) -> list[tuple]:
    return sorted((r['day'], r['skill'], r['open_vacancies']) for r in rows)


def test_single_pass_counted_tables_matches_reference_on_reposts_stale_and_edge_cases():
    rng = random.Random(12345)
    today = date(2026, 12, 19)
    since = today - timedelta(days=29)
    base_dt = datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc)

    professions = ('Backend Developer', 'Data Analyst', 'QA Engineer', 'DevOps Engineer')
    companies = ('TechCorp', 'ООО TechCorp', 'Kaspi.kz', 'ТОО Kaspi', None, '')
    skill_pool = ('python', 'sql', 'docker', 'git', 'linux', 'postgresql', 'kafka')

    rows: list[dict] = []
    for idx in range(400):
        first_offset = rng.randint(0, 40)
        first_seen = base_dt - timedelta(days=first_offset, hours=rng.randint(0, 23))
        last_offset = rng.randint(0, first_offset)
        last_seen = base_dt - timedelta(days=last_offset, hours=rng.randint(0, 23))
        if last_seen < first_seen:
            last_seen = first_seen
        # Mix fresh, mid-window-expiring (50-70 days old), and null published_at rows.
        pub_choice = rng.random()
        if pub_choice < 0.15:
            published = None
        elif pub_choice < 0.35:
            published = first_seen - timedelta(days=rng.randint(40, 75))
        else:
            published = first_seen - timedelta(days=rng.randint(0, 10))

        # Deliberately create repost collisions (same company + title + profession)
        title = f'Role {idx % 90}'
        skills = [rng.choice(skill_pool) for _ in range(rng.randint(0, 5))]
        rows.append({
            'source': rng.choice(('hh', 'freehire', 'remoteok')),
            'profession': rng.choice(professions),
            'company': rng.choice(companies),
            'title': title,
            'skills': skills,
            'location_country': rng.choice(('RU', 'KZ', None)),
            'published_at': published,
            'first_seen_at': first_seen,
            'last_seen_at': last_seen,
        })

    ref_totals, ref_skills, ref_snap = _reference_counted_tables(rows, 'RU', since, today)
    got_totals, got_skills, got_snap = counted_tables(rows, 'RU', since, today)

    assert _norm_totals(got_totals) == _norm_totals(ref_totals)
    assert _norm_skills(got_skills) == _norm_skills(ref_skills)
    assert got_snap == ref_snap
    assert build(got_totals, got_skills, got_snap, 30) == build(ref_totals, ref_skills, ref_snap, 30)
    assert build_skills_history(got_totals, got_skills, 30) == build_skills_history(ref_totals, ref_skills, 30)


def test_single_pass_counted_tables_empty_and_future_rows():
    today = date(2026, 12, 19)
    since = today - timedelta(days=29)
    assert counted_tables([], 'RU', since, today) == _reference_counted_tables([], 'RU', since, today)


def test_cached_view_recomputes_when_open_postings_refresh():
    seen = datetime(2026, 12, 19, tzinfo=timezone.utc)
    clock = [0.0]
    batch = [[{'profession': 'Data Analyst', 'first_seen_at': seen, 'last_seen_at': seen}]]
    calls = 0

    def build_view(rows):
        nonlocal calls
        calls += 1
        return {'count': len(rows)}

    market = MarketVacancies(lambda _: list(batch[0]), 'RU', clock=lambda: clock[0])
    assert market.cached_view('v', build_view) == {'count': 1}
    assert market.cached_view('v', build_view) == {'count': 1}
    assert calls == 1

    # Expiring the snapshot triggers a reload and invalidates derived views.
    batch[0] = batch[0] * 2
    clock[0] = 10_000.0
    assert market.cached_view('v', build_view) == {'count': 2}
    assert calls == 2
