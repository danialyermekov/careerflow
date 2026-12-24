"""Weekly refresh of free courses for the skills vacancies ask for.

    uv run python -m ingestion.free_courses            # rewrite careerflow.skill_courses
    uv run python -m ingestion.free_courses --dry-run  # print the chosen course per skill and language

Four sources, all free to learn from:
- a hand-picked list in data/free_courses.json, checked for dead links on every run;
- Stepik, through its public API: free, public, active courses with good reviews;
- Microsoft Learn's public catalog (English and Russian), titles about the skill rather than a Microsoft product;
- Coursera's public catalog: university and DeepLearning.AI courses, free to audit.

Up to three courses are chosen per skill and language. The first is the main course a learning plan shows:
in the reader's language, free, for beginners and at most MAIN_MAX_HOURS long, the hand-picked list first and
then the best rated. The others follow as before: the reader's language first, and within it one course from
each source (hand-picked, Stepik, Microsoft Learn, Coursera) before a second from any.

Each course carries `hours` when its source states a length: Stepik's time to complete, Microsoft Learn's
duration, Coursera's workload, or `hours` in the hand-picked list. Skills with no free course take only free
courses from the older catalog (data/all_courses.csv); with none there either they are stored with no course,
and the plan says so instead of offering a paid one.
"""
import argparse
import json
import math
import re
import ssl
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
# Russian courses name these skills in Russian, so Russian and Kazakh searches also look for the Russian
# name, and a title counts as about the skill when it contains one of the stems.
RU_TERMS: dict[str, tuple[str, tuple[str, ...]]] = {
    'a/b testing': ('A/B тестирование', ('a/b', 'а/б', 'ab-тест', 'аб-тест')),
    'agile': ('Agile Scrum', ('agile', 'scrum', 'скрам', 'гибкие методолог')),
    'product analytics': ('продуктовая аналитика', ('продуктовая аналитик', 'продуктовой аналитик', 'продуктовую аналитик')),
    'product management': ('продуктовый менеджмент', ('продуктовый менеджмент', 'управление продуктом', 'продакт-менеджмент',
                                                      'product management')),
    'requirements': ('управление требованиями', ('требовани',)),
    'risk management': ('управление рисками', ('управление риск', 'управления риск', 'риск-менеджмент')),
    'stakeholder management': ('стейкхолдеры', ('стейкхолдер', 'заинтересованных сторон')),
    'ux research': ('UX-исследования', ('ux-исследован', 'ux исследован', 'исследования пользовател', 'юзабилити')),
    'prototyping': ('прототипирование', ('прототипирован',)),
    'design systems': ('дизайн-система', ('дизайн-систем', 'дизайн систем')),
    'vulnerability management': ('управление уязвимостями', ('уязвимост',)),
    'firewalls': ('межсетевой экран', ('межсетев', 'брандмауэр', 'firewall')),
    'iam': ('управление доступом', ('управление доступом', 'управления доступом', 'управление учетными')),
    'pmp': ('управление проектами', ('управление проект', 'управления проект', 'pmbok')),
    'etl': ('ETL процессы', ('etl',)),
    'ci/cd': ('CI/CD', ('ci/cd', 'непрерывн интеграц', 'непрерывной интеграц')),
    'owasp': ('безопасность веб-приложений', ('owasp', 'безопасность веб', 'уязвимости веб')),
}
# Words that open a course title before the skill: "Introduction to Docker" is about Docker.
TITLE_LEADS = re.compile(r'^(?:an? )?(?:introduction to|intro to|get started with|getting started with|fundamentals of|'
                         r'learn|основы|введение в|начало работы с|знакомство с|начните работу с)\s+', re.I)
ARCHIVED = re.compile(r'\[\s*(?:архив|archive)', re.I)  # authors mark retired courses in the title
# A word mixing Latin and Cyrillic letters ("аnd" with a Cyrillic "а") marks a careless or copied title.
MIXED_SCRIPT = re.compile(r'\b(?=\w*[a-z])(?=\w*[а-яё])\w+\b', re.I)
STEPIK_LEVELS = {'easy': 'Beginner', 'normal': 'Intermediate', 'hard': 'Advanced'}
# A Stepik course is offered when learners rate it well enough or many people finish it.
STEPIK_MIN_RATING = 4.3
STEPIK_MIN_REVIEWS = 10
STEPIK_MIN_LEARNERS = 3000
# A rating a little lower is fine for a course many people take.
STEPIK_POPULAR_RATING = 4.0
STEPIK_POPULAR_LEARNERS = 1000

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
            checked: str, rating: float = 0.0, reviews: int = 0, access: str | None = None,
            hours: int | None = None) -> dict:
    """A course in the shape the site already shows for catalog courses, plus its length when known."""
    course = {'title': title, 'description': description, 'platform': platform, 'rating': round(rating, 2),
              'reviews': reviews, 'difficulty': level, 'level': level, 'certificate': certificate,
              'course_url': url, 'language': language, 'price_type': 'free', 'price': None, 'checked_at': checked,
              'hours': hours}
    if access:
        course['access'] = access
    return course


# ── Hand-picked list ─────────────────────────────────────────────────────────


def load_curated(path: Path = CURATED_PATH) -> list[dict]:
    return json.loads(path.read_text(encoding='utf-8'))


def browser_tls() -> ssl.SSLContext:
    """Certificates verified as a browser does. Python 3.13 also turns on VERIFY_X509_STRICT, which rejects chains
    browsers accept (Alison's CA lacks a critical Basic Constraints flag), so live courses looked dead."""
    context = ssl.create_default_context()
    context.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return context


BROWSER_TLS = browser_tls()


def link_alive(url: str, opener: Callable[[str], tuple[int, str]] | None = None) -> bool:
    """False for links that are gone: 404, 410, an unknown host, or a redirect up to a catalog or home page
    (Hexlet and Yandex send removed courses to their catalog). A site refusing bots still counts as alive."""
    def status(target: str) -> tuple[int, str]:
        request = urllib.request.Request(target, headers={'User-Agent': 'Mozilla/5.0 ' + USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=30, context=BROWSER_TLS) as response:
                return response.status, response.geturl()
        except urllib.error.HTTPError as error:
            return error.code, target
    check = opener or status
    for attempt in range(2):
        try:
            code, final = check(url)
        except (urllib.error.URLError, TimeoutError, OSError):
            if attempt:
                return False
            time.sleep(3)
            continue
        if code in (404, 410):
            return False
        return not redirected_up(url, final)
    return False


def redirected_up(original: str, final: str) -> bool:
    """Whether `final` is a shallower page than `original`, such as a catalog the course was removed from."""
    def depth(address: str) -> int:
        return len([part for part in urllib.parse.urlsplit(address).path.split('/') if part])
    return depth(final) < depth(original)


def curated_courses(items: list[dict], checked: str, alive: Callable[[str], bool] = link_alive) -> dict[str, list[dict]]:
    """Hand-picked courses by skill, in file order, without dead links."""
    by_skill: dict[str, list[dict]] = {}
    for item in items:
        if not alive(item['url']):
            print(f"dead link dropped: {item['url']}", file=sys.stderr)
            continue
        course = _course(item['title'], item['platform'], item['url'], item['language'], item['level'],
                         bool(item.get('certificate')), item['description'], checked, hours=item.get('hours'))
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
        average, learners = reviews.get('average') or 0, course.get('learners_count') or 0
        rated = average >= STEPIK_MIN_RATING and (reviews.get('count') or 0) >= STEPIK_MIN_REVIEWS
        popular = average >= STEPIK_POPULAR_RATING and learners >= STEPIK_POPULAR_LEARNERS
        return rated or popular or learners >= STEPIK_MIN_LEARNERS

    @staticmethod
    def score(course: dict) -> float:
        reviews = course['_reviews']
        return (reviews.get('average') or 0) * math.log1p(reviews.get('count') or 0) + math.log1p(course.get('learners_count') or 0) / 10

    def courses(self, skill: str, lang: str, checked: str, limit: int = 3) -> list[dict]:
        pattern = skill_matcher(skill)
        queries = [STEPIK_QUERIES.get(skill, skill)]
        stems: tuple[str, ...] = ()
        if lang in ('ru', 'kk') and skill in RU_TERMS:
            query, stems = RU_TERMS[skill]
            queries.append(query)

        def names_skill(title: str) -> bool:
            lowered = title.lower()
            return bool(pattern.search(lowered)) or any(stem in lowered for stem in stems)
        hits: list[tuple[int, str]] = []
        for query in queries:
            # Kazakh courses are few, one search page finds them all.
            hits += self.search(query, lang, pages=1 if lang == 'kk' else 3)
        # Details are fetched only for titles that name the skill: most search hits do not.
        ids = [course_id for course_id, title in hits if names_skill(title)]
        self.load(ids)
        found = [self.details[i] for i in dict.fromkeys(ids) if i in self.details]
        found = [course for course in found if course.get('language') == lang and self.offered(course)
                 and names_skill(course.get('title') or '') and not ARCHIVED.search(course.get('title') or '')]
        found.sort(key=self.score, reverse=True)
        return [_course(course['title'].strip(), 'Stepik', course.get('canonical_url') or f"https://stepik.org/course/{course['id']}/",
                        lang, STEPIK_LEVELS.get(course.get('difficulty') or '', 'Mixed'), bool(course.get('with_certificate')),
                        (course.get('summary') or '').strip()[:300], checked,
                        rating=course['_reviews'].get('average') or 0.0, reviews=course['_reviews'].get('count') or 0,
                        hours=whole_hours((course.get('time_to_complete') or 0) / 3600))
                for course in found[:limit]]


def whole_hours(value: float | None) -> int | None:
    """A length in whole hours, at least one; None when the source gives none."""
    if not value or value <= 0:
        return None
    return max(1, round(value))


WORKLOAD_HOURS = re.compile(r'(\d+(?:[.,]\d+)?)\s*(?:(?:-|–|to)\s*(\d+(?:[.,]\d+)?)\s*)?(?:hours?|hrs?)\b', re.I)
WORKLOAD_WEEKS = re.compile(r'(\d+)\s*weeks?\b', re.I)
WORKLOAD_MINUTES = re.compile(r'(\d+)\s*(?:minutes?|mins?)\b', re.I)


def workload_hours(text: str | None) -> int | None:
    """Total hours from Coursera's free-text workload: "Approx. 14 hours to complete", "4 weeks, 2-3 hours/week".
    A weekly load without the number of weeks says nothing about the total, so it gives None."""
    if not text:
        return None
    found = WORKLOAD_HOURS.search(text)
    if not found:
        minutes = WORKLOAD_MINUTES.search(text)
        return whole_hours(int(minutes.group(1)) / 60) if minutes else None
    low = float(found.group(1).replace(',', '.'))
    high = float((found.group(2) or found.group(1)).replace(',', '.'))
    hours = (low + high) / 2
    if re.search(r'(?:per|/|a|each)\s*week', text, re.I):
        weeks = WORKLOAD_WEEKS.search(text)
        return whole_hours(hours * int(weeks.group(1))) if weeks else None
    return whole_hours(hours)


def title_names_skill(pattern: re.Pattern, title: str) -> str | None:
    """'start' or 'end' when the skill opens or closes the title (after "Introduction to" and the like), else None.

    A skill in the middle of a title is usually a side topic ("Building Rust AWS Lambda Microservices with
    Cargo Lambda") or another meaning of the name ("Battery State-of-Charge (SOC) Estimation").
    """
    lowered = TITLE_LEADS.sub('', title.lower().strip())
    found = [match for match in pattern.finditer(lowered) if match.group()]
    if any(match.start() == 0 for match in found):
        return 'start'
    if any(not lowered[match.end():].strip(' .)') for match in found):
        return 'end'
    return None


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
    """Catalog courses in `lang` whose title starts or ends with the skill, those starting with it first."""
    pattern = skill_matcher(skill)
    matches = []
    for row in catalog:
        title = (row.get('name') or '').strip()
        if lang not in row.get('primaryLanguages', []):
            continue
        place = title_names_skill(pattern, title)
        if place:
            matches.append((place != 'start', len(title), title, row))
    matches.sort(key=lambda item: item[:3])
    return [_course(title, 'Coursera', f"https://www.coursera.org/learn/{row['slug']}", lang, 'Mixed', False,
                    (row.get('description') or '').strip()[:300], checked, access='audit',
                    hours=workload_hours(row.get('workload')))
            for _, _, title, row in matches[:limit]]


# ── Microsoft Learn ──────────────────────────────────────────────────────────

MSLEARN_LOCALES = {'en': 'en-us', 'ru': 'ru-ru'}
MSLEARN_LEVELS = {'beginner': 'Beginner', 'intermediate': 'Intermediate', 'advanced': 'Advanced'}
# Most Microsoft Learn content teaches a skill through a Microsoft product; such titles are kept only for
# skills that are that product.
MSLEARN_PRODUCT = re.compile(r'\b(?:azure|copilot|fabric|dynamics|business central|power platform|power apps|power automate|'
                             r'sentinel|cosmos|intune|entra|defender|purview|dataverse|microsoft graph|sharepoint|teams|hyper-v)\b', re.I)
# Never a course about the skill itself: games for children, partner certifications, low-code automation.
MSLEARN_SKIP = re.compile(r'minecraft|accreditation|аккредитац|partnership|партнерств|power automate|power apps|dynamics', re.I)
PART_SUFFIX = re.compile(r'[\s,:–-]*(?:part|часть)\s*\d+.*$', re.I)
PART_NUMBER = re.compile(r'(?:part|часть)\s*(\d+)', re.I)
MSLEARN_OWN_PRODUCTS = frozenset({'azure', 'microsoft 365', 'powerbi', 'sql server', 'windows server', 'active directory'})


def mslearn_catalog(lang: str, get_json: Callable[[str], Any] = fetch_json) -> list[dict]:
    """Learning paths and modules of Microsoft Learn in one locale; all of them are free."""
    data = get_json(f'https://learn.microsoft.com/api/catalog/?locale={MSLEARN_LOCALES[lang]}&type=modules,learningPaths')
    return ([{**row, '_path': True} for row in data.get('learningPaths', [])]
            + [{**row, '_path': False} for row in data.get('modules', [])])


def mslearn_courses(catalog: list[dict], skill: str, lang: str, checked: str, limit: int = 3) -> list[dict]:
    """Paths before modules, part 1 before part 2, the most popular first, among titles that start or end with
    the skill and are not about a Microsoft product or a partner certification."""
    pattern = skill_matcher(skill)
    matches = []
    for row in catalog:
        title = (row.get('title') or '').strip()
        if MSLEARN_SKIP.search(title) or skill not in MSLEARN_OWN_PRODUCTS and MSLEARN_PRODUCT.search(title):
            continue
        place = title_names_skill(pattern, title)
        if place:
            part = PART_NUMBER.search(title)
            matches.append((place != 'start', not row.get('_path'), int(part.group(1)) if part else 0,
                            -(row.get('popularity') or 0), title, row))
    matches.sort(key=lambda item: item[:5])
    courses = []
    for *_, title, row in matches[:limit]:
        levels = row.get('levels') or []
        level = MSLEARN_LEVELS.get(levels[0], 'Mixed') if levels else 'Mixed'
        courses.append(_course(title, 'Microsoft Learn', (row.get('url') or '').split('?')[0], lang, level, False,
                               (row.get('summary') or '').strip()[:300], checked,
                               hours=whole_hours((row.get('duration_in_minutes') or 0) / 60)))
    return [course for course in courses if course['course_url']]


# ── Choosing courses ─────────────────────────────────────────────────────────

COURSES_PER_SKILL = 3
# Words in a found course's title that show it teaches something else (checked by hand on 2026-12-18): such a
# course matched the skill's name but is no first step for it. Curated courses are never dropped.
OFF_TOPIC: dict[str, tuple[str, ...]] = {
    'etl': ('tensorflow',),
    'aws': ('dynamodb',),
    'ci/cd': ('machine learning',),
    'excel': ('vba',),
    'databricks': ('llm',),
    'iso 27001': ('ai act', 'ai legal'),
    'adobe photoshop': ('html5', 'css3'),
    'figma': ('слайд',),
    'ios': ('тестировщик',),
    'sap': ('сертифицированных sap', 'sap-certified', 'sap certified'),
    'microsoft 365': ('copilot',),
    'postgresql': ('оптимизац', 'optimization'),
    'jira': ('service management',),  # a help-desk product, not the tracker teams plan work in
}


def on_topic(skill: str, courses: list[dict]) -> list[dict]:
    """`courses` without those whose title marks them as teaching something else (`OFF_TOPIC`)."""
    words = OFF_TOPIC.get(skill, ())
    return [course for course in courses if not any(word in course['title'].lower() for word in words)]
MAIN_MAX_HOURS = 30  # a first course longer than this is a programme, not a step of a plan
MAIN_LEVELS = frozenset({'Beginner', 'Mixed'})


def language_order(lang: str) -> tuple[str, ...]:
    """Kazakh readers get Russian next, then English; Russian readers get English next; English stays English."""
    return {'kk': ('kk', 'ru', 'en'), 'ru': ('ru', 'en'), 'en': ('en',)}.get(lang, ('en',))


def main_course_key(course: dict, source: int, language: int) -> tuple:
    """Sort key of a candidate for the main course: smaller is better."""
    hours = course.get('hours')
    return (language, course.get('level') not in MAIN_LEVELS, hours is not None and hours > MAIN_MAX_HOURS,
            source != 0, -(course.get('rating') or 0) * math.log1p(course.get('reviews') or 0), hours is None, source)


def choose(pools: list[dict[str, list[dict]]], lang: str, limit: int = COURSES_PER_SKILL) -> list[dict]:
    """Up to `limit` free courses. The first is the main course (`main_course_key`); the rest keep the reader's
    language before others, and within a language the first course of each source (in `pools` order) before a
    second course from any source."""
    chosen: list[dict] = []
    seen: set[str] = set()

    def keys(course: dict) -> set[str]:
        # Parts of one course ("…, Part 2") count as that course.
        return {course['course_url'], PART_SUFFIX.sub('', course['title']).strip().lower()}

    def take(course: dict) -> bool:
        if keys(course) & seen or len(chosen) >= limit or MIXED_SCRIPT.search(course['title']):
            return False
        seen.update(keys(course))
        chosen.append(course)
        return True
    order = language_order(lang)
    ranked = sorted(((main_course_key(course, source, language), index, code, source, course)
                     for language, code in enumerate(order) for source, pool in enumerate(pools)
                     for index, course in enumerate(pool.get(code, []))
                     if not MIXED_SCRIPT.search(course['title'])), key=lambda item: item[:2])
    main_from = None
    if ranked:
        *_, code, source, course = ranked[0]
        take(course)
        main_from = (code, source)  # that source has had its turn
    for language in order:
        candidates = [pool.get(language, []) for pool in pools]
        for source, courses in enumerate(candidates):
            if (language, source) == main_from:
                continue
            for course in courses:
                if take(course):
                    break
        for courses in candidates:
            for course in courses:
                take(course)
    return chosen


def collect(skills: Iterable[str], checked: str, *, curated: dict[str, list[dict]], stepik: Stepik | None,
            catalog: list[dict], mslearn: dict[str, list[dict]] | None = None,
            fallback: Callable[[str, str], list] | None = None) -> list[tuple[str, str, list]]:
    """`(skill, lang, courses)` rows for every skill in all site languages."""
    entries = []
    for index, skill in enumerate(sorted(set(skills)), 1):
        if index % 20 == 0:
            print(f'free courses: {index} skills done', file=sys.stderr, flush=True)
        picked: dict[str, list[dict]] = {}
        for course in curated.get(skill, []):
            picked.setdefault(course['language'], []).append(course)
        stepik_found: dict[str, list[dict]] = {}
        if stepik is not None:
            for language in ('ru', 'en', 'kk'):
                try:
                    stepik_found[language] = stepik.courses(skill, language, checked)
                except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as error:
                    print(f'stepik {skill}/{language} skipped ({type(error).__name__})', file=sys.stderr)
        microsoft = {language: mslearn_courses(rows, skill, language, checked)
                     for language, rows in (mslearn or {}).items()}
        coursera_found = {'en': coursera_courses(catalog, skill, 'en', checked)} if catalog else {}
        found = [{language: on_topic(skill, courses) for language, courses in pool.items()}
                 for pool in (stepik_found, microsoft, coursera_found)]
        for lang in LANGUAGES:
            courses = choose([picked, *found], lang)
            if courses:
                entries.append((skill, lang, courses))
            elif fallback is not None:
                # A plan offers free courses only: a paid one from the old catalog is not a step anyone can take.
                entries.append((skill, lang, [course for course in fallback(skill, lang)
                                              if course.get('price_type') != 'paid']))
    return entries


def refresh(connection: Any, countries: Iterable[str], now: datetime, *, dry_run: bool = False) -> int:
    from infrastructure.content_store import upsert_skill_courses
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
    mslearn: dict[str, list[dict]] = {}
    for language in MSLEARN_LOCALES:
        try:
            mslearn[language] = mslearn_catalog(language)
        except (urllib.error.URLError, TimeoutError, ValueError) as error:
            print(f'microsoft learn {language} skipped ({type(error).__name__})', file=sys.stderr)
    from infrastructure.ml.course_finder import CourseFinderService
    finder = CourseFinderService()
    entries = collect(skills, checked, curated=curated, stepik=Stepik(), catalog=catalog, mslearn=mslearn,
                      fallback=finder.find_courses)
    if dry_run:
        for skill, lang, courses in entries:
            for course in courses:
                hours = course.get('hours')
                print(f"{skill:24} {lang}  {course.get('platform', '—'):22} {course.get('price_type', ''):5} "
                      f"{(str(hours) + 'h') if hours else '—':>5}  {course.get('language', ''):2}  {course.get('title', '')[:60]}")
            if not courses:
                print(f'{skill:24} {lang}  no free course')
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
