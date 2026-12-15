"""Map a posting to one of the seven CareerFlow professions and to canonical skills.

Professions come from the job title only: descriptions mention neighbouring roles too often.
Rules are checked in order, so the more specific roles come first.
"""
import html
import re

PROFESSION_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ('Machine Learning Engineer', (
        r'\bmachine[\s-]+learning\b', r'\bml\b', r'\bmlops\b', r'\bai\s+(?:\w+\s+)?engineer', r'\bdeep\s+learning\b',
        r'\bcomputer\s+vision\b', r'\bnlp\b', r'\bllm\b', r'машинн\w+\s+обучени', r'\bml[\s-]инженер',
    )),
    ('Data Scientist', (r'\bdata\s+scien', r'\bdata\s+science\b', r'дата[\s-]сайент', r'специалист\s+по\s+данным')),
    ('Data Engineer', (
        r'\bdata\s+engineer', r'\banalytics\s+engineer', r'\betl\b', r'\bbig\s+data\b', r'\bdata\s+platform\b',
        r'\bdwh\b', r'инженер\s+данных', r'дата[\s-]инженер',
    )),
    ('Business Analyst', (
        r'\bbusiness\s+analy', r'\bsystems?\s+analy', r'бизнес[\s-]аналитик', r'системн\w+\s+аналитик',
    )),
    ('Data Analyst', (
        r'\bdata\s+analy', r'\b(?:bi|product|reporting|marketing|financial|business\s+intelligence)\s+analy',
        r'\banalytics\s+(?:specialist|manager|lead)', r'аналитик\s+данных', r'\bbi[\s-]аналитик', r'продуктов\w+\s+аналитик',
    )),
    ('Cloud Engineer', (
        r'\bcloud\s+(?:\w+\s+)?(?:engineer|architect|developer|administrator|specialist)', r'\bdevops?\b', r"\bdevop'?s\b", r'\bdevsecops\b', r'\breliability\s+engineer', r'\bsre\b', r'\bplatform\s+engineer',
        r'\binfrastructure\s+engineer', r'\bsystems?\s+engineer', r'\bkubernetes\b', r'облачн', r'инженер\s+инфраструктур',
    )),
    ('Software Engineer', (
        r'\bsoftware\b', r'\bdeveloper\b', r'\bprogrammer\b', r'\b(?:back|front)[\s-]?end\b', r'\bfull[\s-]?stack\b',
        r'\bmobile\s+engineer', r'\b(?:ios|android|web|java|python|golang|go|\.net|php|ruby|node(?:\.js)?|react|rust|c\+\+)\s+engineer',
        r'\bqa\s+(?:automation|engineer)\b', r'\bquality\s+assurance\s+engineer', r'\bsdk\s+engineer', r'разработчик', r'программист',
    )),
)

# Titles with these words are not the IT roles CareerFlow covers, even if a rule matches.
EXCLUDED_TITLE = re.compile(
    r'\b(?:sales|account\s+executive|recruit\w*|marketing\s+manager|support\s+(?:agent|specialist)|'
    r'customer\s+success|developer\s+relations|devrel|vp|vice\s+president|director|teacher|tutor|trainer|instructor|writer|annotat\w*|ai\s+training|'
    r'продаж|менеджер\s+по\s+продажам|рекрутер)\b',
    re.IGNORECASE,
)

# Canonical skill -> patterns. Canonical names follow models/profession_profiles.json where it has them.
SKILL_PATTERNS: dict[str, tuple[str, ...]] = {
    'python': (r'\bpython\d?\b', r'\bpyspark\b'),
    'sql': (r'\bsql\b', r'\bt-sql\b', r'\bpl/sql\b', r'\bmysql\b'),
    'r': (r'\br\s+(?:programming|language|studio)\b', r'\brstudio\b', r'\btidyverse\b', r'\bggplot2?\b', r'\bdplyr\b'),
    'java': (r'\bjava\b(?!\s*script)',),
    'scala': (r'\bscala\b',),
    'go': (r'\bgolang\b', r'\bgo\s+(?:developer|engineer|language|programming)\b'),
    'javascript': (r'\bjavascript\b', r'\bes6\b'),
    'typescript': (r'\btypescript\b',),
    'c++': (r'(?<![\w+])c\+\+(?![\w+])', r'\bcpp\b'),
    'c#': (r'(?<![\w#])c#(?![\w#])', r'\.net\b', r'\bdotnet\b'),
    'php': (r'\bphp\b',),
    'ruby': (r'\bruby\b',),
    'rust': (r'\brust\b',),
    'kotlin': (r'\bkotlin\b',),
    'swift': (r'\bswift\b',),
    'vba': (r'\bvba\b',),
    'sas': (r'\bsas\b',),
    'excel': (r'\bexcel\b',),
    'tableau': (r'\btableau\b',),
    'powerbi': (r'\bpower\s*bi\b',),
    'looker': (r'\blooker\b',),
    'pandas': (r'\bpandas\b',),
    'numpy': (r'\bnumpy\b',),
    'scikit-learn': (r'\bscikit[-\s]?learn\b', r'\bsklearn\b'),
    'tensorflow': (r'\btensorflow\b',),
    'pytorch': (r'\bpytorch\b',),
    'spark': (r'\bspark\b', r'\bpyspark\b'),
    'airflow': (r'\bairflow\b',),
    'kafka': (r'\bkafka\b',),
    'databricks': (r'\bdatabricks\b',),
    'snowflake': (r'\bsnowflake\b',),
    'dbt': (r'\bdbt\b',),
    'hadoop': (r'\bhadoop\b',),
    'postgresql': (r'\bpostgres(?:ql)?\b',),
    'mongodb': (r'\bmongo(?:db)?\b',),
    'redis': (r'\bredis\b',),
    'elasticsearch': (r'\belasticsearch\b',),
    'cassandra': (r'\bcassandra\b',),
    'no-sql': (r'\bno-?sql\b',),
    'aws': (r'\baws\b', r'\bamazon\s+web\s+services\b'),
    'azure': (r'\bazure\b',),
    'gcp': (r'\bgcp\b', r'\bgoogle\s+cloud\b'),
    'docker': (r'\bdocker\b',),
    'kubernetes': (r'\bkubernetes\b', r'\bk8s\b'),
    'terraform': (r'\bterraform\b',),
    'ansible': (r'\bansible\b',),
    'jenkins': (r'\bjenkins\b',),
    'linux': (r'\blinux\b',),
    'git': (r'\bgit\b', r'\bgithub\b', r'\bgitlab\b'),
    'react.js': (r'\breact(?:\.js|js)?\b',),
    'angular.js': (r'\bangular(?:\.js|js)?\b',),
    'vue.js': (r'\bvue(?:\.js|js)?\b',),
    'next.js': (r'\bnext\.js\b', r'\bnextjs\b'),
    'node.js': (r'\bnode(?:\.js|js)\b',),
    'django': (r'\bdjango\b',),
    'flask': (r'\bflask\b',),
    'fastapi': (r'\bfastapi\b',),
    'spring': (r'\bspring\s+(?:boot|framework)\b',),
    'jira': (r'\bjira\b',),
    'confluence': (r'\bconfluence\b',),
    'machine learning': (r'\bmachine\s+learning\b',),
    'deep learning': (r'\bdeep\s+learning\b',),
    'llm': (r'\bllms?\b', r'\blarge\s+language\s+models?\b'),
    'statistics': (r'\bstatistics\b', r'\bstatistical\b'),
}
_COMPILED_SKILLS = {skill: re.compile('|'.join(patterns), re.IGNORECASE) for skill, patterns in SKILL_PATTERNS.items()}
_COMPILED_PROFESSIONS = tuple((name, re.compile('|'.join(rules), re.IGNORECASE)) for name, rules in PROFESSION_RULES)
_TAGS = re.compile(r'<[^>]+>')


def profession_for_title(title: str) -> str | None:
    if EXCLUDED_TITLE.search(title):
        return None
    for name, pattern in _COMPILED_PROFESSIONS:
        if pattern.search(title):
            return name
    return None


def plain_text(markup: str | None) -> str:
    return html.unescape(_TAGS.sub(' ', markup or ''))


def extract_skills(*texts: str | None) -> tuple[str, ...]:
    text = ' '.join(plain_text(part) for part in texts if part)
    return tuple(skill for skill, pattern in _COMPILED_SKILLS.items() if pattern.search(text))
