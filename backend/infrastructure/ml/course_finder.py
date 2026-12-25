import csv
import json
import math
import re
import sys
import threading
from functools import lru_cache
from typing import Any

from core import config
from core.config import TOP_N_COURSES
from domain.roadmap import generate_roadmap

# How each skill is named in course titles and catalog topics, as regular expressions over lowercase text.
# Skills not listed are searched by their own name as a whole word. Ambiguous names (c, r, go, 1c, soc)
# need context, or a networking course called "JNCIS part 1C" would teach 1C.
SEARCH_TERMS: dict[str, tuple[str, ...]] = {
    'c': (r'\bc \(programming language\)', r'\bc programming\b', r'\bprogramming in c(?![\w+#])', r'\bc language\b',
          r'\bязык[еа]? c(?![\w+#])', r'(?<![\w+#])c(?![\w+#])\s*(?:/|и)\s*c\+\+'),
    'r': (r'\br \(programming language\)', r'\br programming\b', r'\bprogramming (?:in|with) r\b', r'\b(?:in|with|using) r\b(?![\w.\'-])',
          r'\bязык[еа]? r\b', r'\bна r\b'),
    'go': (r'\bgolang\b', r'\bgo programming\b', r'\bgo \(golang\)', r'\bязык[еа]? go\b', r'\bна go\b', r'\bpro go\b',
           r'\bgo developer\b', r'\bgo-разработ'),
    'java': (r'\bjava\b(?!\s*script)',),
    '1c': (r'\b1[сc]\s*:', r'(?<![\w-])1[сc]\s+(?:предприятие|бухгалтерия|упп|зуп|erp|программист|разработ)',
           r'(?:программист\w*|разработ\w*|платформ\w*|конфигураци\w*|администрирован\w*)\s+1[сc]\b'),
    'sas': (r'\bsas\b(?! token)',),
    'excel': (r'\bexcel\b',),
    'powerbi': (r'\bpower\s*bi\b',),
    'react.js': (r'\breact(?:\.?js)?\b(?!\s+native)',),
    'angular.js': (r'\bangular(?:\.?js)?\b',),
    'vue.js': (r'\bvue(?:\.?js)?\b',),
    'node.js': (r'\bnode(?:\.?js)?\b',),
    'next.js': (r'\bnext\.?js\b',),
    'no-sql': (r'\bno-?sql\b',),
    'ci/cd': (r'\bci\s*/\s*cd\b', r'\bcontinuous (?:integration|delivery|deployment)\b'),
    'rest api': (r'\brest(?:ful)?\s+apis?\b', r'\brest-?api\b'),
    'a/b testing': (r'\ba/?b[\s-]?test', r'\bа/б[\s-]?тест'),
    'scikit-learn': (r'\bscikit[\s-]?learn\b', r'\bsklearn\b'),
    'machine learning': (r'\bmachine learning\b', r'машинн\w+ обучени'),
    'deep learning': (r'\bdeep learning\b', r'глубок\w+ обучени', r'нейронн\w+ сет'),
    'llm': (r'\bllms?\b', r'\blarge language models?\b', r'\bgpt\b', r'\bprompt engineering\b'),
    'nlp': (r'\bnlp\b', r'\bnatural language processing\b', r'обработк\w+ естественного языка'),
    'computer vision': (r'\bcomputer vision\b', r'\bopencv\b', r'компьютерн\w+ зрени'),
    'rag': (r'\brag\b', r'\bretrieval[\s-]augmented\b'),
    'statistics': (r'\bstatistics\b', r'\bstatistical\b', r'статистик'),
    'etl': (r'\betl\b', r'\bdata pipelines?\b'),
    'data modeling': (r'\bdata model(?:l)?ing\b', r'\bdimensional model', r'моделировани\w+ данных'),
    'postgresql': (r'\bpostgre(?:s|sql)\b',),
    'gcp': (r'\bgcp\b', r'\bgoogle cloud\b'),
    'aws': (r'\baws\b', r'\bamazon web services\b'),
    'azure': (r'\bazure\b',),
    'monitoring': (r'\bprometheus\b', r'\bgrafana\b', r'\bobservability\b', r'\b(?:system|infrastructure|application|it) monitoring\b',
                   r'мониторинг\w*'),
    'networking': (r'\bcomputer network', r'\bnetworking\b', r'\bccna\b', r'\btcp/ip\b', r'компьютерн\w+ сет', r'\bсет(?:и|ей) передачи'),
    'agile': (r'\bagile\b', r'\bscrum\b', r'\bkanban\b', r'\bскрам\b', r'\bаджайл'),
    'jira': (r'\bjira\b',),
    'confluence': (r'\bconfluence\b',),
    'microsoft 365': (r'\b(?:microsoft|office) 365\b', r'\bm365\b', r'\bintune\b', r'\bexchange (?:server|online)\b'),
    'windows server': (r'\bwindows server\b',),
    'active directory': (r'\bactive directory\b', r'\bentra id\b'),
    'vmware': (r'\bvmware\b', r'\bvsphere\b', r'\bhyper-v\b'),
    'cisco': (r'\bcisco\b', r'\bccna\b', r'\bccnp\b'),
    'vpn': (r'\bvpn\b',),
    'zabbix': (r'\bzabbix\b', r'\bnagios\b'),
    'itil': (r'\bitil\b', r'\bitsm\b', r'\bservicenow\b'),
    'firewalls': (r'\bfirewalls?\b', r'\bfortinet\b', r'\bfortigate\b', r'\bpalo alto\b', r'межсетев\w+ экран'),
    'siem': (r'\bsiem\b', r'\bsplunk\b', r'\bqradar\b'),
    'soc': (r'\bsoc analyst\b', r'\bsecurity operations cent', r'\bsoc\b(?!\s*2)'),
    'iam': (r'\biam\b', r'\bidentity and access management\b'),
    'owasp': (r'\bowasp\b', r'\bweb application security\b'),
    'iso 27001': (r'\biso\s*/?\s*(?:iec\s*)?27001\b', r'\bnist\b'),
    'penetration testing': (r'\bpenetration test', r'\bpentest', r'\bethical hacking\b', r'пентест', r'этичн\w+ хак'),
    'vulnerability management': (r'\bvulnerability (?:management|assessment|scanning)\b', r'\bnessus\b', r'уязвимост'),
    'figma': (r'\bfigma\b',),
    'adobe photoshop': (r'\bphotoshop\b',),
    'adobe illustrator': (r'\badobe illustrator\b', r'\billustrator cc\b', r'\billustrator\s+\d{4}\b', r'\billustrator\b(?= for| course| essentials| masterclass)'),
    'adobe after effects': (r'\bafter effects\b',),
    'adobe indesign': (r'\bindesign\b',),
    'ux research': (r'\bux research', r'\buser research\b', r'\busability testing\b', r'ux[\s-]исследован'),
    'prototyping': (r'\b(?:ux|ui|app|web|figma|rapid|interactive)\s+prototyp', r'\bprototyping\b(?=.*\b(?:ux|ui|figma|design))', r'\bwireframing\b',
                    r'прототипировани\w*\s+(?:интерфейс|сайт|в figma|приложени)'),
    'design systems': (r'\bdesign systems?\b', r'дизайн[\s-]систем'),
    'test automation': (r'\btest automation\b', r'\bautomation testing\b', r'\bautomated testing\b', r'автоматизаци\w+ тестировани', r'автотест'),
    'manual testing': (r'\bmanual testing\b', r'\bsoftware testing\b', r'ручн\w+ тестировани', r'тестировани\w+ (?:по|программного)'),
    'jmeter': (r'\bjmeter\b', r'\bload testing\b', r'\bperformance testing\b', r'нагрузочн\w+ тестировани'),
    'bpmn': (r'\bbpmn\b', r'\bbusiness process model'),
    'uml': (r'\buml\b',),
    'requirements': (r'\brequirements (?:gathering|elicitation|analysis|management|engineering)\b', r'\bsoftware requirements\b',
                     r'\buser stories\b', r'\bbusiness analysis\b', r'бизнес[\s-]анализ', r'требовани\w+ к по', r'работ\w+ с требованиями'),
    'stakeholder management': (r'\bstakeholder (?:management|engagement)\b', r'управлени\w+ стейкхолдер'),
    'product management': (r'\bproduct management\b', r'\bproduct manager\b', r'\bproduct owner\b', r'продакт[\s-]менеджмент',
                           r'управлени\w+ продукт'),
    'product analytics': (r'\bproduct analytics\b', r'\bgoogle analytics\b', r'\bamplitude\b', r'\bmixpanel\b', r'продуктов\w+ аналитик'),
    'risk management': (r'\b(?:project|it|operational) risk management\b', r'\brisk management (?:for|in) (?:projects|it)\b',
                        r'управлени\w+ рисками проект'),
    'pmp': (r'\bpmp\b', r'\bprince2\b', r'\bpmbok\b'),
    'ms project': (r'\b(?:ms|microsoft) project\b',),
    'data visualization': (r'\bdata visuali[sz]ation\b', r'визуализаци\w+ данных'),
    'sql server': (r'\bsql server\b', r'\bt-sql\b'),
    'chef': (r'\bchef (?:infra|automate|cookbook)', r'\bchef\b(?= devops| configuration| for devops)'),
    'gdpr': (r'\bgdpr\b',),
    'ssis': (r'\bssis\b', r'\bsql server integration services\b'),
}

_KK_RE = re.compile(r'[ӘәҒғҚқҢңӨөҰұҮүҺһІі]')
_RU_RE = re.compile(r'[А-Яа-яЁё]')
_EN_RE = re.compile(r'[A-Za-z]')

# Default NA markers recognized by pandas.read_csv so empty/NA cells match previous None output.
_CSV_NA = frozenset({
    '', '#N/A', '#N/A N/A', '#NA', '-1.#IND', '-1.#QNAN', '-NaN', '-nan',
    '1.#IND', '1.#QNAN', '<NA>', 'N/A', 'NA', 'NULL', 'NaN', 'None', 'n/a', 'nan', 'null',
})

MAX_COURSE_CACHE = 512


def skill_pattern(skill: str) -> str:
    """A regular expression for the skill in lowercase course titles and topics."""
    terms = SEARCH_TERMS.get(skill)
    if terms:
        return '|'.join(f'(?:{term})' for term in terms)
    name = re.escape(skill.lower().replace('_', ' '))
    return rf'(?<![\w+#.]){name}(?![\w+#])'


@lru_cache(maxsize=256)
def _compiled_skill_pattern(skill: str) -> re.Pattern[str]:
    return re.compile(skill_pattern(skill))


def course_matches_filters(course: dict, filters: dict[str, Any]) -> bool:
    """Whether one serialized course passes the filters `_apply_dynamic_filters` applies to the catalog."""
    def lowered(values) -> set[str]:
        return {str(value).lower() for value in ([values] if isinstance(values, str) else values)}
    if filters.get('levels') and str(course.get('level') or '').lower() not in lowered(filters['levels']):
        return False
    if filters.get('price_types') and str(course.get('price_type') or '').lower() not in lowered(filters['price_types']):
        return False
    if filters.get('platforms') and str(course.get('platform') or '').lower() not in lowered(filters['platforms']):
        return False
    if filters.get('languages') and course.get('language') not in set(filters['languages']):
        return False
    if filters.get('has_certificate') is not None and bool(course.get('certificate')) != bool(filters['has_certificate']):
        return False
    query = str(filters.get('search_query') or '').lower().strip()
    if query and query not in f"{course.get('title') or ''} {course.get('description') or ''}".lower():
        return False
    return True


def _clean_text(raw: str | None) -> str | None:
    if raw is None or raw in _CSV_NA:
        return None
    return raw


def _parse_float(raw: str | None) -> float | None:
    text = _clean_text(raw)
    if text is None:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    return None if math.isnan(value) else value


def _normalize_level(raw: str | None) -> str:
    text = (_clean_text(raw) or '').strip().lower()
    if text in {'0', '0.0'} or 'beginner' in text or 'нач' in text:
        return 'Beginner'
    if text in {'1', '1.0'} or 'intermediate' in text or 'сред' in text:
        return 'Intermediate'
    if text in {'2', '2.0'} or 'advanced' in text or 'продвин' in text or 'профессион' in text:
        return 'Advanced'
    return 'Mixed'


def _normalize_certificate(raw: str | None) -> bool:
    text = (_clean_text(raw) or '').strip().lower()
    return text in {'true', '1', 'yes', 'y', 'да', 'certificate', 'сертификат'}


def _detect_language(title: str | None, description: str | None, language: str | None = None) -> str:
    lang = _clean_text(language)
    if lang:
        text = lang.strip().lower()
        if text.startswith('en'):
            return 'en'
        if text.startswith('ru'):
            return 'ru'
        if text.startswith('kk') or text.startswith('kz'):
            return 'kk'
        return 'other'

    text = f'{title or ""} {description or ""}'
    if _KK_RE.search(text):
        return 'kk'
    if _RU_RE.search(text):
        return 'ru'
    if _EN_RE.search(text):
        return 'en'
    return 'other'


NOT_PAID = ('free', 'unknown')


def _infer_price_type(row: dict[str, str | None], platform_lower: str) -> str:
    for col in ('price_type', 'price', 'is_paid', 'is_free'):
        raw = _clean_text(row.get(col))
        if raw is None:
            continue
        numeric = _parse_float(raw)
        if numeric is not None:
            if col == 'is_paid':
                return 'paid' if numeric > 0 else 'free'
            if col == 'is_free':
                return 'free' if numeric > 0 else 'paid'
            return 'free' if numeric <= 0 else 'paid'
        text = raw.strip().lower()
        if text in {'free', '0', '0.0', 'false', 'no', 'бесплатно', 'тегін'}:
            return 'free'
        if text in {'paid', 'true', 'yes', 'платно', 'ақылы'}:
            return 'paid'

    if platform_lower in {'udemy', 'udacity'}:
        return 'paid'
    if platform_lower in {'stepik', 'coursera', 'edx'}:
        return 'free'
    return 'unknown'


class _CourseRecord:
    __slots__ = (
        'title', 'description', 'platform', 'platform_lower', 'course_url',
        'title_lower', 'topic_lower', 'rating', 'reviews', 'fair_score',
        'level', 'level_lower', 'certificate', 'language', 'price_type', 'price', 'priority',
    )

    def __init__(
        self,
        *,
        title: str | None,
        description: str | None,
        platform: str | None,
        platform_lower: str,
        course_url: str | None,
        title_lower: str,
        topic_lower: str,
        rating: float,
        reviews: int,
        fair_score: float,
        level: str,
        level_lower: str,
        certificate: bool,
        language: str,
        price_type: str,
        price: float | None,
        priority: float | None,
    ) -> None:
        self.title = title
        self.description = description
        self.platform = platform
        self.platform_lower = platform_lower
        self.course_url = course_url
        self.title_lower = title_lower
        self.topic_lower = topic_lower
        self.rating = rating
        self.reviews = reviews
        self.fair_score = fair_score
        self.level = level
        self.level_lower = level_lower
        self.certificate = certificate
        self.language = language
        self.price_type = price_type
        self.price = price
        self.priority = priority

    def serialize(self) -> dict[str, Any]:
        return {
            'title': self.title,
            'description': self.description,
            'platform': self.platform,
            'rating': round(self.rating, 2),
            'reviews': self.reviews,
            'difficulty': self.level,
            'level': self.level,
            'certificate': self.certificate,
            'course_url': self.course_url,
            'language': self.language,
            'price_type': self.price_type,
            'price': self.price,
        }


def _load_catalog() -> tuple[tuple[_CourseRecord, ...], dict[str, Any]]:
    with config.ROADMAP_PATH.open(encoding='utf-8') as source:
        profiles = json.load(source)

    records: list[_CourseRecord] = []
    intern = sys.intern
    with config.COURSES_PATH.open(encoding='utf-8', newline='') as source:
        for row in csv.DictReader(source):
            title = _clean_text(row.get('title'))
            description = _clean_text(row.get('description'))
            platform_raw = _clean_text(row.get('platform'))
            platform = intern(platform_raw) if platform_raw is not None else None
            platform_lower = intern((platform_raw or '').strip().lower())
            course_url = _clean_text(row.get('course_url'))
            topic_raw = _clean_text(row.get('topic')) or ''
            topic_lower = intern(topic_raw.lower())
            title_lower = (title or '').lower()

            rating_val = _parse_float(row.get('rating'))
            rating = rating_val if rating_val is not None else 0.0
            reviews_val = _parse_float(row.get('number_of_reviews'))
            reviews = int(reviews_val) if reviews_val is not None else 0
            fair_score = rating * math.log1p(reviews)

            level = intern(_normalize_level(row.get('difficulty')))
            level_lower = intern(level.lower())
            certificate = _normalize_certificate(row.get('certificate'))
            language = intern(_detect_language(title, description, row.get('language')))
            price_type = intern(_infer_price_type(row, platform_lower))
            price_val = _parse_float(row.get('price'))
            price = round(price_val, 2) if price_val is not None else None
            priority = _parse_float(row.get('priority'))

            records.append(_CourseRecord(
                title=title,
                description=description,
                platform=platform,
                platform_lower=platform_lower,
                course_url=course_url,
                title_lower=title_lower,
                topic_lower=topic_lower,
                rating=rating,
                reviews=reviews,
                fair_score=fair_score,
                level=level,
                level_lower=level_lower,
                certificate=certificate,
                language=language,
                price_type=price_type,
                price=price,
                priority=priority,
            ))
    return tuple(records), profiles


def _record_matches_filters(rec: _CourseRecord, filters: dict[str, Any]) -> bool:
    levels = filters.get('levels')
    if levels:
        target = {str(v).lower() for v in ([levels] if isinstance(levels, str) else levels)}
        if rec.level_lower not in target:
            return False
    price_types = filters.get('price_types')
    if price_types:
        target = {str(v).lower() for v in ([price_types] if isinstance(price_types, str) else price_types)}
        if rec.price_type not in target:
            return False
    platforms = filters.get('platforms')
    if platforms:
        target = {str(v).lower() for v in ([platforms] if isinstance(platforms, str) else platforms)}
        if rec.platform_lower not in target:
            return False
    languages = filters.get('languages')
    if languages:
        target = set([languages] if isinstance(languages, str) else languages)
        if rec.language not in target:
            return False
    if filters.get('has_certificate') is not None and rec.certificate != bool(filters['has_certificate']):
        return False
    search_query = filters.get('search_query')
    if search_query:
        q = str(search_query).lower().strip()
        if q and q not in rec.title_lower and q not in (rec.description or '').lower():
            return False
    return True


class CourseFinderService:
    def __init__(self):
        self._records, self.profession_profiles = _load_catalog()
        self._ru_records = tuple(rec for rec in self._records if rec.priority is not None)
        self._unique_topics = frozenset(rec.topic_lower for rec in self._records if rec.topic_lower)
        self._ru_unique_topics = frozenset(rec.topic_lower for rec in self._ru_records if rec.topic_lower)
        # Thread-safe in-memory cache for course matching (bounded to avoid unbounded growth on arbitrary filters).
        self._cache_lock = threading.Lock()
        self._course_cache: dict[tuple, list] = {}

    def _merge_course_lists(self, *course_lists: list, limit: int | None = None) -> list:
        merged = []
        seen = set()
        for courses in course_lists:
            for course in courses or []:
                key = (
                    str(course.get('title') or '').strip().lower(),
                    str(course.get('platform') or '').strip().lower(),
                )
                if key in seen:
                    continue
                seen.add(key)
                merged.append(course)
                if limit and len(merged) >= limit:
                    return merged
        return merged

    def _find_courses_for_locale(self, skill: str, lang: str, filters: dict[str, Any] | None = None) -> list:
        # Convert filters dict to a hashable type for robust cache lookup
        filters_key = None
        if filters:
            def make_hashable(val):
                if isinstance(val, list):
                    return tuple(make_hashable(item) for item in val)
                if isinstance(val, dict):
                    return frozenset((k, make_hashable(v)) for k, v in val.items())
                return val
            filters_key = frozenset((k, make_hashable(v)) for k, v in filters.items() if v is not None)

        cache_key = (skill, lang, filters_key)

        with self._cache_lock:
            if cache_key in self._course_cache:
                return self._course_cache[cache_key]

        if lang == 'en':
            primary = self._find_courses_en(skill, filters=filters)
            result = self._merge_course_lists(primary, limit=TOP_N_COURSES)
            if len(result) < TOP_N_COURSES:
                result = self._merge_course_lists(primary, self._find_courses_ru(skill, filters=filters), limit=TOP_N_COURSES)
        else:
            primary = self._find_courses_ru(skill, filters=filters)
            result = self._merge_course_lists(primary, limit=TOP_N_COURSES)
            if len(result) < TOP_N_COURSES:
                result = self._merge_course_lists(primary, self._find_courses_en(skill, filters=filters), limit=TOP_N_COURSES)

        with self._cache_lock:
            if len(self._course_cache) >= MAX_COURSE_CACHE and cache_key not in self._course_cache:
                self._course_cache.pop(next(iter(self._course_cache)))
            self._course_cache[cache_key] = result

        return result

    def _find_courses_en(self, skill: str, top_n: int = TOP_N_COURSES, filters: dict[str, Any] | None = None) -> list:
        return self._search(skill, top_n, filters, prefer_russian=False)

    def _find_courses_ru(self, skill: str, top_n: int = TOP_N_COURSES, filters: dict[str, Any] | None = None) -> list:
        return self._search(skill, top_n, filters, prefer_russian=True)

    def _search(self, skill: str, top_n: int, filters: dict[str, Any] | None, prefer_russian: bool) -> list:
        """Courses whose title or catalog topic names the skill, best first.

        Descriptions are not searched: they mention many tools in passing, which put a water-quality course
        under "monitoring". Russian search keeps only courses with a catalog priority (Russian-language
        platforms first) and sorts by it.
        """
        pattern = _compiled_skill_pattern(skill)
        search = pattern.search
        pool = self._ru_records if prefer_russian else self._records
        topics = self._ru_unique_topics if prefer_russian else self._unique_topics
        matching_topics = {topic for topic in topics if search(topic) is not None}
        active_filters = filters or {}

        matches: list[tuple[tuple, _CourseRecord]] = []
        for rec in pool:
            title_match = search(rec.title_lower)
            if title_match is None and rec.topic_lower not in matching_topics:
                continue
            if active_filters and not _record_matches_filters(rec, active_filters):
                continue
            if title_match is not None:
                match_level = 1 if title_match.end() <= 40 or search(rec.title_lower[:40]) is not None else 2
            else:
                match_level = 3
            key = (rec.priority, match_level, -rec.fair_score) if prefer_russian else (match_level, -rec.fair_score)
            matches.append((key, rec))

        if not matches:
            return []
        matches.sort(key=lambda item: item[0])

        result: list[dict[str, Any]] = []
        seen_titles: set[str | None] = set()
        for _, rec in matches:
            if rec.title in seen_titles:
                continue
            seen_titles.add(rec.title)
            result.append(rec.serialize())
            if len(result) >= top_n:
                break
        return result

    def find_courses(self, skill: str, lang: str = 'en') -> list:
        """Courses for one skill in the user's language, best first. A plan offers no paid course, so one that is not paid
        comes first, in another language too: the best one alone left "no course" beside a free one."""
        return (self._find_courses_for_locale(skill, lang, filters={'price_types': NOT_PAID})
                or self._find_courses_for_locale(skill, lang))

    def get_roadmap_with_courses(
        self,
        profession: str,
        student_skills: list[str],
        lang: str = 'en',
        filters: dict[str, Any] | None = None,
    ) -> tuple[dict, list]:
        """Генерация базовой карты (вызывается один раз при инициализации)."""
        profession_profile = self.profession_profiles.get(profession, {})

        roadmap = generate_roadmap(
            profession=profession,
            student_raw_skills=student_skills,
            profession_profile=profession_profile,
        )

        result = {}
        for cat, skills in roadmap['gap'].items():
            result[cat] = {}
            for skill in skills:
                result[cat][skill] = {
                    'courses': self._find_courses_for_locale(skill, lang, filters=filters)
                }

        return result, roadmap['full']

    def update_courses_by_filters(
        self,
        skills_gaps: list[str],
        lang: str = 'en',
        filters: dict[str, Any] | None = None,
    ) -> dict[str, list]:
        """Быстрый пересчет только курсов для переданного списка навыков при изменении фильтров.

        Принимает плоский список навыков (gaps), требующих обучения.
        """
        updated_courses = {}
        for skill in dict.fromkeys(skills_gaps):
            updated_courses[skill] = self._find_courses_for_locale(skill, lang, filters=filters)
        return updated_courses

    def get_gap_summary_for_all(self, student_skills: list[str], lang: str = 'en') -> dict:
        """Рассчитывает gap и full роадмапы для всех имеющихся профессий."""
        summaries = {}
        for profession in self.profession_profiles.keys():
            profession_profile = self.profession_profiles.get(profession, {})
            roadmap = generate_roadmap(
                profession=profession,
                student_raw_skills=student_skills,
                profession_profile=profession_profile,
            )

            # Находим курсы для всех gap-скиллов этой профессии
            roadmap_with_courses = {}
            for cat, skills in roadmap['gap'].items():
                roadmap_with_courses[cat] = {}
                for skill in skills:
                    roadmap_with_courses[cat][skill] = {
                        'courses': self._find_courses_for_locale(skill, lang)
                    }

            summaries[profession] = {
                'full': roadmap['full'],
                'gap': roadmap['gap'],
                'roadmap_with_courses': roadmap_with_courses,
            }
        return summaries
