"""Professions and their skill profiles, built from the vacancies open now (database._open_now).

A profession is offered when at least MIN_JOBS current vacancies carry it. Its profile is the share of
those vacancies that require each skill. A user's fit with a profession combines two questions: how much
of the profile they cover (share-weighted, its less usual skills too) and how many of their skills the
profession uses at all, so a few generic skills (Agile, Jira) cannot make a thin profile win. The roadmap
lists the profile's skills they still miss. Profiles are cached in the process: the collector runs once a day.
"""
import logging
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from threading import Lock, Thread

from application.data_version import STALE_SECONDS
from application.vacancy_matches import MARKET_MIN_SHARE

log = logging.getLogger(__name__)

COUNTRY = 'KZ'
WINDOW_DAYS = 30
MIN_JOBS = 25  # fewer vacancies than this give noisy shares, so the profession is not offered
PROFILE_TOP = 12  # skills kept per profession, by share
RELATED_MIN_SHARE = 0.05  # a user's skill counts as used by a profession from this share of its vacancies
MIN_PROFILE_WEIGHT = 1.5  # coverage divides by at least this many skills per vacancy: thin profiles are uncertain
# Above this only the root of the excess counts: a profession that names many skills in a posting (Backend) otherwise lost
# "Java" to QA, where fewer postings ask for it (scripts/evaluate_ranking.py: top-1 0.399 -> 0.407 in Russia at 30%).
USUAL_PROFILE_WEIGHT = 2.5
ROADMAP_TOP = 8  # profile skills a roadmap shows
CACHE_SECONDS = 3600
RETRY_SECONDS = 300  # after a failed load, before trying the database again

# Roadmap groups for the skill names the vacancy collector recognises (ingestion/classify.py).
SKILL_CATEGORIES: dict[str, tuple[str, ...]] = {
    'programming': ('python', 'sql', 'r', 'java', 'scala', 'go', 'c', 'javascript', 'typescript', 'c++', 'c#', 'php',
                    'ruby', 'rust', 'dart', 'bash', 'kotlin', 'swift', 'vba', '1c'),
    'webframeworks': ('react.js', 'react native', 'flutter', 'android', 'ios', 'html', 'css', 'angular.js', 'vue.js',
                      'next.js', 'node.js', 'django', 'ruby on rails', 'laravel', 'flask', 'fastapi', 'spring', 'symfony', 'nestjs',
                      'hibernate', 'entity framework', 'redux', 'webpack', 'bitrix', 'qt', 'unity', 'unreal engine'),
    'libraries': ('pandas', 'numpy', 'scikit-learn', 'tensorflow', 'pytorch', 'machine learning', 'deep learning', 'llm',
                  'nlp', 'computer vision', 'rag', 'mlops', 'statistics', 'spark', 'airflow', 'kafka', 'dbt', 'hadoop',
                  'databricks', 'etl', 'data modeling', 'dwh', 'gradient boosting'),
    'databases': ('postgresql', 'mongodb', 'redis', 'elasticsearch', 'cassandra', 'no-sql', 'clickhouse', 'bigquery',
                  'snowflake', 'mysql', 'ms sql server', 'greenplum'),
    'analyst_tools': ('excel', 'tableau', 'powerbi', 'looker', 'sas', 'a/b testing', 'salesforce', 'sap', 'product analytics',
                      'superset', 'datalens', 'qlik'),
    'management': ('agile', 'jira', 'confluence', 'bpmn', 'uml', 'requirements', 'stakeholder management', 'product management',
                   'risk management', 'pmp', 'ms project'),
    'cloud': ('aws', 'azure', 'gcp', 'yandex cloud'),
    'devops': ('docker', 'kubernetes', 'terraform', 'ansible', 'jenkins', 'ci/cd', 'helm', 'monitoring', 'nginx'),
    'infrastructure': ('linux', 'networking', 'windows server', 'active directory', 'vmware', 'cisco', 'vpn', 'zabbix',
                       'microsoft 365', 'itil', 'backup', 'voip', 'pc hardware'),
    'design': ('figma', 'adobe photoshop', 'adobe illustrator', 'adobe after effects', 'adobe indesign', 'ux research',
               'prototyping', 'design systems'),
    'testing': ('test automation', 'manual testing', 'selenium', 'playwright', 'cypress', 'postman', 'jmeter', 'test design', 'pytest'),
    'security': ('siem', 'soc', 'iam', 'owasp', 'iso 27001', 'penetration testing', 'vulnerability management',
                 'firewalls', 'antivirus', 'dlp', 'cryptography', 'fstec'),
}
CATEGORY_OF = {skill: category for category, skills in SKILL_CATEGORIES.items() for skill in skills}


@dataclass(frozen=True)
class ProfessionProfile:
    name: str
    jobs: int
    shares: dict[str, float]  # skills required by at least MARKET_MIN_SHARE of the jobs, largest first
    related: dict[str, float] = field(default_factory=dict)  # the other skills required by at least RELATED_MIN_SHARE of the jobs


def build_profiles(rows: Iterable[dict], min_jobs: int = MIN_JOBS) -> dict[str, ProfessionProfile]:
    """Group vacancy rows (profession, skills) into the professions with at least `min_jobs` vacancies."""
    jobs: Counter[str] = Counter()
    mentions: dict[str, Counter[str]] = defaultdict(Counter)
    for row in rows:
        jobs[row['profession']] += 1
        mentions[row['profession']].update(set(row.get('skills') or []))
    profiles = {}
    for name, count in jobs.most_common():
        if count < min_jobs:
            continue
        shares = sorted(((skill, seen / count) for skill, seen in mentions[name].items() if seen / count >= MARKET_MIN_SHARE),
                        key=lambda item: (-item[1], item[0]))[:PROFILE_TOP]
        if shares:
            top = {skill: round(share, 3) for skill, share in shares}
            related = {skill: round(seen / count, 3) for skill, seen in mentions[name].items()
                       if skill not in top and seen / count >= RELATED_MIN_SHARE}
            profiles[name] = ProfessionProfile(name, count, top, related)
    return profiles


def fit(profile: ProfessionProfile, known: set[str]) -> float:
    """From 0 to 1: the geometric mean of profile coverage and the part of the user's skills the profession uses.
    A less usual skill of the profession (PHP for a Backend Developer) covers its own share too: counted as nothing, it
    left people whose skills are all of that kind with no fit anywhere, and the largest profession came first."""
    if not known:
        return 0.0
    asked = profile.related | profile.shares
    weight = max(sum(profile.shares.values()), MIN_PROFILE_WEIGHT)
    if weight > USUAL_PROFILE_WEIGHT:
        weight = (USUAL_PROFILE_WEIGHT * weight) ** 0.5
    coverage = min(1.0, sum(asked[skill] for skill in known & asked.keys()) / weight)
    used = len(known & asked.keys()) / len(known)
    return round((coverage * used) ** 0.5, 4)


def demand(profiles: dict[str, ProfessionProfile]) -> dict[str, dict]:
    """Each profession's share of the offered vacancies. `market_signal` is its square root, which ranking uses
    so that one broad profession (Software Engineer) cannot outweigh skill fit for everyone."""
    total = sum(profile.jobs for profile in profiles.values()) or 1
    return {name: {'market_share': round(profile.jobs / total, 4), 'market_signal': round((profile.jobs / total) ** 0.5, 4),
                   'vacancies': profile.jobs}
            for name, profile in profiles.items()}


# Technologies that do the same job: vacancies ask for one or another, nobody needs them all. Each way is a set of skills.
ALTERNATIVES: tuple[tuple[tuple[str, ...], ...], ...] = (
    (('react.js',), ('vue.js',), ('angular.js',)),
    (('android', 'kotlin'), ('ios', 'swift'), ('flutter', 'dart'), ('react native',)),
    (('powerbi',), ('tableau',), ('datalens',), ('qlik',), ('superset',), ('looker',)),
    (('aws',), ('azure',), ('gcp',), ('yandex cloud',)),
)
# In these professions the language is one of several; in others (a Data Engineer's Python and Java) each has its own use.
ONE_LANGUAGE = frozenset({'Backend Developer', 'Full-stack Developer', 'Software Engineer', 'QA Engineer'})
LANGUAGES = (('python',), ('java',), ('go',), ('c#',), ('php',), ('c++',), ('c',), ('ruby',), ('kotlin',), ('swift',), ('dart',), ('scala',),
             ('rust',), ('node.js',))


def _one_of_each(profile: ProfessionProfile, known: set[str]) -> tuple[list[str], dict[str, str]]:
    """The profile's skills, the most asked first, with one way of each ALTERNATIVES: the person's own when the profession
    uses it, else the most asked. A React developer is not told to learn Vue and Angular.
    And the skills left out because the person knows one that does their job, each with it: "instead" of a skill
    they do not have would promise what is not there."""
    groups = [*ALTERNATIVES, *([LANGUAGES] if profile.name in ONE_LANGUAGE else [])]
    mine = known & (profile.shares.keys() | profile.related.keys())
    kept = [{way for way in group if mine & set(way)} for group in groups]
    # The person's own way when the profile's top has only the others: PHP is a Backend Developer's language, and it counts.
    chosen = [skill for group in groups for way in group for skill in way if skill in mine and skill not in profile.shares]
    instead: dict[str, str] = {}
    for skill in profile.shares:
        ways = [(taken, next(way for way in group if skill in way)) for group, taken in zip(groups, kept, strict=True)
                if any(skill in way for way in group)]
        others = next((taken for taken, way in ways if taken and way not in taken), None)
        if skill not in known and others:
            own = [name for way in others for name in way if name in known]
            if own:
                instead[skill] = max(own, key=lambda name: ((profile.shares | profile.related).get(name, 0), name))
            continue
        for taken, way in ways:
            taken.add(way)
        chosen.append(skill)
    return chosen, instead


def roadmap(profile: ProfessionProfile, known: set[str]) -> dict[str, dict]:
    """The profile's top skills grouped for the roadmap, the ones the user still lacks, and those another skill makes needless."""
    full: dict[str, list[str]] = {}
    gap: dict[str, list[str]] = {}
    chosen, instead = _one_of_each(profile, known)
    for skill in chosen[:ROADMAP_TOP]:
        category = CATEGORY_OF.get(skill, 'other')
        full.setdefault(category, []).append(skill)
        if skill not in known:
            gap.setdefault(category, []).append(skill)
    return {'full': full, 'gap': gap, 'instead': instead}


class MarketProfiles:
    """Profiles from the database, refreshed in the background after CACHE_SECONDS. None when unavailable.
    Expired ones are served for at most STALE_SECONDS more: nobody may have asked for days, and the plan counted from the
    old ones contradicts the market figures beside it. Older ones are read again first, and stay if that fails."""

    def __init__(self, load: Callable[[], Iterable[dict]] | None = None, clock: Callable[[], float] = time.monotonic) -> None:
        self._load = load or _load_recent
        self._clock = clock
        self._lock = Lock()
        self._init_lock = Lock()
        self._profiles: dict[str, ProfessionProfile] | None = None
        self._expires = 0.0
        self._loaded = 0.0
        self._initialized = False
        self._refreshing = False
        self._refresh_thread: Thread | None = None

    def _reload_once(self) -> None:
        try:
            loaded = build_profiles(self._load()) or None
            with self._lock:
                self._profiles = loaded
                self._loaded = self._clock()
                self._expires = self._loaded + CACHE_SECONDS
                self._initialized = True
        except Exception:
            log.exception('Could not load vacancy profiles; using the built-in profession profiles')
            with self._lock:
                self._expires = self._clock() + RETRY_SECONDS
                self._initialized = True
        finally:
            with self._lock:
                self._refreshing = False

    def _must_wait(self) -> bool:
        """Nothing was loaded yet, or it is too old to show. After a failed load, not before RETRY_SECONDS."""
        with self._lock:
            now = self._clock()
            return not self._initialized or (now >= self._expires and now - self._loaded > CACHE_SECONDS + STALE_SECONDS)

    def get(self) -> dict[str, ProfessionProfile] | None:
        if self._must_wait():
            with self._init_lock:
                if self._must_wait():
                    self._reload_once()
            with self._lock:
                return self._profiles
        with self._lock:
            if self._clock() >= self._expires and not self._refreshing:
                self._refreshing = True
                thread = Thread(target=self._reload_once, name='market-profiles-refresh', daemon=True)
                self._refresh_thread = thread
                thread.start()
            return self._profiles


def _load_recent(country: str = COUNTRY) -> list[dict]:
    from infrastructure.market_store import list_vacancy_skills
    return list_vacancy_skills(country, datetime.now(timezone.utc) - timedelta(days=WINDOW_DAYS))
