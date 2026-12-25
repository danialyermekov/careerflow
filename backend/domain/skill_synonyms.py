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
}
# A whole answer in the skill field, where it can mean only this; inside a text these words say too little.
FIELD_SYNONYMS = {
    'ai': 'machine learning', 'ии': 'machine learning', 'искусственный интеллект': 'machine learning',
    'artificial intelligence': 'machine learning', 'нейросети': 'machine learning', 'neural networks': 'deep learning',
    'нейронные сети': 'deep learning', 'keras': 'tensorflow', 'xgboost': 'machine learning', 'lightgbm': 'machine learning',
    'catboost': 'machine learning', 'bi': 'powerbi', 'rest': 'rest api',
    **{name.lower(): skill for names in LOCAL_SKILLS.values() for skill, name in names.items()},  # as the site writes them
}
_PATTERNS = {skill: re.compile(pattern, re.IGNORECASE) for skill, pattern in SKILL_SYNONYMS.items()}


def synonym_skills(text: str) -> set[str]:
    """Canonical names of the skills `text` spells in one of the ways above."""
    whole = FIELD_SYNONYMS.get(' '.join(text.split()).lower())
    if whole:
        return {whole}
    return {skill for skill, pattern in _PATTERNS.items() if pattern.search(text)}
