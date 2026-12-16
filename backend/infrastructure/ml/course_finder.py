import pandas as pd
import numpy as np
import re
import threading
from typing import Any
from domain.roadmap import generate_roadmap
from core.config import TOP_N_COURSES
from infrastructure.ml.artifacts import load_courses
from utils.python_types import safe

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


def skill_pattern(skill: str) -> str:
    """A regular expression for the skill in lowercase course titles and topics."""
    terms = SEARCH_TERMS.get(skill)
    if terms:
        return '|'.join(f'(?:{term})' for term in terms)
    name = re.escape(skill.lower().replace('_', ' '))
    return rf'(?<![\w+#.]){name}(?![\w+#])'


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


class CourseFinderService:
    def __init__(self):
        self.courses, self.profession_profiles = load_courses()
        # Thread-safe in-memory cache for course matching
        self._cache_lock = threading.Lock()
        self._course_cache = {}
        # Precompute the prepared dataframe once at startup
        self._df_prepared = self._prepare_base_dataframe()

    def _normalize_level(self, raw) -> str:
        text = str(safe(raw) or '').strip().lower()
        if text in {'0', '0.0'} or 'beginner' in text or 'нач' in text:
            return 'Beginner'
        if text in {'1', '1.0'} or 'intermediate' in text or 'сред' in text:
            return 'Intermediate'
        if text in {'2', '2.0'} or 'advanced' in text or 'продвин' in text or 'профессион' in text:
            return 'Advanced'
        return 'Mixed'

    def _normalize_certificate(self, raw) -> bool:
        text = str(safe(raw) or '').strip().lower()
        return text in {'true', '1', 'yes', 'y', 'да', 'certificate', 'сертификат'}

    def _detect_language(self, row) -> str:
        if 'language' in row and safe(row.get('language')):
            text = str(row.get('language')).strip().lower()
            if text.startswith('en'):
                return 'en'
            if text.startswith('ru'):
                return 'ru'
            if text.startswith('kk') or text.startswith('kz'):
                return 'kk'
            return 'other'

        text = f"{safe(row.get('title')) or ''} {safe(row.get('description')) or ''}"
        if re.search(r'[ӘәҒғҚқҢңӨөҰұҮүҺһІі]', text):
            return 'kk'
        if re.search(r'[А-Яа-яЁё]', text):
            return 'ru'
        if re.search(r'[A-Za-z]', text):
            return 'en'
        return 'other'

    def _infer_price_type(self, row) -> str:
        for col in ('price_type', 'price', 'is_paid', 'is_free'):
            if col not in row or pd.isna(row.get(col)):
                continue
            numeric = pd.to_numeric(row.get(col), errors='coerce')
            if pd.notna(numeric):
                if col == 'is_paid':
                    return 'paid' if float(numeric) > 0 else 'free'
                if col == 'is_free':
                    return 'free' if float(numeric) > 0 else 'paid'
                return 'free' if float(numeric) <= 0 else 'paid'
            text = str(row.get(col)).strip().lower()
            if text in {'free', '0', '0.0', 'false', 'no', 'бесплатно', 'тегін'}:
                return 'free'
            if text in {'paid', 'true', 'yes', 'платно', 'ақылы'}:
                return 'paid'
        
        platform = str(safe(row.get('platform')) or '').strip().lower()
        if platform in {'udemy', 'udacity'}:
            return 'paid'
        if platform in {'stepik', 'coursera', 'edx'}:
            return 'free'
        return 'unknown'

    def _normalize_price_amount(self, row):
        if 'price' not in row or pd.isna(row.get('price')):
            return None
        numeric = pd.to_numeric(row.get('price'), errors='coerce')
        if pd.isna(numeric):
            return None
        return round(float(numeric), 2)

    def _serialize_course_row(self, row) -> dict:
        level = self._normalize_level(row.get('difficulty'))
        return {
            'title': safe(row['title']),
            'description': safe(row['description']),
            'platform': safe(row['platform']),
            'rating': round(float(safe(row.get('rating')) or 0), 2),
            'reviews': int(safe(row.get('number_of_reviews')) or 0),
            'difficulty': level,
            'level': level,
            'certificate': self._normalize_certificate(row.get('certificate')),
            'course_url': safe(row.get('course_url')),
            'language': self._detect_language(row),
            'price_type': self._infer_price_type(row),
            'price': self._normalize_price_amount(row),
        }

    def _apply_dynamic_filters(self, df: pd.DataFrame, filters: dict[str, Any]) -> pd.DataFrame:
        """Применяет кастомные пользовательские фильтры к DataFrame перед ранжированием."""
        if not filters:
            return df

        # Фильтр по уровню сложности (передается списком или строкой, например: ['Beginner', 'Intermediate'])
        if 'levels' in filters and filters['levels']:
            target_levels = [level.lower() for level in filters['levels']]
            df = df[df['_level_normalized'].str.lower().isin(target_levels)]

        # Фильтр по типу цены ('free', 'paid')
        if 'price_types' in filters and filters['price_types']:
            target_prices = [p.lower() for p in filters['price_types']]
            df = df[df['_price_type_inferred'].str.lower().isin(target_prices)]

        # Фильтр по платформам (например: ['stepik', 'coursera'])
        if 'platforms' in filters and filters['platforms']:
            target_platforms = [p.lower() for p in filters['platforms']]
            df = df[df['platform'].astype(str).str.lower().isin(target_platforms)]

        # Фильтр по языкам (например: ['ru', 'en'])
        if 'languages' in filters and filters['languages']:
            df = df[df['_lang_detected'].isin(filters['languages'])]

        # Наличие сертификата (bool)
        if 'has_certificate' in filters and filters['has_certificate'] is not None:
            df = df[df['_cert_normalized'] == bool(filters['has_certificate'])]

        # Дополнительный текстовый текстовый поиск внутри результатов (подстрока)
        if 'search_query' in filters and filters['search_query']:
            q = str(filters['search_query']).lower().strip()
            df = df[df['_title_lower'].str.contains(q, regex=False, na=False) | 
                    df['_desc_lower'].str.contains(q, regex=False, na=False)]

        return df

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
            secondary = self._find_courses_ru(skill, filters=filters)
        else:
            primary = self._find_courses_ru(skill, filters=filters)
            secondary = self._find_courses_en(skill, filters=filters)
            
        result = self._merge_course_lists(primary, secondary, limit=TOP_N_COURSES)
        
        with self._cache_lock:
            self._course_cache[cache_key] = result
            
        return result

    def _prepare_base_dataframe(self) -> pd.DataFrame:
        """Предварительно вычисляет базовые признаки для фильтрации и ранжирования."""
        if not hasattr(self, '_df_prepared') or self._df_prepared is None:
            if not hasattr(self, 'courses') or self.courses is None:
                return pd.DataFrame()
            df = self.courses.copy()
            # Downcast ratings and review counts to minimize memory footprint and speed up calculations
            df['rating'] = pd.to_numeric(df['rating'], errors='coerce').fillna(0).astype(np.float32)
            df['number_of_reviews'] = pd.to_numeric(df['number_of_reviews'], errors='coerce').fillna(0).astype(np.int32)
            df['_title_lower'] = df['title'].str.lower()
            df['_desc_lower'] = df['description'].astype(str).str.lower()
            df['_topic_lower'] = df['topic'].fillna('').astype(str).str.lower()
            
            # Ленивая нормализация для применения фильтров на уровне векторных операций
            df['_level_normalized'] = df['difficulty'].apply(self._normalize_level).astype('category')
            df['_price_type_inferred'] = df.apply(self._infer_price_type, axis=1).astype('category')
            df['_lang_detected'] = df.apply(self._detect_language, axis=1).astype('category')
            df['_cert_normalized'] = df['certificate'].apply(self._normalize_certificate)
            
            if 'priority' in df.columns:
                df['priority'] = pd.to_numeric(df['priority'], errors='coerce')
            
            if 'platform' in df.columns:
                df['platform'] = df['platform'].astype('category')
                
            self._df_prepared = df
        return self._df_prepared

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
        pattern = skill_pattern(skill)
        df = self._prepare_base_dataframe()
        if prefer_russian:
            df = df[df['priority'].notna()]
        in_topic = df['_topic_lower'].str.contains(pattern, regex=True, na=False)
        in_title = df['_title_lower'].str.contains(pattern, regex=True, na=False)
        df = self._apply_dynamic_filters(df[in_topic | in_title].copy(), filters or {})
        if df.empty:
            return []
        title_start = df['_title_lower'].str[:40].str.contains(pattern, regex=True, na=False)
        in_title = df['_title_lower'].str.contains(pattern, regex=True, na=False)
        df['match_level'] = np.select([title_start, in_title], [1, 2], default=3)  # 3: topic only
        df['fair_score'] = df['rating'] * np.log1p(df['number_of_reviews'])
        order = ['priority', 'match_level', 'fair_score'] if prefer_russian else ['match_level', 'fair_score']
        df = df.sort_values(by=order, ascending=[True] * (len(order) - 1) + [False])
        df = df.drop_duplicates(subset=['title'], keep='first')
        return [self._serialize_course_row(row) for _, row in df.head(top_n).iterrows()]

    def find_courses(self, skill: str, lang: str = 'en') -> list:
        """Courses for one skill in the user's language, best first."""
        return self._find_courses_for_locale(skill, lang)

    def get_roadmap_with_courses(
        self,
        profession: str,
        student_skills: list[str],
        lang: str = 'en',
        filters: dict[str, Any] | None = None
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
        filters: dict[str, Any] | None = None
    ) -> dict[str, list]:
        """Быстрый пересчет только курсов для переданного списка навыков при изменении фильтров.
        
        Принимает плоский список навыков (gaps), требующих обучения.
        """
        updated_courses = {}
        for skill in skills_gaps:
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
                "full": roadmap["full"],
                "gap": roadmap["gap"],
                "roadmap_with_courses": roadmap_with_courses
            }
        return summaries
