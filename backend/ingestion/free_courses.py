"""Weekly refresh of free courses for the skills vacancies ask for.

    uv run python -m ingestion.free_courses            # rewrite careerflow.skill_courses
    uv run python -m ingestion.free_courses --dry-run  # print the chosen course per skill and language

Three sources, all free to learn from:
- a hand-picked list in data/free_courses.json, checked for dead links on every run;
- Stepik, through its public API: free, public, active courses with good reviews;
- Coursera's public catalog: university and DeepLearning.AI courses, free to audit.

One course is chosen per skill and language: the hand-picked course in that language first, then Stepik, then
Coursera, then the same order in another language. Skills with no free course keep the course from the
older catalog (data/all_courses.csv), marked with its price as before.
"""
import argparse
import json
import math
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CURATED_PATH = Path(__file__).resolve().parents[1] / 'data' / 'free_courses.json'
USER_AGENT = 'CareerFlow course refresh (+https://careerflow.live)'
LANGUAGES = ('en', 'ru', 'kk')

# Stepik searches by words, so a few canonical names need the words a course title would use.
STEPIK_QUERIES: dict[str, str] = {
    'c': 'язык C', 'r': 'язык R', 'go': 'Golang', 'powerbi': 'Power BI', 'react.js': 'React', 'vue.js': 'Vue',
    'angular.js': 'Angular', 'no-sql': 'NoSQL', 'a/b testing': 'A/B тест', '1c': '1С', 'ci/cd': 'CI/CD',
    'rest api': 'REST API', 'ms project': 'MS Project', 'iso 27001': 'ISO 27001',
}
ARCHIVED = re.compile(r'\[\s*(?:архив|archive)', re.I)  # authors mark retired courses in the title
STEPIK_LEVELS = {'easy': 'Beginner', 'normal': 'Intermediate', 'hard': 'Advanced'}
# A Stepik course is offered when learners rate it well enough or many people finish it.
STEPIK_MIN_RATING = 4.3
STEPIK_MIN_REVIEWS = 10
STEPIK_MIN_LEARNERS = 3000

# Coursera partners whose courses can be audited for free. Companies are left out: their certificate
# programmes often have no free audit. Short names as Coursera's partners.v1 API gives them.
COURSERA_PARTNERS = frozenset({
    'deeplearning-ai', 'stanford', 'umich', 'illinois', 'jhu', 'duke', 'penn', 'boulder', 'cusystem', 'ucdavis',
    'uci', 'ucsd', 'ucsc', 'rice', 'uva', 'vanderbilt', 'yale', 'london', 'imperial', 'epfl', 'gatech', 'utoronto',
    'uw', 'minnesota', 'umd', 'northwestern', 'edinburgh', 'hkust', 'kaist', 'michstate', 'emory', 'dartmouth',
    'asu', 'northeastern', 'princeton', 'columbia', 'caltech', 'hse', 'spbu', 'mipt',
})
# Guided projects and short labs are paid even when the partner offers free audit elsewhere.
COURSERA_PROJECT = re.compile(r'guided project|project-based course|self-paced lab|hands-on lab|in this \d+[- ]hour', re.I)


def fetch(url: str, attempts: int = 3, pause: float = 2.0) -> bytes:
    """GET `url` with a short backoff on network errors, 429 and 5xx."""
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'})
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if error.code != 429 and error.code < 500 or attempt == attempts - 1:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == attempts - 1:
                raise
        time.sleep(pause * (attempt + 1))
    raise RuntimeError('unreachable')


def fetch_json(url: str) -> Any:
    return json.loads(fetch(url))


def skill_matcher(skill: str) -> re.Pattern:
    from infrastructure.ml.course_finder import skill_pattern
    return re.compile(skill_pattern(skill))


def _course(title: str, platform: str, url: str, language: str, level: str, certificate: bool, description: str,
            checked: str, rating: float = 0.0, reviews: int = 0, access: str | None = None) -> dict:
    """A course in the shape the site already shows for catalog courses."""
    course = {'title': title, 'description': description, 'platform': platform, 'rating': round(rating, 2),
              'reviews': reviews, 'difficulty': level, 'level': level, 'certificate': certificate,
              'course_url': url, 'language': language, 'price_type': 'free', 'price': None, 'checked_at': checked}
    if access:
        course['access'] = access
    return course


# ── Hand-picked list ─────────────────────────────────────────────────────────


def load_curated(path: Path = CURATED_PATH) -> list[dict]:
    return json.loads(path.read_text(encoding='utf-8'))


def link_alive(url: str, opener: Callable[[str], int] | None = None) -> bool:
    """False only for links that are gone (404, 410, unknown host); a site refusing bots still counts as alive."""
    def status(target: str) -> int:
        request = urllib.request.Request(target, headers={'User-Agent': 'Mozilla/5.0 ' + USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status
        except urllib.error.HTTPError as error:
            return error.code
    check = opener or status
    for attempt in range(2):
        try:
            return check(url) not in (404, 410)
        except (urllib.error.URLError, TimeoutError, OSError):
            if attempt:
                return False
            time.sleep(3)
    return False


def curated_courses(items: list[dict], checked: str, alive: Callable[[str], bool] = link_alive) -> dict[str, list[dict]]:
    """Hand-picked courses by skill, in file order, without dead links."""
    by_skill: dict[str, list[dict]] = {}
    for item in items:
        if not alive(item['url']):
            print(f"dead link dropped: {item['url']}", file=sys.stderr)
            continue
        course = _course(item['title'], item['platform'], item['url'], item['language'], item['level'],
                         bool(item.get('certificate')), item['description'], checked)
        for skill in item['skills']:
            by_skill.setdefault(skill, []).append(course)
    return by_skill


# ── Stepik ───────────────────────────────────────────────────────────────────


class Stepik:
    API = 'https://stepik.org/api'

    def __init__(self, get_json: Callable[[str], Any] = fetch_json, pause: float = 0.25):
        self.get_json = get_json
        self.pause = pause
        self.details: dict[int, dict] = {}

    def _get(self, path: str, params: list[tuple[str, Any]]) -> Any:
        time.sleep(self.pause)
        return self.get_json(f'{self.API}/{path}?{urllib.parse.urlencode(params)}')

    def search(self, query: str, lang: str, pages: int = 2) -> list[tuple[int, str]]:
        """`(course id, title)` pairs from Stepik search; the search is loose, so callers filter by title."""
        ids: list[tuple[int, str]] = []
        for page in range(1, pages + 1):
            data = self._get('search-results', [('query', query), ('type', 'course'), ('is_paid', 'false'),
                                                ('language', lang), ('page', page)])
            ids += [(row['course'], row.get('course_title') or '') for row in data.get('search-results', []) if row.get('course')]
            if not data.get('meta', {}).get('has_next'):
                break
        return ids

    def load(self, ids: Iterable[int]) -> None:
        """Course records and their review summaries, cached across skills."""
        missing = [course_id for course_id in dict.fromkeys(ids) if course_id not in self.details]
        for start in range(0, len(missing), 20):
            chunk = missing[start:start + 20]
            courses = self._get('courses', [('ids[]', course_id) for course_id in chunk]).get('courses', [])
            summary_ids = [course['review_summary'] for course in courses if course.get('review_summary')]
            summaries = {}
            if summary_ids:
                rows = self._get('course-review-summaries', [('ids[]', summary) for summary in summary_ids])
                summaries = {row['course']: row for row in rows.get('course-review-summaries', [])}
            for course in courses:
                course['_reviews'] = summaries.get(course['id'], {})
                self.details[course['id']] = course

    @staticmethod
    def offered(course: dict) -> bool:
        if course.get('is_paid') or not course.get('is_public') or not course.get('is_active') or course.get('is_archived'):
            return False
        if (course.get('readiness') or 0) < 0.9:
            return False
        reviews = course['_reviews']
        rated = (reviews.get('average') or 0) >= STEPIK_MIN_RATING and (reviews.get('count') or 0) >= STEPIK_MIN_REVIEWS
        return rated or (course.get('learners_count') or 0) >= STEPIK_MIN_LEARNERS

    @staticmethod
    def score(course: dict) -> float:
        reviews = course['_reviews']
        return (reviews.get('average') or 0) * math.log1p(reviews.get('count') or 0) + math.log1p(course.get('learners_count') or 0) / 10

    def courses(self, skill: str, lang: str, checked: str, limit: int = 3) -> list[dict]:
        pattern = skill_matcher(skill)
        # Kazakh courses are few, one search page finds them all.
        hits = self.search(STEPIK_QUERIES.get(skill, skill), lang, pages=1 if lang == 'kk' else 2)
        # Details are fetched only for titles that name the skill: most search hits do not.
        ids = [course_id for course_id, title in hits if pattern.search(title.lower())]
        self.load(ids)
        found = [self.details[i] for i in dict.fromkeys(ids) if i in self.details]
        found = [course for course in found if course.get('language') == lang and self.offered(course)
                 and pattern.search((course.get('title') or '').lower()) and not ARCHIVED.search(course.get('title') or '')]
        found.sort(key=self.score, reverse=True)
        return [_course(course['title'].strip(), 'Stepik', course.get('canonical_url') or f"https://stepik.org/course/{course['id']}/",
                        lang, STEPIK_LEVELS.get(course.get('difficulty') or '', 'Mixed'), bool(course.get('with_certificate')),
                        (course.get('summary') or '').strip()[:300], checked,
                        rating=course['_reviews'].get('average') or 0.0, reviews=course['_reviews'].get('count') or 0)
                for course in found[:limit]]


# ── Coursera ─────────────────────────────────────────────────────────────────


def coursera_catalog(get_json: Callable[[str], Any] = fetch_json, pause: float = 0.1) -> list[dict]:
    """Every Coursera course from university partners that can be audited, as plain dicts."""
    api = 'https://api.coursera.org/api'
    rows: list[dict] = []
    start = 0
    while True:
        data = get_json(f'{api}/courses.v1?start={start}&limit=100'
                        '&fields=primaryLanguages,description,workload,partnerIds,courseType,slug')
        rows += data.get('elements', [])
        following = data.get('paging', {}).get('next')
        if not following:
            break
        start = int(following)
        time.sleep(pause)
    partner_ids = sorted({partner for row in rows for partner in row.get('partnerIds', [])})
    names: dict[str, str] = {}
    for index in range(0, len(partner_ids), 100):
        data = get_json(f"{api}/partners.v1?ids={','.join(partner_ids[index:index + 100])}&fields=shortName")
        names.update({row['id']: row.get('shortName') or '' for row in data.get('elements', [])})
    return [row for row in rows if row.get('courseType') == 'v2.ondemand'
            and any(names.get(partner) in COURSERA_PARTNERS for partner in row.get('partnerIds', []))
            and not COURSERA_PROJECT.search(row.get('description') or '')]


def coursera_courses(catalog: list[dict], skill: str, lang: str, checked: str, limit: int = 3) -> list[dict]:
    """Catalog courses in `lang` whose title starts or ends with the skill, those starting with it first.

    A skill in the middle of a title is usually a side topic ("Building Rust AWS Lambda Microservices with
    Cargo Lambda") or another meaning of the name ("Battery State-of-Charge (SOC) Estimation").
    """
    pattern = skill_matcher(skill)
    matches = []
    for row in catalog:
        title = (row.get('name') or '').strip()
        if lang not in row.get('primaryLanguages', []):
            continue
        lowered = title.lower()
        found = [match for match in pattern.finditer(lowered) if match.group()]
        starts = any(match.start() == 0 for match in found)
        ends = any(not lowered[match.end():].strip(' .)') for match in found)
        if starts or ends:
            matches.append((not starts, len(title), title, row))
    matches.sort(key=lambda item: item[:3])
    return [_course(title, 'Coursera', f"https://www.coursera.org/learn/{row['slug']}", lang, 'Mixed', False,
                    (row.get('description') or '').strip()[:300], checked, access='audit')
            for _, _, title, row in matches[:limit]]


# ── Choosing one course ──────────────────────────────────────────────────────


def language_order(lang: str) -> tuple[str, ...]:
    """Kazakh readers get Russian next, then English; Russian readers get English next; English stays English."""
    return {'kk': ('kk', 'ru', 'en'), 'ru': ('ru', 'en'), 'en': ('en',)}.get(lang, ('en',))


def choose(curated: list[dict], stepik: dict[str, list[dict]], coursera: dict[str, list[dict]], lang: str) -> dict | None:
    """The first free course in the reader's language order: hand-picked, then Stepik, then Coursera."""
    for language in language_order(lang):
        for pool in (
            [course for course in curated if course['language'] == language],
            stepik.get(language, []),
            coursera.get(language, []),
        ):
            if pool:
                return pool[0]
    return None


def collect(skills: Iterable[str], checked: str, *, curated: dict[str, list[dict]], stepik: Stepik | None,
            catalog: list[dict], fallback: Callable[[str, str], list] | None = None) -> list[tuple[str, str, list]]:
    """`(skill, lang, courses)` rows for every skill in all site languages."""
    entries = []
    for index, skill in enumerate(sorted(set(skills)), 1):
        if index % 20 == 0:
            print(f'free courses: {index} skills done', file=sys.stderr, flush=True)
        stepik_found: dict[str, list[dict]] = {}
        if stepik is not None:
            for language in ('ru', 'en', 'kk'):
                try:
                    stepik_found[language] = stepik.courses(skill, language, checked)
                except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as error:
                    print(f'stepik {skill}/{language} skipped ({type(error).__name__})', file=sys.stderr)
        coursera_found = {'en': coursera_courses(catalog, skill, 'en', checked)} if catalog else {}
        for lang in LANGUAGES:
            course = choose(curated.get(skill, []), stepik_found, coursera_found, lang)
            if course is not None:
                entries.append((skill, lang, [course]))
            elif fallback is not None:
                entries.append((skill, lang, fallback(skill, lang)))
    return entries


def refresh(connection: Any, countries: Iterable[str], now: datetime, *, dry_run: bool = False) -> int:
    from infrastructure.database import upsert_skill_courses
    from ingestion.courses import market_skills

    skills = market_skills(connection, countries, now)
    if not skills:
        return 0
    checked = now.date().isoformat()
    curated = curated_courses(load_curated(), checked)
    try:
        catalog = coursera_catalog()
    except (urllib.error.URLError, TimeoutError, ValueError) as error:
        print(f'coursera skipped ({type(error).__name__})', file=sys.stderr)
        catalog = []
    from infrastructure.ml.course_finder import CourseFinderService
    finder = CourseFinderService()
    entries = collect(skills, checked, curated=curated, stepik=Stepik(), catalog=catalog, fallback=finder.find_courses)
    if dry_run:
        for skill, lang, courses in entries:
            first = courses[0] if courses else {}
            print(f"{skill:24} {lang}  {first.get('platform', '—'):22} {first.get('price_type', ''):5} {first.get('title', '')[:70]}")
        return len(entries)
    return upsert_skill_courses(entries, connection=connection, updated_at=now)


def main(argv: list[str] | None = None) -> int:
    from infrastructure.database import get_connection
    from ingestion.run import COUNTRIES

    parser = argparse.ArgumentParser(description='Refresh free courses for the skills vacancies ask for.')
    parser.add_argument('--dry-run', action='store_true', help='print the choice without writing to the database')
    args = parser.parse_args(argv)
    stamp = datetime.now(timezone.utc)
    with get_connection() as connection:
        written = refresh(connection, COUNTRIES, stamp, dry_run=args.dry_run)
    print(f"free courses: {written} rows {'chosen' if args.dry_run else 'written'}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
