"""Ways to write a skill that people use in a form or a resume, but too loose, or too rare, for the vacancy classifier
(ingestion.classify.SKILL_PATTERNS). Mostly Russian spellings of English names. The site's skill field knows the same
ones: SYNONYMS in frontend/src/data/skillSynonyms.js."""
import re

from domain.skill_labels import LOCAL_SKILLS

SKILL_SYNONYMS: dict[str, str] = {
    'python': r'\bпитон\w{0,2}\b|\bпайтон\w{0,2}\b',
    'javascript': r'(?<![.\w])js\b|\bджава\s?скрипт\w{0,2}\b',
    'typescript': r'(?<![.\w])ts\b|\bтайпскрипт\w{0,2}\b',
    'java': r'\bджав[аеуы]\b(?!\s*скрипт)',
    'go': r'\bголанг\w{0,2}\b',
    'kotlin': r'\bкотлин\w{0,2}\b',
    'swift': r'\bсвифт\w{0,2}\b',
    'c#': r'\b(?:си|с)\s?шарп\b|(?<!\w)с#',  # the Cyrillic letter
    'c++': r'(?<!\w)с\+\+',
    'sql': r'\b(?:скл|эскюэль|сиквел)\b',
    'postgresql': r'\bпостгрес\w{0,2}\b',
    'mongodb': r'\bмонго\b',
    'docker': r'\bдокер\w{0,2}\b',
    'kubernetes': r'\bкубернетес\w{0,2}\b|\bкубер\b',
    'linux': r'\bлинукс\w{0,2}\b',
    'git': r'\bгит(?:хаб|лаб)?\b',
    'excel': r'\b(?:эксель|экселе|экселем|экселя|ексель)\b',
    'powerbi': r'\b(?:пауэр|павер)\s?би(?:ай)?\b',
    'tableau': r'\bтабло\b',
    'figma': r'\bфигм[аеуы]\b',
    'adobe photoshop': r'\bфотошоп\w{0,2}\b',
    'react.js': r'\bреакт\b',
    'django': r'\bджанго\b',
    'machine learning': r'\bмашинн\w+\s+обучени\w+',
    'statistics': r'\bстатистик[аеиу]\b',
    'jira': r'\bджир[аеуы]\b',
    '1c': r'(?<!\w)1[сc](?!\w)',
    'postman': r'\bпостман\w{0,2}\b',
    'kafka': r'\bкафк[аеуи]\b',
    'redis': r'\bредис\b',
    'android': r'\bандроид\w{0,2}\b',
    'angular.js': r'\bангуляр\w{0,2}\b',
    'vue.js': r'\bвью\s?(?:джс|js)\b',
    'clickhouse': r'\bкликхаус\w{0,2}\b',
    'datalens': r'\bдаталенс\w{0,2}\b',
    'adobe illustrator': r'\bиллюстратор(?:е)?\b',
}
# A whole answer in the skill field, where it can mean only this; inside a text these words say too little.
FIELD_SYNONYMS: dict[str, str | tuple[str, ...]] = {
    'ai': 'machine learning', 'ии': 'machine learning', 'искусственный интеллект': 'machine learning',
    'artificial intelligence': 'machine learning', 'нейросети': 'machine learning', 'neural networks': 'deep learning',
    'нейронные сети': 'deep learning', 'keras': 'tensorflow', 'xgboost': 'machine learning', 'lightgbm': 'machine learning',
    'catboost': 'machine learning', 'bi': 'powerbi', 'rest': 'rest api', 'swiftui': 'swift', 'uikit': 'swift', 'ef core': 'entity framework',
    # A whole field named instead of its tools: the skill most of its vacancies share.
    **dict.fromkeys(('тестирование', 'тестирование по', 'тестировщик', 'qa', 'testing', 'software testing', 'тестілеу'), 'manual testing'),
    **dict.fromkeys(('компьютерные сети', 'networks', 'computer networks', 'сетевое администрирование', 'компьютерлік желілер'), 'networking'),
    **dict.fromkeys(('базы данных', 'база данных', 'бд', 'databases', 'субд', 'дерекқор', 'дерекқорлар', 'деректер базасы'), 'sql'),
    **dict.fromkeys(('верстка', 'вёрстка', 'верстка сайтов', 'вёрстка сайтов', 'html верстка'), ('html', 'css')),
    **dict.fromkeys(('frontend', 'front-end', 'фронтенд', 'веб-разработка', 'web development'), ('html', 'css', 'javascript')),
    **dict.fromkeys(('ui/ux', 'ux/ui', 'ui', 'ux', 'ui/ux дизайн', 'ux/ui дизайн', 'ui/ux design', 'веб-дизайн', 'веб дизайн', 'web design'), 'prototyping'),
    **dict.fromkeys(('графический дизайн', 'graphic design', 'графикалық дизайн'), ('adobe photoshop', 'adobe illustrator')),
    **dict.fromkeys(('бизнес-анализ', 'бизнес анализ', 'системный анализ', 'business analysis', 'бизнес-талдау'), 'requirements'),
    **dict.fromkeys(('анализ данных', 'аналитика данных', 'data analysis', 'data analytics', 'деректерді талдау'), 'sql'),
    **dict.fromkeys(('управление проектами', 'project management', 'жобаларды басқару'), 'agile'),
    **dict.fromkeys(('системное администрирование', 'администрирование windows', 'system administration', 'windows', 'жүйелік әкімшілендіру'),
                    'windows server'),
    **dict.fromkeys(('техподдержка', 'техническая поддержка', 'helpdesk', 'help desk', 'technical support', 'техникалық қолдау'), 'itil'),
    **dict.fromkeys(('информационная безопасность', 'кибербезопасность', 'information security', 'cybersecurity', 'ақпараттық қауіпсіздік'),
                    'vulnerability management'),
    'devops': 'ci/cd', 'девопс': 'ci/cd', 'а/б тестирование': 'a/b testing', 'а/б тесты': 'a/b testing', 'junit': 'java', 'express': 'node.js',
    'express.js': 'node.js', 'transformers': 'nlp', 'android studio': 'android', 'xcode': 'ios', 'tilda': 'prototyping', 'тильда': 'prototyping',
    **{name.lower(): skill for names in LOCAL_SKILLS.values() for skill, name in names.items()},  # as the site writes them
}
_PATTERNS = {skill: re.compile(pattern, re.IGNORECASE) for skill, pattern in SKILL_SYNONYMS.items()}


# "Без опыта в SQL", "хочу изучить Python": a wish or its absence is not a skill. In a list such an entry is named as not counted.
NOT_KNOWN = re.compile(r"\b(?:не\s+(?:знаю|умею|владею|работала?)|(?:без|нет)\s+опыта|опыта\s[^,;]{1,40}\sнет\b"
                       r"|(?:хочу|планирую|собираюсь|начинаю|мечтаю)\s+(?:(?:из|вы|на)?уч|осво)\w+|(?:don'?t|do\s+not)\s+know|no\s+experience"
                       r"|(?:want|plan|going|like)\s+to\s+learn|білмеймін|тәжірибем\s+жоқ|үйренгім\s+келеді)", re.IGNORECASE)


def synonym_skills(text: str) -> set[str]:
    """Canonical names of the skills `text` spells in one of the ways above."""
    whole = FIELD_SYNONYMS.get(' '.join(text.split()).lower())
    if whole:
        return {whole} if isinstance(whole, str) else set(whole)
    return {skill for skill, pattern in _PATTERNS.items() if pattern.search(text)}
