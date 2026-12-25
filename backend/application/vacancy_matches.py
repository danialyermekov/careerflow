"""Match a user's skills against recently collected vacancies of one profession.

The market profile is the share of vacancies that mention each skill; the user's coverage weights
each skill by that share, so missing SQL (asked in most jobs) costs more than missing Kafka.

A vacancy is `ready` when the user lacks at most one of its required skills and `almost` when two
or three are missing; nice-to-have skills never count as missing, and the market shares count
required skills only. Vacancies with fewer than two recognised skills are left out: they cannot support
either claim.

For each skill of the market profile the response also counts the vacancies that require it and, for skills
the user lacks, the vacancies where it is the only missing skill: learning it makes them `ready`. The
breakdown counts the vacancies by seniority, by place (in the country or remote) and by source.
"""
import re
from collections import Counter
from collections.abc import Iterable
from difflib import get_close_matches
from datetime import datetime

from domain.postings import effective_work_format, eligibility
from domain.skill_labels import SKILL_LABELS
from domain.skill_synonyms import FIELD_SYNONYMS, synonym_skills
from domain.skills_taxonomy import normalize_skill
from ingestion.classify import SKILL_PATTERNS, extract_skills

READY_MAX_MISSING = 1
ALMOST_MAX_MISSING = 3
MIN_JOB_SKILLS = 2
MARKET_MIN_SAMPLE = 30  # fewer vacancies than this give noisy shares, so the profile is marked unreliable
MARKET_MIN_SHARE = 0.10  # skills in fewer jobs than this are noise
MARKET_TOP = 12
# Entry and mid-level first: early-career and career-switch roles surface ahead of senior postings.
SENIORITY_ORDER = {'entry-level': 0, 'intern': 0, 'mid-level': 1, None: 2, 'senior': 3}
# Seniority labels from the sources, grouped into the levels the page shows; a missing label is 'unknown'.
SENIORITY_LEVEL = {'intern': 'junior', 'entry-level': 'junior', 'mid-level': 'middle', 'senior': 'senior',
                   'manager': 'lead', 'director': 'lead'}
PUBLIC_FIELDS = ('title', 'company', 'url', 'source', 'source_id', 'seniority', 'salary_min', 'salary_max',
                 'salary_currency', 'salary_period', 'worldwide', 'is_remote', 'location_country',
                 'location_city', 'work_format', 'published_at')


# "Без опыта в SQL", "хочу изучить Python": a wish or its absence is not a skill. Such an entry is named as not counted.
NOT_KNOWN = re.compile(r"\b(?:не\s+(?:знаю|умею|владею|работала?)|(?:без|нет)\s+опыта|(?:хочу|планирую|собираюсь|начинаю)\s+(?:из|вы|на)?уч\w+"
                       r"|(?:don'?t|do\s+not)\s+know|no\s+experience|(?:want|plan|going)\s+to\s+learn|білмеймін|тәжірибем\s+жоқ|үйренгім\s+келеді)", re.IGNORECASE)


def _any_case(raw: str) -> tuple[str, ...]:
    """In a vacancy's prose "Illustrator" is the program and "illustrator" a person; alone in the skill field both are the skill."""
    if len(raw.split()) > 2:
        return ()
    return extract_skills(raw.title()) or extract_skills(raw.upper())


def canonical_skills(user_skills: Iterable[str]) -> set[str]:
    """Map form skills ("Power BI", "React", "Go") to the canonical names used for vacancies."""
    canonical: set[str] = set()
    for raw in user_skills:
        if NOT_KNOWN.search(raw):  # "Python, хочу выучить Go" in one entry: only the wish goes
            raw = ', '.join(part for part in re.split(r'[,;\n]', raw) if not NOT_KNOWN.search(part))
        token = raw.strip().lower()
        for candidate in (token, normalize_skill(token)):
            if candidate in SKILL_PATTERNS:
                canonical.add(candidate)
                break
        else:
            canonical.update(extract_skills(raw) or synonym_skills(raw) or _any_case(raw))
    return canonical


# What a skill cannot be used without. Only for what a person knows: a vacancy asks for what it names.
IMPLIED: dict[str, tuple[str, ...]] = {
    **dict.fromkeys(('typescript', 'node.js', 'react native'), ('javascript',)),
    **dict.fromkeys(('next.js', 'redux'), ('react.js',)),
    'nestjs': ('node.js', 'typescript'),
    **dict.fromkeys(('react.js', 'vue.js', 'angular.js'), ('javascript', 'html', 'css')),
    **dict.fromkeys(('django', 'flask', 'fastapi', 'pandas', 'numpy', 'scikit-learn', 'pytorch', 'tensorflow', 'pytest'), ('python',)),
    **dict.fromkeys(('spring', 'hibernate'), ('java',)), 'entity framework': ('c#',), 'unity': ('c#',),
    **dict.fromkeys(('unreal engine', 'qt'), ('c++',)), 'flutter': ('dart',), 'ruby on rails': ('ruby',),
    **dict.fromkeys(('laravel', 'symfony', 'bitrix'), ('php',)),
    **dict.fromkeys(('mysql', 'postgresql', 'ms sql server', 'oracle', 'clickhouse', 'greenplum', 'bigquery', 'snowflake', 'dbt'), ('sql',)),
    **dict.fromkeys(('deep learning', 'gradient boosting'), ('machine learning',)),
    'helm': ('kubernetes',), 'kubernetes': ('docker',), 'jenkins': ('ci/cd',),
}


def known_skills(user_skills: Iterable[str]) -> set[str]:
    """The canonical skills of a person, with those they imply: React is not used without JavaScript, nor Spring without Java."""
    known = canonical_skills(user_skills)
    waiting = list(known)
    while waiting:
        for skill in IMPLIED.get(waiting.pop(), ()):
            if skill not in known:
                known.add(skill)
                waiting.append(skill)
    return known


def unrecognized_skills(user_skills: Iterable[str]) -> list[str]:
    """The skills of the list that CareerFlow does not know, as typed: nothing matches or counts them."""
    return [raw.strip() for raw in dict.fromkeys(user_skills) if raw.strip() and not canonical_skills([raw])]


def similar_skill(text: str) -> str | None:
    """The canonical skill a misspelled name is closest to ("raect", "pyhton"), or None. Only to ask, never to replace: the
    person decides whether it was meant."""
    typed = ' '.join(text.split()).lower()
    if not 4 <= len(typed) <= 30:
        return None
    names = {label.lower(): skill for skill, label in SKILL_LABELS.items()} | {skill: skill for skill in SKILL_PATTERNS}
    names |= {spelled: skill for spelled, skill in FIELD_SYNONYMS.items() if isinstance(skill, str)}
    close = get_close_matches(typed, names, n=1, cutoff=0.8)
    return names[close[0]] if close else None


def match_vacancies(rows: Iterable[dict], user_skills: Iterable[str], country: str = 'KZ') -> dict:
    known = known_skills(user_skills)
    ready, almost = [], []
    total = 0
    mentions: Counter[str] = Counter()
    unlocks: Counter[str] = Counter()
    seniority: Counter[str] = Counter()
    place: Counter[str] = Counter()
    sources: Counter[str] = Counter()
    for row in rows:
        total += 1
        seniority[SENIORITY_LEVEL.get((row.get('seniority') or '').lower(), 'unknown')] += 1
        place['country' if row.get('location_country') == country else 'remote'] += 1
        sources[row.get('source') or 'unknown'] += 1
        job_skills = list(dict.fromkeys(row.get('skills') or []))
        mentions.update(job_skills)
        if len(job_skills) < MIN_JOB_SKILLS:
            continue
        missing = [skill for skill in job_skills if skill not in known]
        if len(missing) == 1:
            unlocks[missing[0]] += 1
        if len(missing) > ALMOST_MAX_MISSING:
            continue
        item = {field: row.get(field) for field in PUBLIC_FIELDS}
        item |= {'eligibility': eligibility(row, country), 'work_format': effective_work_format(row), **other_cities(row)}
        item['matched_skills'] = [skill for skill in job_skills if skill in known]
        item['missing_skills'] = missing
        # Nice-to-have skills the user already has are no news to them.
        item['nice_skills'] = [skill for skill in dict.fromkeys(row.get('nice_skills') or [])
                               if skill not in job_skills and skill not in known]
        (ready if len(missing) <= READY_MAX_MISSING else almost).append(item)
    return {'total': total, 'ready': _best(ready), 'almost': _best(almost),
            'market': market_profile(mentions, total, known, unlocks),
            'breakdown': {'seniority': dict(seniority), 'place': dict(place), 'sources': dict(sources)}}


def market_profile(mentions: Counter[str], total: int, known: set[str], unlocks: Counter[str] | None = None) -> dict:
    """Skills asked in at least MARKET_MIN_SHARE of the vacancies and the user's weighted coverage of them.

    `vacancies` is how many vacancies require the skill; `unlocks`, for a missing skill, how many lack only it."""
    unlocks = unlocks or Counter()
    shares = {skill: count / total for skill, count in mentions.items()} if total else {}
    significant = sorted(((skill, share) for skill, share in shares.items() if share >= MARKET_MIN_SHARE),
                         key=lambda item: (-item[1], item[0]))
    weight = sum(share for _, share in significant)
    covered = sum(share for skill, share in significant if skill in known)
    return {
        'sample': total,
        'reliable': total >= MARKET_MIN_SAMPLE,
        'coverage': round(covered / weight, 3) if weight else None,
        'skills': [{'skill': skill, 'share': round(share, 3), 'known': skill in known, 'vacancies': mentions[skill],
                    'unlocks': 0 if skill in known else unlocks[skill]}
                   for skill, share in significant[:MARKET_TOP]],
    }


def other_cities(row: dict) -> dict:
    """`other_cities` of a job open in several, when the list is not of one city."""
    cities = [posting['location_city'] for posting in row.get('elsewhere') or ()]
    return {'other_cities': cities} if cities else {}


def _best(items: list[dict]) -> list[dict]:
    def key(item: dict):
        seniority = SENIORITY_ORDER.get((item.get('seniority') or '').lower() or None, 4)
        published = item.get('published_at')
        recency = -published.timestamp() if isinstance(published, datetime) else 0
        return (len(item['missing_skills']), seniority, -len(item['matched_skills']), recency)
    return sorted(items, key=key)
