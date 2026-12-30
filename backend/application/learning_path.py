"""A learning plan as one path: the missing skills in the order that opens vacancies fastest per hour of study.

Each step adds one skill. Its gain is how many more open vacancies the learner could apply to (missing at most
one of their skills, as the vacancy matches count it); among steps that open none yet, the more vacancies ask
for a skill, the sooner it comes. Both are divided by the step's hours, so a short skill that opens as much as
a long one goes first. A skill waits for its prerequisites (PREREQUISITES) when they are steps of the same path.
Somebody with none of the profession's skills starts with the one asked for most: a short course that opens one
vacancy is no beginning.
"""
from collections import Counter
from collections.abc import Callable, Iterable

from application.vacancy_matches import MIN_JOB_SKILLS, READY_MAX_MISSING, known_skills
from application.skill_hours import step_hours


PREREQUISITES: dict[str, tuple[str, ...]] = {
    'css': ('html',), 'javascript': ('html',), 'pandas': ('python',), 'numpy': ('python',), 'scikit-learn': ('python',), 'pytorch': ('python', 'machine learning'),
    'tensorflow': ('python', 'machine learning'), 'fastapi': ('python',), 'django': ('python',), 'flask': ('python',),
    'airflow': ('python',), 'spark': ('python', 'sql'), 'dbt': ('sql',), 'tableau': ('sql',), 'powerbi': ('sql',),
    'machine learning': ('python', 'statistics'), 'deep learning': ('machine learning',), 'llm': ('python',), 'rag': ('llm',),
    'nlp': ('machine learning',), 'computer vision': ('machine learning',), 'gradient boosting': ('machine learning',), 'mlops': ('docker',),
    'typescript': ('javascript',), 'react.js': ('javascript', 'html', 'css'), 'vue.js': ('javascript', 'html', 'css'),
    'angular.js': ('javascript', 'html', 'css'),
    'node.js': ('javascript',), 'next.js': ('react.js',), 'kubernetes': ('docker',), 'helm': ('kubernetes',),
    'android': ('kotlin',), 'ios': ('swift',), 'flutter': ('dart',), 'react native': ('react.js',), 'spring': ('java',), 'laravel': ('php',),
    'hibernate': ('java',), 'entity framework': ('c#',), 'postgresql': ('sql',), 'clickhouse': ('sql',), 'etl': ('sql',), 'dwh': ('sql',),
    'ci/cd': ('git',), 'docker': ('linux',), 'terraform': ('linux',), 'ansible': ('linux',), 'monitoring': ('linux',), 'zabbix': ('linux',),
    'vpn': ('networking',), 'cisco': ('networking',), 'firewalls': ('networking',), 'siem': ('linux', 'networking'),
    'soc': ('linux', 'networking'), 'vulnerability management': ('linux', 'networking'), 'penetration testing': ('linux', 'networking'),
    'test automation': ('manual testing',), 'selenium': ('manual testing',), 'playwright': ('manual testing',),
}


def _jobs(rows: Iterable[dict]) -> list[frozenset[str]]:
    jobs = []
    for row in rows:
        skills = frozenset(dict.fromkeys(row.get('skills') or []))
        if len(skills) >= MIN_JOB_SKILLS:
            jobs.append(skills)
    return jobs


def learning_path(rows: Iterable[dict], user_skills: Iterable[str], steps: Iterable[tuple[str, str]],
                  main_course: Callable[[str], dict | None] = lambda skill: None) -> dict:
    """`steps` are `(category, skill)` pairs of the plan's missing skills; returns them ordered, with the
    vacancies open to the learner before the first step and after each one."""
    jobs = _jobs(rows)
    total = len(jobs)
    known = set(known_skills(user_skills))
    remaining = list(dict.fromkeys(steps))
    hours = {skill: step_hours(skill, main_course(skill)) for _, skill in remaining}
    asked = Counter(skill for job in jobs for skill in job)
    share = {skill: (asked[skill] / total if total else 0.0) for _, skill in remaining}
    missing = [job - known for job in jobs]
    ready = ready_before = sum(1 for gap in missing if len(gap) <= READY_MAX_MISSING)
    ordered = []
    while remaining:
        # A skill opens the vacancies that lack it and are one skill short of ready.
        opens = Counter(skill for gap in missing if len(gap) == READY_MAX_MISSING + 1 for skill in gap)
        def value(step: tuple[str, str]) -> tuple:
            skill = step[1]
            spent = hours[skill][0]
            return (opens[skill] / spent, share[skill] / spent, share[skill])
        waiting = {skill for _, skill in remaining}
        open_steps = [step for step in remaining if not waiting & set(PREREQUISITES.get(step[1], ()))]
        from_zero = not ordered and known.isdisjoint(asked)
        best = max(open_steps or remaining, key=(lambda step: share[step[1]]) if from_zero else value)
        remaining.remove(best)
        category, skill = best
        learned = {skill}
        only_gap = sum(1 for gap in missing if gap == learned)
        missing = [gap - learned if skill in gap else gap for gap in missing]
        after = ready + opens[skill]
        spent, estimated = hours[skill]
        ordered.append({'category': category, 'skill': skill, 'hours': spent, 'hours_estimated': estimated,
                        'share': round(share[skill], 3), 'unlocks': only_gap, 'gain': after - ready,
                        'ready_after': after})
        ready = after
    return {'total': total, 'ready_before': ready_before, 'steps': ordered}
