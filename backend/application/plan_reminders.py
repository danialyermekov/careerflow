"""Which learning plans to remind about in Telegram, and their next step.

A plan is reminded about on Mondays (Almaty time), at most once in six days, when the learner turned the weekly
reminder on and a step is still open. The next step is the one the plan shows first: a skill asked to come
first (priority), else the first step of the learning path (application.learning_path).
"""
from datetime import datetime, timedelta, timezone

from application.learning_path import learning_path
from application.vacancy_matches import canonical_skills

ALMATY = timezone(timedelta(hours=5))
WEEKDAY = 0  # Monday
QUIET = timedelta(days=6)


def due(plan: dict, now: datetime) -> bool:
    if now.astimezone(ALMATY).weekday() != WEEKDAY:
        return False
    if all(step['is_done'] for step in plan['steps']):
        return False
    reminded = plan.get('reminded_at')
    if not reminded:
        return True
    reminded = datetime.fromisoformat(reminded) if isinstance(reminded, str) else reminded
    reminded = reminded if reminded.tzinfo else reminded.replace(tzinfo=timezone.utc)
    return reminded <= now - QUIET


def next_step(plan: dict, rows: list[dict]) -> dict:
    """The plan's next step with its hours and gain, and how many steps are done of all."""
    open_steps = [(step['category'], step['skill']) for step in plan['steps'] if not step['is_done']]
    done = [step['skill'] for step in plan['steps'] if step['is_done']]
    path = learning_path(rows, [*plan['skills'], *done], open_steps)
    ordered = path['steps']
    wanted = canonical_skills(plan.get('priority') or [])
    first = next((step for step in ordered if canonical_skills([step['skill']]) & wanted), None)
    step = first or (ordered[0] if ordered else None)
    return {'step': step, 'done': len(done), 'total': len(plan['steps']), 'weekly_hours': plan.get('weekly_hours'),
            'hours_left': sum(item['hours'] for item in ordered)}
