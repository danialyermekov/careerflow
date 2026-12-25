"""Courses found for a skill and preview pictures: written by the jobs, read by the site."""
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from infrastructure import database
from infrastructure.tables import og_images, skill_courses


def get_skill_courses(skills: list[str] | set[str] | tuple[str, ...], lang: str) -> dict[str, list] | None:
    """Courses stored for `skills` in `lang`, or None when the table is not migrated or unreachable."""
    unique = list(dict.fromkeys(skills))
    if not unique:
        return {}
    query = sa.select(skill_courses.c.skill, skill_courses.c.courses_json).where(
        skill_courses.c.lang == lang, skill_courses.c.skill.in_(unique))
    try:
        with database.get_engine().connect() as conn:
            return {row.skill: row.courses_json for row in conn.execute(query)}
    except (SQLAlchemyError, RuntimeError):
        return None


def upsert_skill_courses(entries: list[tuple[str, str, list]], connection: sa.Connection | None = None,
                         updated_at: datetime | None = None, keep_existing: bool = False) -> int:
    """Store `(skill, lang, courses)` rows, updating existing ones. Returns rows written.

    With `keep_existing`, a row already stored is left as it is: fills of missing skills (at request time from
    the older catalog, or the daily backfill) must never replace the weekly free-course choice, as they did on
    17 December 2026 when nine English rows (Power BI, Tableau, Excel...) were overwritten with empty lists."""
    if not entries:
        return 0
    stamp = updated_at or database.now()
    rows = [{'skill': skill, 'lang': lang, 'courses_json': courses, 'updated_at': stamp}
            for skill, lang, courses in entries]
    stmt = insert(skill_courses)
    upsert_stmt = stmt.on_conflict_do_nothing(
        index_elements=[skill_courses.c.skill, skill_courses.c.lang],
    ) if keep_existing else stmt.on_conflict_do_update(
        index_elements=[skill_courses.c.skill, skill_courses.c.lang],
        set_={'courses_json': stmt.excluded.courses_json, 'updated_at': stmt.excluded.updated_at},
    )
    if connection is not None:
        connection.execute(upsert_stmt, rows)
        return len(rows)
    try:
        with database.get_connection() as conn:
            conn.execute(upsert_stmt, rows)
        return len(rows)
    except (SQLAlchemyError, RuntimeError):
        return 0


def get_og_image(slug: str) -> bytes | None:
    """Stored 1200x630 OG PNG for `slug`, or None when missing or the table is not migrated."""
    query = sa.select(og_images.c.png).where(og_images.c.slug == slug)
    try:
        with database.get_engine().connect() as conn:
            data = conn.scalar(query)
        return bytes(data) if data is not None else None
    except (SQLAlchemyError, RuntimeError):
        return None


def upsert_og_images(entries: list[tuple[str, bytes]], updated_at: datetime | None = None) -> int:
    """Store `(slug, png)` preview images, updating existing rows. Returns rows written."""
    if not entries:
        return 0
    stamp = updated_at or database.now()
    rows = [{'slug': slug, 'png': png, 'updated_at': stamp} for slug, png in entries]
    stmt = insert(og_images)
    upsert_stmt = stmt.on_conflict_do_update(
        index_elements=[og_images.c.slug],
        set_={'png': stmt.excluded.png, 'updated_at': stmt.excluded.updated_at},
    )
    with database.get_connection() as conn:
        conn.execute(upsert_stmt, rows)
    return len(rows)
