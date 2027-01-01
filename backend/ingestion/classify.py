"""Map a posting to a CareerFlow profession and to canonical skills.

Professions come from the job title only: descriptions mention neighbouring roles too often.
Rules are checked in order, FIRST_RULES and then PROFESSION_RULES, so the more specific roles come first; "Software Engineer" takes the
developer titles no narrower rule claims. A profession is offered to users only when enough current
vacancies carry it (see application/market_profiles.py).

Skills come from the description, split into required and nice-to-have: a line under a heading
such as "Nice to have" or "Будет плюсом", or a line that says "is a plus", only adds nice-to-have
skills. Company boilerplate ("About us", "What we offer") adds nothing, so an investor called
Spark Capital or a perk mentioning Python courses does not count.
"""
import html
import re
from datetime import date

# The first collected day under the current rules. Earlier days in the history were counted under other rules
# (nice-to-have skills as required ones, QA/QC of building sites as software testing, a job published again as a new one), so
# changes are not measured across it. It is the first collection after the merge: move it if the change is merged later.
RULES_SINCE = date(2027, 1, 2)
# The day the rules for skills last changed. Postings stored before it are read in full once more, for the skills the rules now find
# in them (ingestion.run); a change of the rules for titles needs no reading, every run sees the titles.
SKILLS_SINCE = date(2026, 12, 31)
# Every such day: the charts keep a mark on each.
RULES_CHANGES = (date(2026, 12, 19), date(2026, 12, 25), date(2026, 12, 26), date(2026, 12, 31), date(2027, 1, 1), RULES_SINCE)

# The languages of server code. C++ is not here: its postings ask for Linux and embedded work, not for web services.
_SERVER_LANGUAGE = r'(?:java|python|golang|go|\.net|c#|php|ruby|node(?:\.?js)?|rust|scala|kotlin)'


def _with_1c(role: str) -> str:
    """A title that names 1C and `role`, and no developer."""
    return rf'^(?!.*(?:программист|разработ|developer))(?=.*(?<![\w-])1[сc](?!\w)).*(?:{role})'


# Titles that name their profession plainly but would be claimed by another one's rules below. Checked first.
FIRST_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    # "ML Product Manager" and "Менеджер проектов Big Data" manage; with an analyst in the title the rules below decide.
    ('Product Manager', (r'^(?!.*(?:analyst|бизнес[\s-]?аналитик|аналитик(?!\w))).*(?:\bproduct\s+(?:manager|owner)\b|(?:прод[ау]кт|product)[\s-]менеджер|'
                         r'продуктов\w+\s+менеджер|менеджер\s+продукт|владел\w+\s+продукт)',)),
    ('Project Manager', (r'^(?!.*(?:analyst|бизнес[\s-]?аналитик|аналитик(?!\w))).*(?:\bproject\s+(?:manager|менеджер)|менеджер\s+проект|'
                         r'(?:руководител|администратор)\w*\s+(?:(?:ит|it)[\s-]+)?проект)',)),
    # Testing whether a system can be broken into is security, not QA.
    ('Security Engineer', (r'\bpenetration\s+test', r'\bred\s+team', r'\bпентестер', r'тестировани\w+\s+на\s+проникновени')),
    # 1C names the product; the profession is what the title says is done with it. Developers and consultants are below.
    ('QA Engineer', (r'\baqa\b', _with_1c(r'тестирован|тестировщик|\bqa\b|\bsdet\b'))),
    ('Business Analyst', (_with_1c(r'аналитик(?!\w)|\banalyst\b'),)),
    ('System Administrator', (_with_1c(r'администратор(?!\w)'),)),
    ('IT Support Specialist', (_with_1c(r'поддержк|\bsupport\b'),)),
    # "Frontend-разработчик с навыками UI/UX"
    ('Frontend Developer', (r'^(?!.*(?:\bqa\b|тест|\btest|full[\s-]?stack|фул+стек))\W*(?:\w+\s+)?front[\s-]?end[\s-]+(?:developer|engineer|разработчик)',)),
)

PROFESSION_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    # A title that names both is Machine Learning here; ai_or_ml decides by the skills.
    ('Machine Learning Engineer', (
        r'\bmachine[\s-]+learning\b', r'\bml\b', r'\bmlops\b', r'\bdeep\s+learning\b', r'\bcomputer\s+vision\b', r'\bnlp\b', r'машинн\w+\s+обучени',
        r'\bml[\s-]инженер', r'компьютерн\w+\s+зрени', r'\bcv[\s-](?:engineer|инженер)',
    )),
    ('AI Engineer', (
        r'\bai\s+(?:\w+\s+)?engineer', r'\bllm\b', r'\bgenai\b', r'\bgenerative\s+ai\b', r'\bprompt\s+engineer',
        r'\bai\s+(?:\w+\s+)?(?:developer|specialist|architect)', r'\bai[\s-]разработчик', r'\bai[\s-]инженер', r'инженер\s+(?:\w+\s+){0,2}ai\b',
        r'\bai[\s-]интегратор', r'специалист\w*\s+по\s+ии\b',
        r'^(?!.*(?<!\w)1[сc](?!\w))(?!.*(?:full|фул)).*(?<!\w)(?:ии|ai)[\s-]*(?:инженер|разработчик|специалист|архитектор|автоматизатор)',
        r'инженер\w*\s+(?:по\s+)?ии(?!\w)',
        r'^(?!.*(?:аналитик|поддержк|программист)).*(?:специалист|инженер|менеджер|руководител)\w*\s+(?:по\s+)?внедрени\w+\s+(?:ии|ai)(?!\w)',
        r'^(?!.*(?<!\w)1[сc](?!\w)).*(?:специалист|инженер|разработчик|эксперт|внедрени)\w*\s+(?:в\s+области\s+|по\s+(?:внедрению\s+)?)?искусственн\w+\s+интеллект',
        r'(?:промпт|prompt)[\s-]*инженер',
    )),
    ('Data Scientist', (r'\bdata\s+scien', r'\bdata\s+science\b', r'дата[\s-]сайент', r'специалист\s+по\s+данным', r'\bapplied\s+scientist')),
    ('Data Engineer', (
        r'\bdata\s+engineer', r'\banalytics\s+engineer', r'\betl\b', r'\bbig\s+data\b', r'\bdata\s+platform\b',
        r'\bdwh\b', r'\bdata\s+architect', r'\bdata\s+governance', r'\bdata\s+steward', r'инженер\s+данных', r'дата[\s-]инженер', r'\bdataops\s+(?:engineer|инженер)', r'^(?!.*devops).*(?:engineer|инженер)\s+hadoop\b',
    )),
    # A title that names a business analyst too stays with them, and so does an analyst of 1C (FIRST_RULES).
    ('System Analyst', (r'^(?!.*(?:бизнес|business)).*(?:системн\w*[\s-]+(?:\w+[\s-]+)?аналитик|\bsystems?[\s-]+analyst)',)),
    ('Business Analyst', (
        r'\bbusiness\s+analy', r'\bsystems?\s+analy', r'\bbusiness\s+process\s+analy', r'\bfunctional\s+analy',
        r'\banalista\s+funcional', r'бизнес[\s-]аналитик', r'системн\w+[\s-]+(?:\w+[\s-]+)?аналитик', r'аналитик\w*\s+(?:по\s+)?информационн\w+\s+систем', r'процессн\w+\s+аналитик',
        r'^(?!.*разработчик).*аналитик\w*\s+(?:бизнес[\s-]?процесс|(?:(?:ит|it)[\s-]*)?систем|(?:crm|erp|sap|ит|it)(?!\w))', r'(?<!\w)(?:ит|it)[\s-]аналитик',
    )),
    ('Data Analyst', (
        r'\bdata\s+analy', r'\b(?:bi|product|reporting|marketing|business\s+intelligence)\s+analy',
        r'\banalytics\s+(?:specialist|manager|lead)', r'аналитик\s+данных', r'\bbi[\s-]аналитик', r'продуктов\w+\s+аналитик',
        r'\bdata[\s-]?analyst', r'\bdata[\s-]аналитик', r'анализ\w*\s+данных', r'речев\w+\s+аналитик',
        r'дата[\s-]аналитик', r'аналитик\w*\s+(?:по\s+)?(?:(?:power\s*)?bi|sql)(?!\w)', r'(?<!\w)(?:power\s*bi|sql|web|веб)[\s-]*аналитик(?!\w)', r'\bweb\s+analyst',
        # Whoever builds reports: SQL and Power BI, not software.
        r'(?<!\w)bi[\s-]*(?:разработчик|developer|инженер|engineer)', r'разработчик\w*\s+(?:систем\s+)?(?:power\s*)?bi(?!\w)',
        r'аналитик\w*\s+(?:(?:управленческ\w+\s+)?отч[её]тност|хранилищ)',
    )),
    ('Product Manager', (
        r'\bproduct\s+(?:manager|owner|lead|director|management)\b', r'\bhead\s+of\s+product', r'продакт[\s-]менеджер',
        r'продуктов\w+\s+менеджер', r'менеджер\s+(?:по\s+)?продукт', r'владел\w+\s+продукт', r'продакт[\s-]*(?:оунер|овнер)',
        r'^\W*продакт\W*$',
    )),
    ('Project Manager', (
        r'\bproject\s+(?:manager|lead|coordinator)', r'\bprogram(?:me)?\s+manager', r'\bdelivery\s+(?:manager|lead)',
        r'\bscrum\s+master', r'\bagile\s+coach', r'\bpmo\b', r'проджект', r'менеджер\s+проект', r'руководител\w+\s+(?:(?:ит|it)[\s-]+)?проект', r'скрам',
        r'(?:администратор|координатор)\w*\s+(?:[\w-]+\s+){0,2}проект', r'\bproject\s+administrator',
        r'менеджер\s+по\s+проектам', r'проектн\w+\s+менеджер', r'менеджер\w*\s+(?:ит|it|цифров\w+)[\s-]*проект', r'руководител\w+\s+цифров\w+\s+проект',
    )),
    ('UI/UX Designer', (
        r'\bui\s*/\s*ux\b', r'\bux\b', r'\bux\s*/\s*ui\b',
        r'\b(?:product|web|interaction|visual|ui|digital)\s+designer',
        r'(?:ui|ux|веб|web|продуктов\w+)[\s-]дизайнер', r'дизайнер\w*\s+(?:интерфейс|мобильн\w+\s+приложени|сайт|веб|web)', r'\bproduct\s+design\b',
    )),
    ('QA Engineer', (
        r'^\W*qa\b', r'\bqa\s+(?:\w+\s+)?(?:engineer|analyst|lead|tester|specialist|automation|manager|architect|trainee|intern(?:ship)?|стаж[её]р)',
        r'\bquality\s+assurance\s+(?:engineer|analyst|specialist|lead|tester|trainee|intern(?:ship)?|automation|manager)',
        r'\btest\s+automation', r'\bautomation\s+(?:test|qa)', r'\btest(?:er|ing)?\s+engineer',
        r'\btester\b', r'\bsdet\b', r'\bengineer\s+in\s+test\b', r'\b(?:manual|auto)\s*qa\b', r'тестировщик', r'qa[\s-]инженер',
        r'инженер\s+по\s+(?:\w+\s+)?тестированию', r'специалист\w*\s+по\s+тестировани', r'стаж[её]р\s+(?:по\s+)?тестировани',
        r'команд\w+\s+тестирования', r'\btest\s*ops\b',
        r'автотест', r'автоматизатор\w*\s+(?:по\s+)?тест', r'(?<!\w)тест[\s-]*(?:инженер|аналитик|дизайнер|лид|менеджер)', r'\btest\s+(?:lead|manager|analyst|designer)\b',
        r'\b(?:lead|senior|middle|junior|head\s+of)\s+qa\b', r'руководител\w+\s+(?:отдел|групп|команд)\w*\s+тестирован', r'качеств\w*\s+(?:(?-i:ПО)(?!\w)|программн)',
        # "Инженер по автоматизации тестирования", "Инженер нагрузочного тестирования", "Начальник отдела тестирования", but not of hardware.
        r'^(?!.*(?:электронн|оборудовани|желез|материал|издели|языков|персонал)).*(?:инженер|специалист|аналитик|эксперт|стаж[её]р|руководител|начальник)\w*\s+(?:\w+[\s.-]+){0,3}тестировани',
        r'^\W*(?:нагрузочн|ручн|функциональн|автоматизированн)\w+\s+тестировани', r'(?:инженер|специалист|аналитик|стаж[её]р|тестировани)\w*[\s/(-]+qa\b(?!\s*/\s*qc\b)',
    )),
    ('Mobile Developer', (
        r'\b(?:android|ios|mobile|flutter|react\s+native)\b.*\b(?:developer|engineer|architect|programmer|lead|trainee|intern(?:ship)?|разработчик|программист|стаж[её]р)\b',
        r'\b(?:developer|engineer)\b.*\b(?:android|ios|flutter)\b', r'\b(?:android|ios)\b', r'мобильн\w+\s+разработ', r'разработчик\s+мобильн', r'\b(?:android|ios|flutter)[\s-]разработчик',
    )),
    ('Frontend Developer', tuple(r'^(?!.*(?:full[\s-]?stack|фул+стек)).*(?:' + rule + ')' for rule in (
        r'\bfront[\s-]?end\b',
        r'\b(?:react|vue|angular|javascript|typescript|ui)\s+(?:developer|engineer|trainee|intern(?:ship)?|разработчик|программист|стаж[её]р)',
        r'\b(?:react|vue|angular|javascript|typescript)[\s-](?:разработчик|программист)',
        r'(?:разработчик|программист)\s+(?:react|vue|angular|javascript|typescript)\b',
        r'(?<!\.)\bjs\s+(?:trainee|intern(?:ship)?|разработчик|программист|стаж[её]р)',
        r'фронтенд', r'верстальщик',
        # A grade or a lead's title beside the library and no role word: "Senior React", "Vue.js Middle", "React Team Lead".
        r'\b(?:junior|middle|senior|lead|тимлид|техлид)\+?\s+(?:react|vue|angular)(?:\.?js)?\b(?!\s*native)', r'\b(?:react|vue|angular)(?:\.?js)?\s+(?:junior|middle|senior|lead|(?:team|tech)[\s-]*lead|тимлид)\b',
        r'^\W*(?:react|vue|angular)(?:\.?js)?\W*$',
    ))),
    ('Full-stack Developer', (r'\bfull[\s-]?stack\b', r'фул+стек')),
    ('Backend Developer', (
        r'\bback[\s-]?end\b',
        # `(?<![\w.])` rather than `\b`: there is no word boundary before the dot of ".NET".
        r'(?<![\w.])' + _SERVER_LANGUAGE + r'[\s-]+(?:(?:sustaining|backend)\s+)?'
        r'(?:developer|engineer|trainee|intern(?:ship)?|разработчик|программист|инженер|стаж[её]р)(?!\w)',
        # The other word order: "Разработчик Java", "Программист-разработчик (Python)".
        r'(?:разработчик|программист)\w*\s*(?:на\s+)?[(/]?\s*' + _SERVER_LANGUAGE + r'(?![\w-])',
        r'б[эе]к[\s-]?[эе]нд',
        # A grade and a server language with no role word: "Strong Middle Golang", "Senior .NET".
        r'\b(?:junior|middle|senior|lead|strong\s+(?:junior|middle))\s+(?:java|python|golang|go|\.net|c#|php)(?![\w-])(?!\s*(?:script|android|mobile))',
        # The language first, or a lead beside it: "Python Middle", "Java Team Lead", "Тимлид PHP", "Tech Lead (Go)".
        r'(?<![\w.])' + _SERVER_LANGUAGE + r'[\s-]+(?:junior|middle|senior|lead|(?:team|tech)[\s-]*lead|тимлид|техлид)(?!\w)',
        r'(?:\b(?:team|tech)[\s-]*lead|тимлид|техлид)\s*[(/|,-]?\s*' + _SERVER_LANGUAGE + r'(?![\w-])',
        r'^\W*(?:java|python|golang|\.net|c#|php)\W*$',
        # Bitrix is a site engine in PHP; "1С-Битрикс" is not the 1C platform.
        r'(?:разработчик|программист|developer)\w*.*(?:битрикс|bitrix)', r'(?:битрикс|bitrix)(?:\s?24)?\W*(?:разработчик|программист|developer)',
    )),
    ('1C Developer', (r'(?<![\w-])1[сc](?!\w)(?!\W{0,3}(?:битрикс|bitrix))',)),
    ('Cloud Engineer', (
        r'\bcloud\s+(?:\w+\s+)?(?:engineer|architect|developer|administrator|specialist)', r'\bdevops?\b', r"\bdevop'?s\b", r'\bdevsecops\b',
        r'\breliability\s+engineer', r'\bsre\b', r'\bplatform\s+engineer', r'\binfrastructure\s+engineer', r'\bkubernetes\b',
        r'облачн', r'инженер\s+инфраструктур', r'\b(?:release|build)\s+engineer', r'релиз[\s-]*инженер', r'инженер\w*\s+ci\b',
    )),
    ('Security Engineer', (
        r'\bsecurity\b', r'\bcyber', r'\binfosec\b', r'\bsoc\b', r'\bpentest', r'\bpenetration', r'\bappsec\b', r'\biam\b',
        # Information security only: fire, industrial, transport or economic safety titles say just "безопасность".
        r'(?:информационн\w*|кибер\w*|компьютерн\w*|сетев\w*|прикладн\w*|цифров\w*)\s+безопасност',
        r'(?<!\w)(?:ит|it)[-\s]безопасност', r'безопасност\w*\s+(?:информаци|приложени|сет|данных|ит(?!\w))',
        r'защит\w*\s+(?:информаци|(?:персональн\w+\s+)?данных)', r'безопасн\w+\s+разработ', r'управлени\w+\s+уязвимост', r'кибер', r'\bиб\b', r'пентест', r'\bddos\b',
        r'^(?!.*(?:поддержк|разработчик|программист|системн\w+\s+администратор)).*(?<!\w)(?:сзи|скзи|пдн|dlp|siem)(?!\w)', r'\bthreat\s+(?:intelligence|hunt)', r'\bmalware\b', r'вирусн\w+\s+аналитик', r'\breverse\s+engineer(?!ing\b.*(?:mechanic|cad))',
    )),
    ('System Administrator', (
        r'\bsys\s*admin', r'\bsystems?\s+administrator', r'\bdatabase\s+(?:administrator|engineer)', r'\bdba\b',
        r'\bnetwork\s+(?:engineer|administrator)', r'\bsystems?\s+engineer', r'\badministrator\b',
        r'системн\w+\s+администратор', r'администратор', r'сетев\w+\s+инженер', r'системн\w+\s+инженер', r'\bsysops\b',
        r'инженер\s+(?:по\s+)?сет(?:ям|ев\w+)', r'системн\w+\s+администрирован', r'инженер[\s-]+системотехник',
        r'(?:инженер|engineer)\b.*\bцод\b', r'\bцод\b.*(?:инженер|engineer)', r'инженер\s+ibm\b',
        r'инженер\s+(?:по\s+)?(?:эксплуатации|обслуживанию)\s+(?:it|ит|сервер|сетев)',
        r'инженер\s+виртуализаци', r'администрировани\w+\s+баз\w*\s+данных', r'\bdatabase\s+specialist', r'ит[\s-]инфраструктур',
        r'сисадмин', r'системн\w+\s+админ', r'администрировани\w+\s+(?:\w+\s+)?(?:сет[иье]|сервер)', r'инженер\w*\s+(?:компьютерн\w+|ip)[\s-]+сет', r'\bnetops\b', r'сетевик(?!\w)', r'(?<!embedded\s)(?<!\w)(?:linux|windows|vmware|cisco)[\s-]*(?:инженер|engineer|специалист)',
        r'(?:инженер|специалист)\w*\s+(?:по\s+)?(?:linux|windows|vmware|cisco|схд|сетей|серверам|voip|телефонии|вкс|виртуализации)(?!\w)', r'^(?!.*поддержк).*\bnoc\b',
    )),
    ('IT Support Specialist', (
        r'\b(?:it|technical|desktop|application|service\s*desk|help\s*desk|cloud|software|l[123])\s+support\b', r'\bhelp\s*desk\b',
        r'\bservice\s+desk\b', r'\bsupport\s+engineer\b', r'\bit\s+specialist\b', r'техническ\w+\s+поддержк',
        # "Специалист (службы|отдела|по) поддержки", but not customer service ("поддержки клиентов").
        r'специалист\w*\s+(?:\w+\s+){0,2}поддержк\w*(?!\w)(?!\s+клиент)', r'менеджер\s+поддержк',
        r'внедрени\w+\s+(?:it|ит)[\s-]*продукт', r'специалист\w*\s+(?:по\s+)?внедрени\w+\s+(?:it|ит|по|систем|crm|erp)',
        r'инженер\s+(?:по\s+)?внедрени\w+\s+(?:it|ит|по|систем|сетев)',
        r'сервисн\w+\s+инженер(?!\s+(?:по\s+)?(?:кондиционер|холодильн|авто|газ|котельн|лифт|медицин|стоматолог))',
        r'\bit[\s-]specialist\b', r'\b(?:it|ит)[\s-][сc]пециалист', r'специалист\s+it\b', r'саппорт', r'техническ\w+\s+специалист', r'техподдержк', r'инженер\w*\s+(?:\w+\s+линии\s+)?поддержки(?!\s+клиент)',
        r'компьютерн\w+\s+мастер', r'(?<!\w)(?:it|ит)[\s-](?:инженер|техник)', r'\bit\s+engineer', r'инженер\s+сопровождени',
        r'инженер\w*\s+(?:it|ит|пк)(?!\w)', r'эникей', r'техник\w*\s+(?:пк|пэвм|по\s+(?:ремонту|обслуживанию)\s+(?:пк|компьютер))(?!\w)',
        r'специалист\w*\s+(?:по\s+)?сопровождени\w+\s+(?:и\s+\w+\s+)?(?:it|ит|по|информационн\w+\s+систем|crm|erp|1[сc]\W{0,3}битрикс\w*)(?!\w)',
    )),
    ('Solutions Architect', (
        r'\bsolutions?\s+(?:architect|engineer|consultant)', r'\b(?:software|enterprise|technical|system|integration|it|principal)\s+architect',
        r'\barchitect\b', r'\bpre[\s-]?sales?\s+(?:engineer|инженер)',
        # A bare "архитектор" is a building or city architect as often as not (Russia's job portal lists hundreds).
        r'архитектор\w*\s+(?:ит|it|ip|решени|систем|данных|(?-i:ПО)(?!\w)|по\s+(?:интеграц|данн|решени|облак|ит(?!\w))|программ|приложени|1с|1c|облач|корпоратив|предприят|'
        r'инфраструктур|сет|безопасност|bi|dwh|хранилищ|интеграц|enterprise|solution|software|data|cloud|бизнес-?систем)',
        r'(?:ит|it|solutions?|data|enterprise|software|cloud|системн\w*|сетев\w*|облачн\w*|корпоративн\w*|программн\w*|'
        r'технич\w*|технологич\w*|бизнес|интеграцион\w*)[\s-]+архитектор',
    )),
    ('Embedded Engineer', (
        r'\bembedded\b', r'встраиваем', r'встроенн\w+\s+(?:систем|по(?!\w)|программ)', r'микроконтроллер', r'\bfirmware\b', r'прошивк',
        r'\bfpga\b', r'(?<!\w)плис(?!\w)', r'микропроцессор', r'\bstm32\b', r'\brtos\b',
    )),
    ('Software Engineer', (
        r'(?<!\w)[cс]\+\+',
        r'\bsoftware\b', r'\bdeveloper\b', r'\bprogrammer\b', r'\bmobile\s+engineer', r'\bsdk\s+engineer', r'\bintegration\s+engineer',
        r'\bdesarrollador', r'разработчик', r'программист', r'встраиваем\w+\s+систем', r'\bembedded\s+(?:linux|software|systems?|engineer)',
        r'\brpa[\s-]+(?:разработчик|инженер|специалист|developer|engineer)', r'(?:разработчик|инженер|специалист)\s+rpa\b',
        r'роботизаци\w*\s+(?:бизнес[\s-]процесс|процесс)',
        r'^\W*(?:(?:senior|middle|junior|lead)\s+)?unity\b(?!\s+catalog)', r'вайб[\s-]*код', r'\bvibe[\s-]*cod', r'\babap\b', r'(?:инженер|engineer)\w*\s+(?:\w+\s+)?(?:fpga|плис)(?!\w)', r'\bfpga[\s-]+(?:engineer|инженер|designer)',
        r'инженер\w*\s+(?:по\s+разработке\s+)?(?:(?-i:ПО)(?!\w)|программн\w+\s+обеспечени)', r'инженер\w*\s+встроенн\w+\s+систем', r'(?:инженер|специалист)\w*\s+(?:по\s+)?интеграци',
        # Whoever leads a team of developers still builds software; heads of departments and CTOs are not counted.
        r'(?:руководител|лидер|тимлид)\w*\s+(?:групп|команд)\w*\s+разработ', r'^\W*(?:tech[\s-]*lead|техлид|технический\s+лидер)\W*$',
    )),
)

# Titles with these words are not the IT roles CareerFlow covers, even if a rule matches.
EXCLUDED_TITLE = re.compile(
    r'\b(?:sales|account\s+executive|recruit\w*|marketing\s+manager|customer\s+support|support\s+agent|'
    r'customer\s+success(?!\s*/\s*(?:support|qa|it))|business\s+developer|developer\s+relations|devrel|vp|vice\s+president|director|teacher|tutor|trainer|instructor|writer|annotat\w*|ai\s+training|'
    r'продаж|менеджер\s+по\s+продажам|рекрутер|строитель\w*|интерьер\w*|мебел\w*|флорист\w*)\b',
    re.IGNORECASE,
)

# The same for words that need more than a word boundary. Machine-tool programmers and radio or chip engineers write
# "программист" and "разработчик" too; so do teachers of 1C and shop administrators.
NOT_IT_TITLE = re.compile('|'.join((
    r'(?<!\w)чпу(?!\w)', r'станк\w+\s+с\s+пу(?!\w)', r'технолог[\s-]+(?:программист|разработчик)', r'(?<!\w)с?вч(?!\w)', r'антенн', r'фотонн', r'релейн\w+\s+защит',
    r'микроэлектромеханическ', r'разработчик\w*\s+(?:рэа|электрон\w+)(?!\w)', r'разработчик\s+микросхем', r'(?:дизайнер|коллекци\w+\s+\w*)одежд',
    r'(?<!\w)(?:доцент|преподавател|педагог|учител|бухгалтер(?!и|ск)|уч[её]тчик)', r'^\W*экономист', r'(?<!\w)оператор\w*\s+1[сc](?!\w)',
    r'developer\s+advocate', r'\brater\b', r'subject\s+matter\s+expert', r'quality\s+control\s+specialist',
    r'техническ\w+\s+писател', r'дессинатор',
    # Whoever rates or checks what a model writes ("AI Evaluation Specialist", "Generative AI Content Reviewer") does not build it.
    r'\bai\s+(?:evaluation|language|content)\s+(?:specialist|reviewer|evaluator|editor)', r'\bcontent\s+reviewer',
    # QA/QC of a building site or a plant, and quality assurance in insurance, are not software testing.
    r'^(?=.*(?<!\w)qa\s*[/&-]?\s*qc(?!\w)).*(?:electric|mechanic|civil|\bcsa\b|weld|\bndt\b|piping|construction|coating|instrumentation|'
    r'электрик|электромонтаж|механик|механическ|сварк|сварочн|строительн|монтаж|неразрушающ)', r'quality\s+assurance\b.*underwriting',
    r'верстальщик\w*\s+(?:книг|журнал|газет|карточ)', r'^(?!.*(?:веб|web|ui|ux|html)).*(?:дизайнер[\s-]+верстальщик|верстальщик[\s-]+дизайнер)',
    r'^(?!.*(?:системн|сетев|сервер|(?<!\w)(?:it|ит)(?!\w))).*администратор.*(?:магазин|клуб|салон|отел(?:ь|я)|помощник\s+руководител)',
    r'(?:техническ\w+|сервисн\w+|поддержк\w*)\s.*(?:насосн|вентиляц|лазер|дилинг|торгов\w+\s+зал)',
    r'^(?!.*системн\w+\s+администратор).*клиентск\w+\s+поддержк', r'(?<!техническ\w\w\s)поддержк\w*\s+(?:продавц|партн[её]р|предпринимател)',
)), re.IGNORECASE)

# Canonical skill -> patterns. Canonical names follow models/profession_profiles.json where it has them.
SKILL_PATTERNS: dict[str, tuple[str, ...]] = {
    'python': (r'\bpython\d?\b', r'\bpyspark\b', r'\bпитон(?:а|е|ом)?\b'),
    # Not the attack ("SQL Injection") and not "No SQL".
    'sql': (r'(?<!\bno[\s-])\bsql\b(?![\s-]*(?:injection|инъекц))', r'\bt-sql\b', r'\bpl/sql\b', r'\bmysql\b', r'\bmssql\b', r'\bmariadb\b', r'\bpl/pgsql\b'),
    'r': (r'(?-i:(?<![\w&-])R(?![\w&\'-])(?!\s+(?!(?:or|and|for|with)\b)[a-z]))', r'\br\s+(?:programming|language|studio)\b', r'\brstudio\b', r'\btidyverse\b', r'\bggplot2?\b', r'\bdplyr\b'),
    'java': (r'\bjava\b(?!\s*script)', r'\bjava\s?(?:ee|se)\b'),
    'scala': (r'\bscala\b',),
    # "Go" and "C" are only trusted capitalised and outside a phrase ("Go beyond", "C-level", "Objective-C").
    'go': (r'\bgolang\b', r'\bgo\s+(?:developer|engineer|language|programming)\b', r'(?-i:(?<![\w-])Go(?![\w-])(?!\s+(?!(?:or|and)\b)[a-z]))', r'(?-i:\bна\s+GO\b)'),
    'c': (r'(?-i:(?<![\w+#/.-])C(?![\w+#/.-])(?!\s+(?!(?:or|and)\b)[a-z]))', r'\bansi\s+c\b', r'\bembedded\s+c\b'),
    # "Java Script" only capitalised: "java, script" and "java script" are two words about Java. "JS" only in capitals.
    'javascript': (r'\bjavascript\b', r'\bes6\b', r'(?-i:\bJava Script\b)', r'(?-i:(?<![\w.])JS(?!\w))'),
    'typescript': (r'\btypescript\b', r'(?-i:\bJS\s*/\s*TS\b|\bTS\s*/\s*JS\b)'),
    # The Cyrillic letter looks the same and is typed as often in Russian postings.
    'c++': (r'(?<![\w+])[cс]\+\+(?![\w+])', r'\bcpp\b'),
    'c#': (r'(?<![\w#])[cс]#(?![\w#])', r'\.net\b', r'\bdotnet\b', r'\bcsharp\b'),
    'php': (r'\bphp\b(?!\s*\d{1,3}[,\s]\d{3})',),  # "PHP 30,000" is pesos
    'ruby': (r'\bruby\b',),
    'rust': (r'\brust\b',),
    'dart': (r'\bdart\b',),
    'bash': (r'\bbash\b', r'\bshell\s+script', r'\bpowershell\b'),
    'kotlin': (r'\bkotlin\b',),
    'swift': (r'(?-i:\bSwift(?:UI)?\b)(?!\s+(?:action|response|payment|transfer|code|network))', r'(?-i:\bUIKit\b)'),
    'vba': (r'\bvba\b',),
    'sas': (r'\bsas\b',),
    'excel': (r'\bexcel\b', r'\bэксел[ьяею]\w?\b', r'\bpower\s+query\b'),
    'tableau': (r'\btableau\b',),
    'powerbi': (r'\bpower[\s-]*bi\b', r'(?-i:\bDAX\b)'),
    'looker': (r'\blooker\b',),
    'pandas': (r'\bpandas\b',),
    'numpy': (r'\bnumpy\b',),
    'scikit-learn': (r'\bscikit[-\s]?learn\b', r'\bsklearn\b'),
    'tensorflow': (r'\btensorflow\b',),
    'pytorch': (r'\bpytorch\b',),
    'spark': (r'\b(?:apache\s+)?spark\b(?!\s+capital)', r'\bpyspark\b'),
    'etl': (r'\betl\b', r'(?-i:\bELT\b)', r'\bdata\s+pipelines?\b'),
    'data modeling': (r'\bdata\s+modell?ing\b', r'\bdimensional\s+model', r'\bstar\s+schemas?\b', r'\bsnowflake\s+schemas?\b', r'\bdata\s+vault\b', r'моделировани\w+\s+данных',
                      r'(?:проектировани|разработк|построени)\w*\s+(?:\w+\s+){0,2}модел\w+\s+данных', r'схем\w*\s+[«"]?(?:зв[её]зд|снежинк)'),
    'bigquery': (r'\bbigquery\b',),
    'clickhouse': (r'\bclickhouse\b',),
    'rabbitmq': (r'\brabbitmq\b',),
    'mlops': (r'\bmlops\b', r'\bmlflow\b', r'\bkubeflow\b'),
    'nlp': (r'\bnlp\b', r'\bnatural\s+language\s+processing\b', r'обработк\w+\s+естественн\w+\s+язык'),
    'computer vision': (r'\bcomputer\s+vision\b', r'\bopencv\b', r'компьютерн\w+\s+зрени'),
    'rag': (r'\brag\b', r'\bretrieval[-\s]augmented\b'),
    'a/b testing': (r'\ba/?b[\s-]*test', r'(?-i:(?<!\w)(?:[AА]/[BБВ]|AB|АБ))[\s-]*(?:тест|эксперимент)', r'\bexperimentation\s+platform'),
    'airflow': (r'\bairflow\b',),
    'kafka': (r'\bkafka\b',),
    'databricks': (r'\bdatabricks\b',),
    # The product, not the model of tables ("star/snowflake schema").
    'snowflake': (r'(?<!\bstar/)(?<!\bstar\s/\s)\bsnowflake\b(?!\s+(?:schema|model|dimension))(?!\s*(?:/|and|or|&)\s*star\b)',),
    'dbt': (r'\bdbt\b',),
    'hadoop': (r'\bhadoop\b', r'\bhdfs\b', r'(?-i:\bHive\b)'),
    'postgresql': (r'\bpostgres(?:ql)?\b', r'\bpostgre(?:\s+sql)?\b', r'\bpl/pgsql\b'),
    # The database, not the company (Oracle Cloud, Oracle as an employer).
    'oracle': (r'\boracle\s+(?:db|database|sql|dwh|\d+[a-z]?)\b', r'\bpl/sql\b', r'\bplsql\b', r'субд\W{1,3}oracle\b',
               # listed with other databases: "PostgreSQL / Oracle", "MS SQL Server, PostgreSQL, Oracle"
               r'(?:postgres(?:ql)?|mysql|ms\s*sql|mssql|sql\s+server)\s*(?:[,/]|или|or|и|and)\s*oracle\b(?!\s+(?:linux|cloud))',
               # an item of its own in a list ("Kafka, Oracle, Redis")
               r'(?:^|[,;•]\s*)oracle\s*(?=[,;•]|$)',
               r'(?:знани\w*|стек\s*:|субд\s*:)\s+oracle\b(?!\s+(?:linux|cloud|apps|erp|ebs))',
               r'\boracle\s*(?:[,/]|или|or|и|and)\s*(?:postgres(?:ql)?|mysql|ms\s*sql|mssql|sql\s+server)\b'),
    'mongodb': (r'\bmongo(?:db)?\b',),
    'redis': (r'\bredis\b',),
    'elasticsearch': (r'\belasticsearch\b', r'(?-i:\bELK\b)', r'\belastic\b(?!\s+(?:cloud\s+)?(?:compute|load|beanstalk))', r'\bkibana\b', r'\bopensearch\b'),
    'cassandra': (r'\bcassandra\b',),
    'no-sql': (r'\bno-?sql\b',),
    'aws': (r'\baws\b(?!\s*(?:d1\b|d1\.|cwi\b))', r'\bamazon\s+web\s+services\b'),
    'azure': (r'\bazure\b',),
    'gcp': (r'\bgcp\b', r'\bgoogle\s+cloud\b'),
    'docker': (r'\bdocker\b', r'\bдокер(?:а|е|ом)?\b'),
    'kubernetes': (r'\bkubernetes\b', r'\bk8s\b', r'\bopenshift\b', r'\bкубернетес'),
    'terraform': (r'\bterraform\b',),
    'ansible': (r'\bansible\b',),
    'jenkins': (r'\bjenkins\b',),
    'linux': (r'\blinux\b', r'\bubuntu\b', r'\bdebian\b', r'\bred\s*hat\b', r'\bcentos\b', r'\brhel\b', r'\bлинукс', r'(?-i:(?<![\w*])\*?(?:UNIX|Unix|nix)\b)'),
    'networking': (r'\btcp\s*[/\\-]\s*ip\b', r'\bnetworking\b(?!\s+(?:events?|opportunit))', r'\bnetwork\s+protocols?\b', r'\bdns\b', r'\bdhcp\b', r'\bvlan',
                   r'(?-i:\b(?:BGP|OSPF)\b)', r'сетев\w+\s+(?:протокол|технологи|оборудовани|инфраструктур)', r'маршрутизаци\w*\s+(?:и\s+коммутац|сет|трафик|ip)',
                   r'маршрутизатор', r'(?<!\w)лвс(?!\w)', r'локальн\w+\s+(?:вычислительн\w+\s+)?сет', r'модел\w+\s+osi\b', r'\bosi\s+model\b'),
    'ci/cd': (r'\bci\s*[/\\&-]?\s*cd\b', r'\bteamcity\b', r'\bcontinuous\s+(?:integration|delivery|deployment)\b', r'\bgithub\s+actions\b', r'\bgitlab\s+ci\b', r'\bargo\s*cd\b'),
    'helm': (r'\bhelm\b',),
    'monitoring': (r'\bprometheus\b', r'\bvictoria\s*metrics\b', r'\bgrafana\b', r'\bdatadog\b', r'\bobservability\b', r'\bmonitoring\s+(?:tools?|systems?|stack)\b',
                   r'(?:настройк|систем)\w*\s+мониторинга(?!\s+(?:цен|сми|рынк|конкурент|качеств))', r'мониторинг\w*\s+и\s+(?:логировани|алертинг)'),
    'microservices': (r'\bmicro-?services?\b', r'\bmicroservicios?\b', r'микросервис'),
    'git': (r'\bgit\b', r'\bgit(?:hub|lab)\b(?!\s+(?:username|profile|account|handle|link|url)s?\b)'),
    'react.js': (r'\breact(?:\.?\s?js)?\b(?!\s+native)(?!\s+(?:to|quickly|fast)\b)',),
    'react native': (r'\breact\s+native\b',),
    'flutter': (r'\bflutter\b',),
    'android': (r'\bandroid\b',),
    'ios': (r'\bios\b',),
    'html': (r'\bhtml5?\b',),
    'css': (r'\bcss3?\b', r'\bsass\b', r'\bscss\b', r'\btailwind'),
    'rest api': (r'\brest(?:ful)?[\s-]*apis?\b', r'\brestful\b', r'\bapi\s+rest\b', r'(?-i:(?<![\w-])REST(?![\w-])(?!\s+(?:OF|DAY)))', r'\brest\b(?=\s*(?:,|/|and|or)\s*(?:graphql|grpc|soap))'),
    'graphql': (r'\bgraphql\b',),
    'grpc': (r'\bgrpc\b',),
    'angular.js': (r'\bangular(?:\.js|js)?\b',),
    'vue.js': (r'\bvue(?:\.?\s?js|\s?[23])?\b',),
    'next.js': (r'\bnext\.js\b', r'\bnextjs\b'),
    'node.js': (r'\bnode(?:\.\s?|\s)?js\b', r'(?-i:(?<=[,/;(] )Node(?=\s*[,/;)]))'),
    'django': (r'\bdjango\b', r'(?-i:\bDRF\b)'),
    'ruby on rails': (r'\bruby\s+on\s+rails\b', r'(?-i:\bRails\b)'),  # lowercase "rails" is payment rails
    'laravel': (r'\blaravel\b',),
    'flask': (r'\bflask\b',),
    'fastapi': (r'\bfastapi\b',),
    # Not the season: "Spring 2027 internship", "spring semester", "spring break".
    'spring': (r'\bspring\s+(?:boot|framework|cloud|mvc|security|data|webflux)\b',
               r'(?-i:(?<![\w-])Spring(?![\w-])(?!\s+(?:20\d\d|[Ss]emester|[Tt]erm|[Bb]reak|[Ii]ntern|[Cc]ohort|[Ss]eason)))'),
    'jira': (r'\bjira\b',),
    'agile': (r'\bagile\b', r'\bscrum\b', r'\bkanban\b', r'\bаджайл', r'\bскрам\b', r'\bканбан'),
    # Business analysis and management
    'bpmn': (r'\bbpmn\b', r'\bprocess\s+(?:modell?ing|mapping)\b', r'(?:моделировани|описани)\w+\s+(?:бизнес[\s-]*)?процесс'),
    'uml': (r'\buml\b',),
    'requirements': (r'\brequirements?\s+(?:gathering|elicitation|analysis|management|engineering)\b', r'\buser\s+stor(?:y|ies)\b',
                     r'\bbrd\b', r'(?:сбор|анализ|выявлени|формализаци|проработк|документировани|согласовани)\w*\s+(?:и\s+\w+\s+)?(?:\w+\s+)?требовани', r'\buse[\s-]cases?\s+(?:diagrams?|specifications?|modell?ing)\b',
                     r'\b(?:write|writing|document(?:ing)?)\s+(?:\w+\s+){0,2}use[\s-]cases?\b', r'(?:описани|написани|составлени|разработк)\w*\s+(?:\w+\s+)?use[\s-]cases?\b',
                     # Writing a specification is the skill; a developer who works to one has not got it by that.
                     r'(?:написани|составлени|разработк|подготовк|формировани|согласовани|постановк|проработк)\w*\s+(?:(?!по\s)[\w,/-]+\s+){0,4}(?:техническ\w+\s+задани|тз(?!\w))',
                     r'(?:писать|составлять|разрабатывать|готовить|формировать|согласовывать|пишешь|пишет|пишем)\s+(?:(?!по\s)[\w,/-]+\s+){0,4}(?:техническ\w+\s+задани|тз(?!\w))'),
    'stakeholder management': (r'\bstakeholder\s+management\b', r'\bmanag(?:e|es|ing)\s+stakeholders?\b', r'(?:управлени|взаимодействи|работ|коммуникаци)\w*\s+(?:со?\s+)?(?:\w+\s+)?ст[еэ]йкхолдер'),
    'product management': (r'\bproduct\s+management\b', r'\bproduct\s+roadmaps?\b', r'\broadmap\s+planning\b', r'\bproduct\s+strategy\b', r'\bproduct\s+discovery\b',
                           r'управлени\w+\s+(?:it|ит)?[\s-]*продукт', r'(?:дорожн\w+\s+карт\w*|roadmap|бэклог\w*|стратеги\w+)\s+продукт'),
    'product analytics': (r'\bproduct\s+analytics\b', r'\bamplitude\b', r'\bmixpanel\b', r'\bgoogle\s+analytics\b', r'\bga4\b',
                          r'продуктов\w+\s+(?:аналитик|метрик)', r'яндекс[\s.-]*метрик', r'\bappmetrica\b', r'юнит[\s-]*экономик', r'\bunit[\s-]economics\b'),
    'risk management': (r'\brisk\s+management\b', r'управлени\w+\s+риск'),
    'pmp': (r'\bpmp\b', r'\bprince2\b', r'\bpmbok\b'),
    'ms project': (r'\bms\s+project\b', r'\bmicrosoft\s+project\b', r'\bsmartsheet\b', r'\basana\b', r'\bmonday\.com\b'),
    'salesforce': (r'\bsalesforce\b(?!\s+tower)',),
    'confluence': (r'\bconfluence\b',),
    'machine learning': (r'\bmachine\s+learning\b', r'\bml\b', r'машинн\w+\s+обучени'),
    'deep learning': (r'\bdeep\s+learning\b', r'глубок\w+\s+обучени', r'(?:обучени|разработк|проектировани|архитектур)\w*\s+нейро(?:нн\w+\s+)?сет', r'\bneural\s+networks?\b'),
    'llm': (r'\bllms?\b', r'\blarge\s+language\s+models?\b', r'(?:больш\w+\s+)?языков\w+\s+модел', r'\blang(?:chain|graph)\b', r'\bpro?mpt[\s-]+engineering\b', r'промпт[\s-]*инжиниринг'),
    # "Ведение статистики" is reporting, not statistics.
    'statistics': (r'\bstatistics\b', r'\bstatistical\b', r'(?:математическ|матем|прикладн)\w*\.?\s+статистик', r'\bматстат', r'статистическ\w+\s+(?:анализ|метод|модел|гипотез|критери|тест)',
                   r'теори\w+\s+вероятност', r'(?:знани|основ|понимани|метод)\w*\s+(?:[\w-]+,?\s+){0,3}статистики(?!\w)', r'(?:^|[,;]\s*)статистика\s*(?=[,;]|$)'),
    # Design
    'figma': (r'\bfigma\b', r'\bфигм[аеуы]\b'),
    'adobe photoshop': (r'\bphotoshop\b', r'\bфотошоп'),
    'adobe illustrator': (r'(?-i:\bIllustrator\b)',),
    'adobe after effects': (r'\bafter\s+effects\b',),
    'adobe indesign': (r'\bindesign\b',),
    'ux research': (r'\bux\s+research', r'\buser\s+research\b', r'\busability\s+test', r'\buser\s+interviews?\b',
                    r'\b(?:ux|юзабилити)[\s-]*(?:исследовани|тест)', r'пользовательск\w+\s+(?:исследовани|интервью)', r'исследовани\w+\s+пользовател', r'\bcust[\s-]?dev', r'\bкастдев'),
    # Designers' prototypes. A prototype of a service or a model is an early version of it, not a skill.
    'prototyping': (r'\bprototyping\b', r'\bwireframe', r'вайрфрейм', r'прототипировани',
                    r'\b(?:interactive|clickable|hi-fi|lo-fi|(?:high|low)[\s-]fidelity|figma|ui|ux|ui/ux)\s+prototypes?\b', r'\bprototypes?\s+(?:in|with)\s+figma\b', r'\bprototypes?\s*(?:,|and|/)\s*(?:mock|wireframe)',
                    r'(?:интерактивн|кликабельн|низкодетализированн|высокодетализированн)\w*\s+(?:\S+\s+)?прототип', r'прототип\w*\s+(?:интерфейс|экран|страниц|макет|в\s+figma)',
                    r'(?:макет|интерфейс|экран)\w*\s*(?:,|и|/)\s*(?:\w+\s+)?прототип', r'прототип\w*\s*(?:,|и|/)\s*(?:\w+\s+)?(?:макет|экран|интерфейс)'),
    'design systems': (r'\bdesign\s+systems?\b', r'дизайн[\s-]*систем', r'\bui[\s-]+kits?\b'),
    # Testing
    'test automation': (r'\btest\s+automation\b', r'\bautomated\s+tests?\b', r'\bautomat(?:ed|ion)\s+testing\b', r'automatizaci[oó]n\s+de\s+pruebas', r'\bавтотест', r'автоматизаци\w+\s+тестировани', r'автоматизированн\w+\s+тест'),
    'manual testing': (r'\bmanual\s+test', r'\bручн\w+\s+тестирован', r'(?:функциональн|регрессионн|смоук|дымов)\w*\s+(?:и\s+\w+\s+)?тестирован', r'\b(?:functional|regression|smoke)\s+testing\b'),
    'selenium': (r'\bselenium\b',),
    'playwright': (r'\bplaywright\b',),
    'cypress': (r'\bcypress\b',),
    'postman': (r'\bpostman\b',),
    'jmeter': (r'\bjmeter\b', r'\bload\s+testing\b', r'\bperformance\s+testing\b', r'нагрузочн\w+\s+тест'),
    # Security
    'siem': (r'\bsiem\b', r'\bsplunk\b', r'\bqradar\b'),
    'soc': (r'(?-i:\bSOC\b)(?!\s*2)', r'\bsecurity\s+operations\s+cent'),
    'iam': (r'(?-i:\bIAM\b)', r'\bidentity\s+and\s+access\s+management\b'),
    'owasp': (r'\bowasp\b',),
    'iso 27001': (r'\biso\s*/?\s*(?:iec\s*)?27001\b', r'\bnist\b', r'\bsoc\s*2\b'),
    'penetration testing': (r'\bpenetration\s+test', r'\bpentest', r'\bred\s+team', r'пентест', r'тестировани\w+\s+на\s+проникновени', r'анализ\w*\s+защищ[её]нност'),
    'vulnerability management': (r'\bvulnerabilit\w+\s+(?:management|assessment|scanning)', r'уязвимост'),
    'firewalls': (r'\bfirewalls?\b', r'\bfortinet\b', r'\bfortigate\b', r'\bpalo\s+alto\b', r'межсетев\w+\s+экран', r'\bфайе?рвол', r'\bngfw\b', r'\busergate\b', r'\bids\s*/\s*ips\b'),
    # IT operations
    'windows server': (r'\bwindows\s+server\b', r'\bwindows\s+administration\b', r'администрировани\w*\s+(?:\w+\s+){0,2}(?:ms\s+)?windows'),
    'active directory': (r'\bactive\s+directory\b', r'групповы\w+\s+политик', r'(?-i:(?<=[,/;(] )AD(?=\s*[,/;)]))', r'(?-i:\bGPO\b)', r'\bentra\s+id\b', r'\bazure\s+ad\b'),
    'vmware': (r'\bvmware\b', r'\bvsphere\b', r'\besxi\b', r'\bhyper-?v\b', r'\bproxmox\b', r'(?-i:\bKVM\b)', r'(?:сред|платформ|систем|средств|технологи)\w*\s+виртуализаци'),
    'cisco': (r'\bcisco\b', r'\bccna\b', r'\bccnp\b', r'\bmikrotik\b', r'\bjuniper\b', r'\bмикротик', r'\bциско\b'),
    'vpn': (r'\bvpn\b',),
    'zabbix': (r'\bzabbix\b', r'\bnagios\b', r'\bзаббикс'),
    'microsoft 365': (r'\b(?:microsoft|office)\s*365\b', r'\bm365\b', r'\bo365\b', r'\bintune\b', r'\bexchange\s+(?:server|online)\b'),
    'itil': (r'\bitil\b', r'\bitsm\b', r'\bservicenow\b'),
    # Business software
    # 1C-Bitrix is a site engine in PHP, not the 1C platform.
    '1c': (r'(?<![\w-])1[сc](?!\w)(?!\W{0,3}(?:битрикс|bitrix))',),
    'sap': (r'(?-i:\bSAP\b)',),
    'soap': (r'\bsoap\b',),
    'xml': (r'\bxml\b',),
    'bitrix': (r'\bbitrix', r'\bбитрикс'),
    # Databases, data and BI
    'mysql': (r'\bmysql\b', r'\bmariadb\b'),
    'ms sql server': (r'\bms[\s-]?sql\b', r'\b(?:microsoft\s+)?sql\s+server\b', r'\bt-sql\b'),
    'greenplum': (r'\bgreenplum\b',),
    'dwh': (r'\bdwh\b', r'\bdata\s+warehous', r'хранилищ\w*\s+данных'),
    'superset': (r'\bsuperset\b',),
    'datalens': (r'\bdata\s?lens\b',),
    'qlik': (r'\bqlik',),
    'gradient boosting': (r'\bxgboost\b', r'\bcatboost\b', r'\blightgbm\b', r'\bgradient\s+boosting\b', r'градиентн\w+\s+бустинг'),
    # Development
    'swagger': (r'\bswagger\b', r'\bopen\s?api\b(?!\s*(?:key|ключ))'),
    'symfony': (r'\bsymfony\b',),
    'nestjs': (r'\bnest\.?\s?js\b',),
    'hibernate': (r'\bhibernate\b', r'(?-i:\bJPA\b)'),
    'entity framework': (r'\bentity\s+framework\b', r'(?-i:\bEF\s+Core\b)'),
    'redux': (r'\bredux\b',),
    'webpack': (r'\bwebpack\b',),
    'qt': (r'(?-i:(?<!\w)(?:Qt|QT)\d?(?!\w))',),
    'unity': (r'(?-i:\bUnity(?:\s?3D)?\b(?!\s+(?:Catalog|of|in)\b))',),
    'unreal engine': (r'(?-i:\bUnreal\b)', r'(?-i:\bUE[45]\b)'),
    # Testing
    'test design': (r'\btest[\s-](?:cases?|design|plans?)\b', r'тест[\s-]*(?:кейс|дизайн|план)', r'чек[\s-]*лист\w*\s+(?:тест|провер)', r'тестов\w+\s+(?:сценари|документаци)'),
    'pytest': (r'\bpytest\b',),
    # Servers and support
    'nginx': (r'\bnginx\b',),
    'yandex cloud': (r'\byandex[\s.-]*cloud\b', r'\bяндекс[\s.-]*(?:облак|клауд|cloud)'),
    'backup': (r'\bveeam\b', r'\bbacula\b', r'резервн\w+\s+копировани', r'\bbackups?\s+(?:and|&)\s+(?:recovery|restore)'),
    'voip': (r'\bvoip\b', r'(?<!\w)астериск(?!\w)', r'(?-i:\bAsterisk\b)', r'\bip[\s-]*телефони', r'\bsip[\s-]*(?:телефони|trunk)'),
    'pc hardware': (r'(?:ремонт|настройк|сборк|диагностик|обслуживани|установк|модернизаци)\w*\s+(?:и\s+\w+\s+)?(?:[\w,]+\s+){0,2}(?:пк|арм|персональн\w+\s+компьютер|компьютер\w*|компьютерн\w+\s+(?:техник|оборудовани)|оргтехник\w*|принтер\w*|мфу)(?!\w)',
                    r'заправк\w*\s+картридж', r'\b(?:pc|desktop|laptop|printer)s?\s+(?:repair|troubleshooting|hardware|setup|maintenance)\b'),
    # Security
    'antivirus': (r'\bantivirus\b', r'антивирус', r'\bkaspersky\s+(?:security|endpoint|anti)', r'\bkes\b|\bksc\b'),
    'dlp': (r'(?-i:\bDLP\b)',),
    'cryptography': (r'\bcryptography\b', r'(?<!\w)скзи(?!\w)', r'\bкриптопро\b', r'криптографи(?!\w*\s*валют)', r'\bcrypto\s?pro\b'),
    # Russia's rules for protecting information and personal data
    'fstec': (r'(?<!\w)фстэк', r'\b152[\s-]*(?:фз|-?\s*fz)\b', r'\b187[\s-]*фз\b', r'(?<!\w)кии(?!\w)'),
    # Automation and electronics
    'plc': (r'(?-i:\bPLC\b)', r'(?<!\w)плк(?!\w)', r'\bscada\b', r'\btia\s+portal\b', r'\bcodesys\b', r'\bsimatic\b'),
    'microcontrollers': (r'\bstm32\b', r'\bmicrocontrollers?\b', r'микроконтроллер', r'\bfreertos\b', r'\besp32\b'),
    'fpga': (r'\bfpga\b', r'(?<!\w)плис(?!\w)', r'\bverilog\b', r'\bvhdl\b', r'\bsystemverilog\b'),
    # Building with language models, and writing code with them
    'ai agents': (r'\b(?:ai|llm)[\s-]+agents?\b', r'\bagentic\b(?!\s+(?:development|coding))', r'\bagentes?\s+de\s+ia\b', r'\bmulti[\s-]?agents?\s+(?:system|architect|workflow|orchestrat|framework)', r'\b(?:function|tool)[\s-]calling\b',
                  r'(?<!\w)(?:ии|ai|llm)[\s-]*агент', r'(?:мульти)?агентн\w+\s+(?:систем|архитектур|фреймворк|сценари)'),
    # "Cursor" only capitalised: a lowercase one is a cursor of a database.
    'ai coding tools': (r'\bclaude\s+code\b', r'\bai[\s-]+coding\s+(?:tools?|assistants?|agents?)\b', r'\bagentic\s+(?:development|coding)\b', r'(?-i:(?<!Anysphere \()\bCursor\b)(?!\s+(?:pagination|based))', r'\bgithub\s+copilot\b', r'(?-i:\bWindsurf\b)', r'(?-i:\bCodex\b)'),
    'vector databases': (r'\bvector\s+(?:databases?|dbs?|stores?|search)\b', r'векторн\w+\s+(?:баз|бд|субд|хранилищ|поиск)', r'\bqdrant\b', r'\bpinecone\b', r'\bmilvus\b',
                         r'\bweaviate\b', r'\bchroma\s?db\b', r'\bpgvector\b', r'\bfaiss\b'),
    # How code is written
    'unit testing': (r'\bunit[\s-]*test(?:s|ing)?\b', r'(?:модульн|юнит)\w*[\s-]*тест', r'\b[jnx]unit\d?\b', r'\bphpunit\b', r'\bmockito\b', r'(?-i:\bJest\b)', r'\bvitest\b'),
    'code review': (r'\bcode[\s-]*reviews?\b', r'код[\s‑-]*ревью', r'ревью\s+кода'),
    'oop': (r'\boop\b', r'(?<!\w)ооп(?!\w)', r'\bobject[\s-]oriented\s+(?:programming|design|analysis|principles|development)', r'объектно[\s-]*ориентированн', r'(?-i:\bSOLID\b)',
            r'\bdesign\s+patterns?\b', r'(?:паттерн|шаблон)\w*\s+(?:проектировани|программировани)'),
}
_COMPILED_SKILLS = {skill: re.compile('|'.join(patterns), re.IGNORECASE) for skill, patterns in SKILL_PATTERNS.items()}
_COMPILED_PROFESSIONS = tuple((name, re.compile('|'.join(rules), re.IGNORECASE)) for name, rules in FIRST_RULES + PROFESSION_RULES)
_TAGS = re.compile(r'<[^<>]+>')


# "Cистемный аналитик" with a Latin C looks the same and is typed.
_LATIN_C = re.compile(r'c(?=[а-яё])', re.IGNORECASE)


def profession_for_title(title: str) -> str | None:
    title = _LATIN_C.sub('с', title)
    if EXCLUDED_TITLE.search(title) or NOT_IT_TITLE.search(title):
        return None
    for name, pattern in _COMPILED_PROFESSIONS:
        if pattern.search(title):
            return name
    return None


# Building with ready models, and training one's own.
_AI_TITLE = re.compile(r'(?<!\w)(?:ai|ии|llm\w*|genai|generative|agents?|агент\w*|rag|prompt|промпт|искусственн\w*)(?!\w)', re.IGNORECASE)
_AI_SKILLS = frozenset({'llm', 'rag', 'ai agents'})
_ML_SKILLS = frozenset({'pytorch', 'tensorflow', 'scikit-learn', 'mlops', 'computer vision', 'deep learning', 'statistics',
                        'pandas', 'numpy', 'airflow'})


def ai_or_ml(profession: str, title: str, skills: tuple[str, ...]) -> str:
    """The profession of a posting whose title names both AI and machine learning: the one more of its skills belong to.

    Any other title decides alone: people search by it. Equal skills leave it in Machine Learning."""
    if profession != 'Machine Learning Engineer' or not _AI_TITLE.search(title):
        return profession
    found = set(skills)
    return 'AI Engineer' if len(found & _AI_SKILLS) > len(found & _ML_SKILLS) else profession


def plain_text(markup: str | None) -> str:
    return html.unescape(_TAGS.sub(' ', markup or ''))


def extract_skills(*texts: str | None) -> tuple[str, ...]:
    text = ' '.join(plain_text(part) for part in texts if part)
    return tuple(skill for skill, pattern in _COMPILED_SKILLS.items() if pattern.search(text))


_BLOCK_START = re.compile(r'(?=<\s*(?:p|li|h\d|div|ul|ol|tr|section)\b)', re.IGNORECASE)
_BLOCK_END = re.compile(r'(</\s*(?:p|li|h\d|div|ul|ol|tr|section)\s*>|<\s*br\s*/?>)', re.IGNORECASE)
_EMPHASIS = re.compile(r'<\s*(h\d|strong|b)\b[^>]*>.*?</\s*\1\s*>', re.IGNORECASE | re.DOTALL)
_NICE_HEADING = re.compile(
    r'nice[\s-]+to[\s-]+have|bonus\s+points|bonus(?:es)?\s*(?:if|skills|qualifications)|\bpreferred\b|\bpluses\b|\bplus(?:es)?\s*:'
    r'|would\s+be\s+a\s+plus|good\s+to\s+have|additional\s+skills|desired|desirable|optional|appreciate|would\s+be\s+great|extra\s+credit|не\s+обязательно'
    r'|буд(?:ет|ут)\s+плюсом|желательно|преимуществом|плюсом\s+буд(?:ет|ут)|бонусом\s+будет|будет\s+бонусом|приветствуется'
    r'|как\s+(?:преимущество|плюс)|желательн\w+\s+(?:требовани|навык|опыт|знани)|дополнительн\w+\s+(?:навык|преимуществ)'
    r'|\bvalorables?\b|\bdeseables?\b|se\s+valorar[áa]',
    re.IGNORECASE)
# The words of such a heading, for a line that is nothing else ("Будет преимуществом", "Nice to have") and so needs no colon or bold.
_NICE_PHRASE = (r'(?:(?:(?:также|большим|дополнительным|вашим|огромным|несомненным)\s+)*(?:будет|будут|является)\s+(?:(?:большим|дополнительным|вашим|огромным)\s+)?'
                r'(?:плюсом|преимуществом|бонусом)|(?:(?:большим|дополнительным|вашим|огромным)\s+)?(?:плюсом|преимуществом|бонусом)\s+(?:будет|будут|является|станет)|как\s+(?:плюс|преимущество)|'
                r'желательно|приветствуется|nice[\s-]+to[\s-]+haves?|good\s+to\s+have|would\s+be\s+a\s+plus|will\s+be\s+a\s+plus)')
_BARE_NICE = re.compile(rf'\W*{_NICE_PHRASE}(?:\s*,?\s*если(?:\s+(?:вы|ты|у\s+вас|у\s+тебя))?)?\W*', re.IGNORECASE)
# The marker in front of its list inside a line: "Требования: Python. Будет плюсом: Docker, Kafka."
_NICE_LEAD = re.compile(rf'(?<!\w){_NICE_PHRASE}\s*(?::|\s[-–—]\s)', re.IGNORECASE)
# The other sections by their bare names: without them a list of nice-to-have skills would run on into the next section.
_BARE_SECTION = re.compile(
    r'\W*(?:(?:основные\s+|наши\s+|ваши\s+)?(?:требования|обязанности|задачи|условия)(?:\s+работы)?|мы\s+предлагаем|что\s+мы\s+предлагаем|о\s+компании|о\s+нас|'
    r'(?:key\s+)?responsibilities|requirements|what\s+we\s+offer|we\s+offer|benefits|about\s+us)\W*', re.IGNORECASE)
_SENTENCE_END = re.compile(r'(?<=[.!?])\s+(?=[A-ZА-ЯЁ•])|(?<=;)\s+')
# "SQL, желательно PostgreSQL" and "SQL (желательно диалекты PostgreSQL, MSSQL": what stands before the word is still required.
_NICE_AHEAD = re.compile(r'(?<=[,(])\s*(?:желательно|ideally|preferably)\s+(?=\w)', re.IGNORECASE)
# What the job does rather than what the candidate must know.
_DUTIES_HEADING = re.compile(r'обязанност|задачи|чем\s+(?:предстоит|вы\s+будете|ты\s+будешь)|что\s+(?:предстоит|нужно\s+будет)|responsibilities|'
                             r'what\s+you[\'’]?(?:ll|\s+will)\s+(?:do|be\s+doing)|\bduties\b|\btasks\b|your\s+mission', re.IGNORECASE)
# What the posting says it does not do or ask for: "не дорабатываем ядро на PHP". Only up to the end of the clause.
_NOT_ASKED = re.compile(
    r'(?<!\w)не\s+(?:дорабатыва|разрабатыва|использу|пиш|программиру|работа|применя|поддержива)(?:ем|ете|им|ут|ют)(?!\w)[^.,;:()!?—]*'
    r'|\b(?:we\s+)?(?:do\s+not|don[\'’]t)\s+(?:use|write|work\s+with)\b[^.,;:()!?—]*', re.IGNORECASE)
_NICE_LINE = re.compile(
    r'\b(?:is|are|would\s+be|as)\s+an?\s+(?:big\s+|huge\s+|strong\s+)?(?:plus|bonus|advantage|asset)\b|\ba\s+plus\b|\bnice[\s-]+to[\s-]+have\b'
    r'|\bbonus\s+(?:points\s+)?(?:if|for)\b|\b(?:is\s+)?preferred\b|\bideally\b|\bnot\s+(?:strictly\s+)?required\b|будет\s+плюсом|желательно|преимуществ|бонусом|приветствуется|будет\s+плюс\b|плюсом\s+буд(?:ет|ут)|будут\s+плюсом|не\s+обязател\w+',
    re.IGNORECASE)
_SKIP_HEADING = re.compile(
    r'about\s+(?:us|the\s+company|[A-Z]\w+$)|who\s+we\s+are|what\s+we\s+offer|benefits|perks|compensation|our\s+(?:offer|benefits|investors)'
    r'|why\s+(?:join|work)|how\s+to\s+apply|^process\b|hiring\s+process|application\s+process|process\s+overview|in\s+it\s+for\s+you|equal\s+opportunit'
    r'|(?:we\s+)?invest\s+in\s+you|о\s+компании|мы\s+предлагаем|условия',
    re.IGNORECASE)
# A perk or the employer's own certificates named in a line of their own.
_SKIP_LINE = re.compile(r'\bcertifications?\s+compensation\b|^\W*cloud\s+certifications\s*:', re.IGNORECASE)
_PARENTHESES = re.compile(r'\([^()]*\)')
_HEADING_MAX_WORDS = 8


def _is_heading(line: str, raw: str) -> bool:
    """A short line that ends with a colon or is entirely a heading or bold text."""
    if not 0 < len(line.split()) <= _HEADING_MAX_WORDS:
        return False
    return line.endswith(':') or (_EMPHASIS.search(raw) is not None and not plain_text(_EMPHASIS.sub('', raw)).strip(' :.-–—'))


def _split_sentence(sentence: str, required_text: list[str], nice_text: list[str]) -> str | None:
    """Add a sentence to what the posting requires or to what it would like; returns it when all of it is required."""
    marker = _NICE_LINE.search(sentence)
    if marker is None:
        required_text.append(sentence)
        return sentence
    ahead = _NICE_AHEAD.search(sentence)
    aside = next((m for m in _PARENTHESES.finditer(sentence) if m.start() <= marker.start() < m.end()), None)
    if aside is None and ahead:
        nice_text.append(sentence[ahead.end():])
        required_text.append(sentence[:ahead.start()])
    elif aside is None:
        nice_text.append(sentence)
    else:
        # "REST APIs (bonus if you've used DRF)" or "Azure DevOps (preferred)": the marker only covers the aside.
        nice_text.append(aside.group())
        required_text.append(sentence[:aside.start()] + sentence[aside.end():])
    return None


def extract_skill_sections(title: str | None, description: str | None, *extra: str | None,
                           company: str | None = None) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Canonical skills a posting requires, and those it only lists as nice to have.

    The employer's name is blanked out first: RUBY MARKET or Spark Логистика names no skill."""
    hide = _company_pattern(company)
    wanted_text: list[str] = [hide.sub(' ', title or '') if hide else title or '',
                              *(hide.sub(' ', part or '') if hide else part or '' for part in extra)]
    duties_text: list[str] = []
    nice_text: list[str] = []
    mode = 'required'
    for raw in _BLOCK_END.sub(r'\1\n', _BLOCK_START.sub('\n', description or '')).splitlines():
        line = ' '.join(plain_text(raw).split())
        if hide:
            line = ' '.join(hide.sub(' ', line).split())
        if not line:
            continue
        if _SKIP_LINE.search(line):
            continue
        if _is_heading(line, raw) or _BARE_NICE.fullmatch(line) or _BARE_SECTION.fullmatch(line):
            mode = 'nice' if _NICE_HEADING.search(line) else 'skip' if _SKIP_HEADING.search(line) else 'duties' if _DUTIES_HEADING.search(line) else 'required'
            if mode in ('nice', 'skip'):
                continue  # a heading such as "Python" or "Tech stack:" still names skills
        if mode == 'skip':
            continue
        line = _NOT_ASKED.sub(' ', line)
        required_text = duties_text if mode == 'duties' else wanted_text
        if mode == 'nice':
            nice_text.append(line)
            continue
        lead = _NICE_LEAD.search(line)
        if lead:  # the marker stands before its list, and the list runs to the end of the line
            nice_text.append(line[lead.end():])
            line = line[:lead.start()]
        previous = None
        for sentence in _SENTENCE_END.split(line):
            if previous is not None and _BARE_NICE.fullmatch(sentence):  # "Знание Docker и Kafka. Будет плюсом."
                nice_text.append(required_text.pop())
                previous = None
                continue
            previous = _split_sentence(sentence, required_text, nice_text)
    wanted, liked = extract_skills(*wanted_text), extract_skills(*nice_text)
    # A posting that names Go among its duties and then lists it as a plus asks for it as a plus.
    in_duties = {skill for skill in extract_skills(*duties_text) if skill not in liked}
    required = tuple(skill for skill in _COMPILED_SKILLS if skill in wanted or skill in in_duties)
    nice = tuple(skill for skill in liked if skill not in required)
    return required, nice


# ── Company names and IT context ─────────────────────────────────────────────

_LEGAL_FORM = re.compile(r'\b(?:ао|тоо|ооо|оао|зао|ип|llp|llc|jsc|inc|ltd|limited|plc|gmbh|тм|tm)\b\.?', re.IGNORECASE)


def _company_pattern(company: str | None) -> re.Pattern | None:
    """The employer's name as it may appear in a posting, without its legal form ("АО", "LLP")."""
    name = ' '.join(_LEGAL_FORM.sub(' ', re.sub(r'[«»"“”()]', ' ', company or '')).split())
    if len(name) < 3:
        return None
    return re.compile(r'(?<!\w)' + r'\s+'.join(map(re.escape, name.split())) + r'(?!\w)', re.IGNORECASE)


def without_company_skills(skills: tuple[str, ...], company: str | None) -> tuple[str, ...]:
    """`skills` less those found only because the employer's name contains them; for skills stored before
    extract_skill_sections blanked the name out."""
    if not _company_pattern(company):
        return skills
    named = set(extract_skills(company))
    return tuple(skill for skill in skills if skill not in named)


# Project and product managers are hired in every industry: on hh their roles also cover construction, retail
# and pharmaceuticals. Such a title counts only with a sign of IT work in it or in the skills the posting asks for.
IT_CONTEXT_PROFESSIONS = frozenset({'Project Manager', 'Product Manager'})
IT_TITLE = re.compile(
    r'(?<!\w)(?:it|ит|ai|ии|ml|1[сc]|crm|erp|bi|data|дата|digital|цифров\w*|software|saas|web|веб|mobile|мобильн\w*|app|'
    r'приложени\w*|platform\w*|платформ\w*|e-?com\w*|fintech|финтех|edtech|govtech|онлайн|online|scrum|agile|кибер\w*|информационн\w*|компьютерн\w*|'
    r'delivery|технич\w*|technical|автоматизаци\w*|automation|внедрени\w*|'
    r'[a-z0-9-]+\.(?:kz|com|io|ai|app|me))(?!\w)',
    re.IGNORECASE)
# Skills any manager may list; on their own they do not make a posting an IT one.
GENERIC_SKILLS = frozenset({
    'excel', 'ms project', 'risk management', 'requirements', 'stakeholder management', 'pmp', 'product management',
    '1c', 'sap', 'microsoft 365', 'bpmn', 'adobe photoshop', 'adobe illustrator', 'adobe indesign', 'adobe after effects',
})


# "Администратор", "Старший администратор (г. Галич)": as often a shop or a clinic as a server room.
_BARE_ADMINISTRATOR = re.compile(r'^\W*(?:(?:старший|главный|дежурный|ведущий)\s+)?администратор\w*\s*(?:$|[(,/]|в\s)(?!.*систем)', re.IGNORECASE)


# "QA/QC Manager" with no trade named: a construction site's as often as not. Its inspection and test plans read as test design.
_QA_QC = re.compile(r'(?<!\w)qa\s*[/&-]?\s*qc(?!\w)', re.IGNORECASE)
_QA_QC_SKILLS = GENERIC_SKILLS | {'test design', 'manual testing'}


def is_it_role(profession: str, title: str, skills: tuple[str, ...] = ()) -> bool:
    """Whether a posting of `profession` is IT work: checked for IT_CONTEXT_PROFESSIONS, bare administrators and QA/QC."""
    if profession == 'QA Engineer' and _QA_QC.search(title):
        return bool(IT_TITLE.search(title)) or any(skill not in _QA_QC_SKILLS for skill in skills)
    if profession not in IT_CONTEXT_PROFESSIONS and not (profession == 'System Administrator' and _BARE_ADMINISTRATOR.search(title)):
        return True
    return bool(IT_TITLE.search(title)) or any(skill not in GENERIC_SKILLS for skill in skills)


# The level a title states wins over the source's own label and over one read from required experience: hh files a
# "Senior Data Analyst" asking for 3-6 years under the same experience as a middle one.
TITLE_LEVELS = (
    ('Senior', re.compile(r'(?<!\w)(?:senior|sr\.?|lead|team\s*lead|tech\s*lead|principal|(?<!technical )staff|head|chief|'
                          r'ведущ\w*|старш\w*|главн\w*|тимлид\w*|лид|ciso|cto|cio|начальник|'
                          # "Руководитель проектов" is a project manager of any level, not a head of others.
                          r'руководитель(?!\s+(?:(?:\w+[\s-]+){0,2}проект|(?:[\w-]+\s+)?продукт)))(?!\w)', re.IGNORECASE)),
    ('Mid-level', re.compile(r'(?<!\w)(?:middle|mid)(?!\w)', re.IGNORECASE)),
    ('Entry-level', re.compile(r'(?<!\w)(?:junior|jr\.?|intern(?:ship)?|trainee|младш\w*|стаж[её]р\w*|джун\w*)(?!\w)',
                               re.IGNORECASE)),
)


def level_in_title(title: str) -> str | None:
    """The level a title names: the first of TITLE_LEVELS that matches."""
    return next((label for label, pattern in TITLE_LEVELS if pattern.search(title)), None)


def stated_level(title: str, label: str | None) -> str | None:
    """The level of a posting whose source labels it `label`. "Manager" and "Director" say more than a title's "Senior"."""
    return label if label in ('Manager', 'Director') else level_in_title(title) or label
