"""The Telegram bot: the weekly digest of a profession, and reminders about the user's job applications.

A chat follows one profession of one market, Kazakhstan's or Russia's. The site's "Follow in Telegram" link opens the bot with /start <slug>; /start alone
shows a keyboard of professions; /stop unfollows. /now answers with the digest of the followed profession as of today,
and so does the name of any profession typed as a message. Replies go back in the webhook's own response (Telegram
calls the method named in it), so answering a command needs no request from the server to Telegram.

The digest describes the last 7 days for the followed profession: vacancies open now and their change, new
postings with links, and the skills asked for most often. It is sent by ingestion/telegram_digest.py.

Reminders need a chat linked to an account: the tracker page issues a one-time code, which arrives here as
/start link-<code>. A week after an application or an interview with no update, ingestion/telegram_reminders.py
asks how it went; a button press arrives here and changes the status, but only for an application of the account
this chat is linked to. /unlink removes the link.
"""
import hashlib
import hmac
import html
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from urllib.parse import urlencode

from application.application_reminders import NEXT, status_since

from application.profession_names import resolve_profession
from application.profession_pages import LANGUAGES_BY_SLUG, PAGES_BY_SLUG, PROFESSIONS_BY_SLUG, profession_slug
from domain.postings import compared_since, market_day, shareable, week_change
from domain.skill_labels import skill_label

LANGS = ('ru', 'kk', 'en')
COUNTRY = 'KZ'
NEW_SHOWN = 5
JUNIOR_SHOWN = 3
SKILLS_SHOWN = 5
RISING_SHOWN = 3
RISING_MIN = 0.01  # a skill counts as rising when its share grew by at least one percentage point

# Following JUNIORS instead of a profession: the week's vacancies open to juniors in every profession (/juniors on
# the site). Stored in place of a profession name; /start juniors follows it.
JUNIORS = 'Juniors'
JUNIORS_SLUG = 'juniors'

# A followed profession of Russia's market is stored with this prefix ('RU:Data Analyst') and reached as
# /start ru-<slug>; without one it is Kazakhstan's, as every subscription made before was.
RUSSIA = 'RU:'
RUSSIA_SLUG = 'ru-'

LOCAL_NAMES = {
    'en': {JUNIORS: 'IT vacancies for juniors'},
    'ru': {
        JUNIORS: 'Вакансии для джуниоров',
        'Data Scientist': 'Специалист по Data Science', 'Data Analyst': 'Аналитик данных', 'Data Engineer': 'Инженер данных',
        'Business Analyst': 'Бизнес-аналитик', 'System Analyst': 'Системный аналитик', 'Embedded Engineer': 'Embedded-разработчик',
        'Machine Learning Engineer': 'ML-инженер', 'AI Engineer': 'AI-инженер', 'Software Engineer': 'Инженер-программист',
        'Cloud Engineer': 'Облачный инженер', 'Backend Developer': 'Бэкенд-разработчик', 'Frontend Developer': 'Фронтенд-разработчик',
        'Full-stack Developer': 'Fullstack-разработчик', 'Mobile Developer': 'Мобильный разработчик', 'QA Engineer': 'QA-инженер',
        '1C Developer': 'Программист 1С', 'Security Engineer': 'Специалист по информационной безопасности',
        'System Administrator': 'Системный администратор', 'IT Support Specialist': 'Специалист техподдержки',
        'Solutions Architect': 'Архитектор решений', 'Product Manager': 'Продакт-менеджер', 'Project Manager': 'Проджект-менеджер',
        'UI/UX Designer': 'UI/UX-дизайнер',
        'Java Developer': 'Java-разработчик', 'Python Developer': 'Python-разработчик', 'Go Developer': 'Go-разработчик',
        'C# Developer': 'C#-разработчик', 'PHP Developer': 'PHP-разработчик', 'C++ Developer': 'C++-разработчик',
    },
    'kk': {
        JUNIORS: 'Джуниорларға арналған бос орындар',
        'Data Scientist': 'Data Science маманы', 'Data Analyst': 'Деректер аналитигі', 'Data Engineer': 'Деректер инженері',
        'Business Analyst': 'Бизнес-аналитик', 'System Analyst': 'Жүйелік аналитик', 'Embedded Engineer': 'Embedded әзірлеуші',
        'Machine Learning Engineer': 'ML инженері', 'AI Engineer': 'AI инженері', 'Software Engineer': 'Бағдарламалық инженер',
        'Cloud Engineer': 'Бұлттық инженер', 'Backend Developer': 'Бэкенд-әзірлеуші', 'Frontend Developer': 'Фронтенд-әзірлеуші',
        'Full-stack Developer': 'Fullstack-әзірлеуші', 'Mobile Developer': 'Мобильді әзірлеуші', 'QA Engineer': 'QA инженері',
        '1C Developer': '1С бағдарламашысы', 'Security Engineer': 'Ақпараттық қауіпсіздік маманы',
        'System Administrator': 'Жүйелік әкімші', 'IT Support Specialist': 'Техникалық қолдау маманы',
        'Solutions Architect': 'Шешімдер сәулетшісі', 'Product Manager': 'Өнім менеджері', 'Project Manager': 'Жоба менеджері',
        'UI/UX Designer': 'UI/UX дизайнері',
        'Java Developer': 'Java әзірлеушісі', 'Python Developer': 'Python әзірлеушісі', 'Go Developer': 'Go әзірлеушісі',
        'C# Developer': 'C# әзірлеушісі', 'PHP Developer': 'PHP әзірлеушісі', 'C++ Developer': 'C++ әзірлеушісі',
    },
}

SOURCE_NAMES = {'hh': 'hh.kz', 'freehire': 'freehire.me', 'himalayas': 'Himalayas', 'remoteok': 'Remote OK'}


def source_label(source: str, country: str = COUNTRY) -> str:
    return 'hh.ru' if source.lower() == 'hh' and country == 'RU' else SOURCE_NAMES.get(source.lower(), source)


def followed_market(followed: str) -> tuple[str, str]:
    """('RU', 'Data Analyst') for 'RU:Data Analyst'; Kazakhstan's market without the prefix."""
    return ('RU', followed.removeprefix(RUSSIA)) if followed.startswith(RUSSIA) else (COUNTRY, followed)


TEXT = {
    'en': {
        'choose': 'Which profession to follow? Once a week you get its new vacancies open to Kazakhstan and how its demand and skills changed. Just starting out? Follow vacancies for juniors across all professions.',
        'following': '{name}: subscribed. The digest comes on Mondays. Another profession replaces this one; /stop unfollows.',
        'stopped': 'Unfollowed. No more digests; /start to follow a profession again.',
        'not_following': 'You do not follow a profession. /start to choose one.',
        'help': '/start choose a profession\n/now the market of your profession now\n/stop unfollow\n/unlink stop reminders about applications\nOr write a profession: java, data analyst, QA.',
        'title': '<b>{name}</b>: the week on the market',
        'open': 'Open now: {open} ({change} in 7 days)',
        'open_short': 'Open now: {open}',
        'open_since': 'Open now: {open} ({change} since {day})',
        'new_sources': 'Starting this week we include {sources}',
        'new': 'New this week and still open: {count}',
        'split': 'In Kazakhstan: {country} · remote: {remote}',
        'junior_open': 'Open to juniors: {count}',
        'salary': '<b>Salary</b>: median {median} {currency} a month, middle half {p25}–{p75} (from {count} postings)',
        'skills': '<b>Skills asked for</b>: {skills}',
        'rising': '<b>Rising this week</b>: {skills}',
        'rising_since': '<b>Rising since {day}</b>: {skills}',
        'show_now': 'Show now', 'follow': 'Follow on Mondays',
        'points': 'pp',
        'newest': '<b>Newest</b>',
        'juniors': '<b>Open to juniors</b>',
        'in_country': 'Kazakhstan', 'remote': 'remote',
        'russia': {'suffix': ' (Russia)', 'in_country': 'Russia', 'split': 'In Russia: {country} · remote: {remote}',
                   'choose': 'Which profession of the Russian market to follow? Once a week you get its new vacancies and how its demand and skills changed. Just starting out? Follow vacancies for juniors across all professions.'},
        'markets': {'KZ': 'Kazakhstan', 'RU': 'Russia'},
        'per': {'month': '/mo', 'annual': '/yr', 'hour': '/h'},
        'more': 'All vacancies, skills and salaries: {url}',
        'footer': 'Unfollow: /stop',
        'empty': 'No open vacancies for this profession this week.',
        'linked': 'Account linked. A week after an application or an interview with no update, I will ask how it went, and one button updates your tracker. /unlink turns this off.',
        'link_expired': 'This link has expired. Open “My applications” on the site and press “Connect Telegram” again.',
        'unlinked': 'Reminders about applications are off: this chat is no longer linked to your account.',
        'not_linked': 'This chat is not linked to an account.',
        'remind_applied': 'You applied on {day}: <b>{title}</b>{company}. Any answer?',
        'remind_interview': 'Interview, {day}: <b>{title}</b>{company}. How did it go?',
        'a_vacancy': 'a vacancy on {source}', 'my_applications': 'My applications',
        'plan_next': '<b>Plan for {profession}</b>: {done} of {total} steps done.\nNext step: <b>{skill}</b>, about {hours} h{gain}.{pace}',
        'plan_gain': ', the vacancies you could apply to grow by {n}',
        'plan_pace': '\nAt {weekly} h a week the rest of the plan takes about {weeks} wk.',
        'plan_open': 'Open the plan',
        'choices': {'interview': 'Invited to an interview', 'offer': 'Got an offer', 'rejected': 'Rejected', 'no_response': 'No answer, moving on', 'wait': 'Still waiting'},
        'status_names': {'applied': 'Applied', 'interview': 'Interview', 'offer': 'Offer', 'rejected': 'Rejected', 'no_response': 'No answer'},
        'updated': '<b>{title}</b>: {status}. All your applications: {url}',
        'updated_rejected': '<b>{title}</b>: {status}. The reason can be noted on the site; it shows which skills rejections asked for: {url}',
        'waiting': '<b>{title}</b>: still waiting. You can change the status any time: {url}',
        'gone': 'This application is no longer in your tracker.',
        'saved_search_new': 'New vacancies for the saved search “<b>{name}</b>”: {count}.\n{url}',
    },
    'ru': {
        'choose': 'За какой профессией следить? Раз в неделю придут новые вакансии, доступные из Казахстана, и как изменились спрос и навыки. Только начинаете? Следите за вакансиями для джуниоров во всех профессиях.',
        'following': '{name}: подписка оформлена. Дайджест приходит по понедельникам. Другая профессия заменит эту; /stop отписаться.',
        'stopped': 'Подписка отменена, дайджестов больше не будет. /start, чтобы снова выбрать профессию.',
        'not_following': 'Вы ни за какой профессией не следите. /start, чтобы выбрать.',
        'help': '/start выбрать профессию\n/now рынок по вашей профессии сейчас\n/stop отписаться\n/unlink выключить напоминания об откликах\nИли напишите профессию: java, аналитик данных, QA.',
        'title': '<b>{name}</b>: неделя на рынке',
        'open': 'Открыто сейчас: {open} ({change} за 7 дней)',
        'open_short': 'Открыто сейчас: {open}',
        'open_since': 'Открыто сейчас: {open} ({change} с {day})',
        'new_sources': 'С этой недели учитываем {sources}',
        'new': 'Новых за неделю и ещё открыты: {count}',
        'split': 'В Казахстане: {country} · удалённо: {remote}',
        'junior_open': 'Открыты джуниорам: {count}',
        'salary': '<b>Зарплата</b>: медиана {median} {currency} в месяц, средняя половина {p25}–{p75} (по {count} вакансиям)',
        'skills': '<b>Чаще всего требуют</b>: {skills}',
        'rising': '<b>Растут за неделю</b>: {skills}',
        'rising_since': '<b>Растут с {day}</b>: {skills}',
        'show_now': 'Показать сейчас', 'follow': 'Присылать по понедельникам',
        'points': 'п.п.',
        'newest': '<b>Самые новые</b>',
        'juniors': '<b>Для джуниоров</b>',
        'in_country': 'Казахстан', 'remote': 'удалённо',
        'russia': {'suffix': ' (Россия)', 'in_country': 'Россия', 'split': 'В России: {country} · удалённо: {remote}',
                   'choose': 'За какой профессией на рынке России следить? Раз в неделю придут новые вакансии и как изменились спрос и навыки. Только начинаете? Следите за вакансиями для джуниоров во всех профессиях.'},
        'markets': {'KZ': 'Казахстан', 'RU': 'Россия'},
        'per': {'month': '/мес', 'annual': '/год', 'hour': '/час'},
        'more': 'Все вакансии, навыки и зарплаты: {url}',
        'footer': 'Отписаться: /stop',
        'empty': 'На этой неделе открытых вакансий по профессии нет.',
        'linked': 'Аккаунт подключён. Если через неделю после отклика или интервью статус не изменится, я спрошу, чем закончилось, и обновлю трекер одной кнопкой. /unlink выключает напоминания.',
        'link_expired': 'Ссылка устарела. Откройте «Мои отклики» на сайте и нажмите «Подключить Telegram» ещё раз.',
        'unlinked': 'Напоминания об откликах выключены: этот чат больше не связан с аккаунтом.',
        'not_linked': 'Этот чат не связан с аккаунтом.',
        'remind_applied': 'Отклик от {day}: <b>{title}</b>{company}. Ответили?',
        'remind_interview': 'Интервью, {day}: <b>{title}</b>{company}. Чем закончилось?',
        'a_vacancy': 'вакансия с {source}', 'my_applications': 'Мои отклики',
        'plan_next': '<b>План: {profession}</b>. Выполнено шагов: {done} из {total}.\nСледующий шаг: <b>{skill}</b>, около {hours} ч{gain}.{pace}',
        'plan_gain': '; вакансий, куда можно откликнуться, станет больше на {n}',
        'plan_pace': '\nПри {weekly} ч в неделю на остаток плана уйдёт ≈ {weeks} нед.',
        'plan_open': 'Открыть план',
        'choices': {'interview': 'Позвали на интервью', 'offer': 'Есть оффер', 'rejected': 'Отказ', 'no_response': 'Нет ответа, не жду', 'wait': 'Ещё жду'},
        'status_names': {'applied': 'Отправлено', 'interview': 'Интервью', 'offer': 'Оффер', 'rejected': 'Отказ', 'no_response': 'Нет ответа'},
        'updated': '<b>{title}</b>: {status}. Все отклики: {url}',
        'updated_rejected': '<b>{title}</b>: {status}. Причину можно указать на сайте, тогда видно, каких навыков не хватало в отказах: {url}',
        'waiting': '<b>{title}</b>: ждём. Статус можно поменять в любой момент: {url}',
        'gone': 'Этого отклика больше нет в трекере.',
        'saved_search_new': 'Новых вакансий по поиску «<b>{name}</b>»: {count}.\n{url}',
    },
    'kk': {
        'choose': 'Қай мамандықты бақылаймыз? Аптасына бір рет Қазақстаннан қолжетімді жаңа бос орындар және сұраныс пен дағдылардың өзгерісі келеді. Енді бастап жүрсіз бе? Барлық мамандықтағы джуниорларға арналған бос орындарды бақылаңыз.',
        'following': '{name}: жазылым рәсімделді. Дайджест дүйсенбі сайын келеді. Басқа мамандық мұны ауыстырады; /stop жазылымнан шығу.',
        'stopped': 'Жазылым тоқтатылды. /start арқылы мамандықты қайта таңдауға болады.',
        'not_following': 'Сіз ешбір мамандықты бақыламайсыз. Таңдау үшін /start.',
        'help': '/start мамандық таңдау\n/now мамандығыңыздың нарығы қазір\n/stop жазылымнан шығу\n/unlink өтініштер туралы еске салуды өшіру\nНемесе мамандықты жазыңыз: java, деректер аналитигі, QA.',
        'title': '<b>{name}</b>: нарықтағы апта',
        'open': 'Қазір ашық: {open} (7 күнде {change})',
        'open_short': 'Қазір ашық: {open}',
        'open_since': 'Қазір ашық: {open} ({day} күнінен бастап {change})',
        'new_sources': 'Осы аптадан бастап {sources} есепке алынады',
        'new': 'Осы аптада жаңа және әлі ашық: {count}',
        'split': 'Қазақстанда: {country} · қашықтан: {remote}',
        'junior_open': 'Джуниорларға ашық: {count}',
        'salary': '<b>Жалақы</b>: медиана айына {median} {currency}, ортаңғы жартысы {p25}–{p75} ({count} бос орын бойынша)',
        'skills': '<b>Жиі талап етіледі</b>: {skills}',
        'rising': '<b>Осы аптада өсуде</b>: {skills}',
        'rising_since': '<b>{day} күнінен бастап өсуде</b>: {skills}',
        'show_now': 'Қазір көрсету', 'follow': 'Дүйсенбі сайын жіберу',
        'points': 'п.п.',
        'newest': '<b>Ең жаңалары</b>',
        'juniors': '<b>Джуниорларға</b>',
        'in_country': 'Қазақстан', 'remote': 'қашықтан',
        'russia': {'suffix': ' (Ресей)', 'in_country': 'Ресей', 'split': 'Ресейде: {country} · қашықтан: {remote}',
                   'choose': 'Ресей нарығындағы қай мамандықты бақылаймыз? Аптасына бір рет жаңа бос орындар және сұраныс пен дағдылардың өзгерісі келеді. Енді бастап жүрсіз бе? Барлық мамандықтағы джуниорларға арналған бос орындарды бақылаңыз.'},
        'markets': {'KZ': 'Қазақстан', 'RU': 'Ресей'},
        'per': {'month': '/ай', 'annual': '/жыл', 'hour': '/сағ'},
        'more': 'Барлық бос орындар, дағдылар және жалақы: {url}',
        'footer': 'Жазылымнан шығу: /stop',
        'empty': 'Бұл аптада мамандық бойынша ашық бос орын жоқ.',
        'linked': 'Аккаунт қосылды. Өтініштен немесе сұхбаттан кейін бір апта ішінде мәртебе өзгермесе, нәтижесін сұраймын, ал трекер бір батырмамен жаңарады. /unlink еске салуды өшіреді.',
        'link_expired': 'Сілтеменің мерзімі өтті. Сайттағы «Менің өтініштерім» бетін ашып, «Telegram қосу» батырмасын қайта басыңыз.',
        'unlinked': 'Өтініштер туралы еске салу өшірілді: бұл чат енді аккаунтпен байланысты емес.',
        'not_linked': 'Бұл чат аккаунтпен байланыспаған.',
        'remind_applied': 'Өтініш, {day}: <b>{title}</b>{company}. Жауап келді ме?',
        'remind_interview': 'Сұхбат, {day}: <b>{title}</b>{company}. Немен аяқталды?',
        'a_vacancy': '{source} сайтындағы бос орын', 'my_applications': 'Менің өтініштерім',
        'plan_next': '<b>Жоспар: {profession}</b>. Орындалған қадамдар: {done} / {total}.\nКелесі қадам: <b>{skill}</b>, шамамен {hours} сағ{gain}.{pace}',
        'plan_gain': '; өтініш беруге болатын бос орындар саны: +{n}',
        'plan_pace': '\nАптасына {weekly} сағ болса, жоспардың қалғанына ≈ {weeks} апта кетеді.',
        'plan_open': 'Жоспарды ашу',
        'choices': {'interview': 'Сұхбатқа шақырды', 'offer': 'Ұсыныс алдым', 'rejected': 'Бас тарту', 'no_response': 'Жауап жоқ, күтпеймін', 'wait': 'Әлі күтемін'},
        'status_names': {'applied': 'Жіберілді', 'interview': 'Сұхбат', 'offer': 'Ұсыныс', 'rejected': 'Бас тарту', 'no_response': 'Жауап жоқ'},
        'updated': '<b>{title}</b>: {status}. Барлық өтініштер: {url}',
        'updated_rejected': '<b>{title}</b>: {status}. Себебін сайтта көрсетуге болады, сонда бас тартуларда қай дағдылар жетпегені көрінеді: {url}',
        'waiting': '<b>{title}</b>: күтеміз. Мәртебені кез келген уақытта өзгертуге болады: {url}',
        'gone': 'Бұл өтініш трекерде енді жоқ.',
        'saved_search_new': '«<b>{name}</b>» іздеуі бойынша {count} жаңа бос орын.\n{url}',
    },
}


def webhook_secret(token: str) -> str:
    """The secret Telegram sends back in X-Telegram-Bot-Api-Secret-Token, derived from the bot token so that
    no second secret has to be configured."""
    return hmac.new(token.encode(), b'careerflow-telegram-webhook', hashlib.sha256).hexdigest()


def language(code: str | None) -> str:
    """The chat's language from the user's Telegram app: Kazakh, English, otherwise Russian."""
    code = (code or '').lower()[:2]
    return code if code in LANGS else 'ru'


def local_name(followed: str, lang: str) -> str:
    country, profession = followed_market(followed)
    name = LOCAL_NAMES.get(lang, {}).get(profession, profession)
    return name + TEXT[lang]['russia']['suffix'] if country == 'RU' else name


def market_text(lang: str, country: str) -> dict:
    return {**TEXT[lang], **TEXT[lang]['russia']} if country == 'RU' else TEXT[lang]


def keyboard(lang: str, country: str = COUNTRY) -> dict:
    """The professions of one market, juniors first and developers by language last, under a row that switches the market."""
    prefix = RUSSIA_SLUG if country == 'RU' else ''
    markets = [{'text': f'{"✓ " if code == country else ""}{name}', 'callback_data': f'market:{code}'}
               for code, name in TEXT[lang]['markets'].items()]
    names = sorted(PROFESSIONS_BY_SLUG.items(), key=lambda item: local_name(item[1], lang)) + list(LANGUAGES_BY_SLUG.items())
    buttons = [{'text': local_name(name, lang), 'callback_data': f'follow:{prefix}{slug}'} for slug, name in names]
    juniors = [{'text': local_name(JUNIORS, lang), 'callback_data': f'follow:{prefix}{JUNIORS_SLUG}'}]
    return {'inline_keyboard': [markets, juniors, *(buttons[index:index + 2] for index in range(0, len(buttons), 2))]}


def followable(slug: str) -> str | None:
    """The profession (or JUNIORS), with its market, that a /start argument or keyboard button names."""
    slug = slug.strip().lower()
    prefix = RUSSIA if slug.startswith(RUSSIA_SLUG) else ''
    slug = slug.removeprefix(RUSSIA_SLUG)
    name = JUNIORS if slug == JUNIORS_SLUG else PAGES_BY_SLUG.get(slug)
    return prefix + name if name else None


def follow_slug(followed: str) -> str:
    country, profession = followed_market(followed)
    slug = JUNIORS_SLUG if profession == JUNIORS else profession_slug(profession)
    return f'{RUSSIA_SLUG}{slug}' if country == 'RU' else slug


def named(text: str) -> str | None:
    """The profession a message names, in any of the bot's languages, by an alias or a slug."""
    low = ' '.join(text.lower().split())
    if low in {'junior', 'juniors', 'джуниор', 'джуниоры', 'джун', 'стажёр', 'стажер', 'intern'}:
        return JUNIORS
    for names in LOCAL_NAMES.values():
        for name, local in names.items():
            if local.lower() == low:
                return name
    try:
        return resolve_profession(low)
    except ValueError:
        return None


def site_link(origin: str, route: str, lang: str) -> str:
    """A page of the site in the chat's language; English pages have no prefix."""
    if lang == 'en':
        return f'{origin}{route}'
    return f'{origin}/{lang}{route.removeprefix("/") if route.startswith("/#") else route}'


def page_path(followed: str) -> str:
    country, profession = followed_market(followed)
    path = '/juniors' if profession == JUNIORS else f'/professions/{profession_slug(profession)}'
    return f'{path}?country=ru' if country == 'RU' else path


LINK_PREFIX = 'link-'


def link_code_hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


@dataclass
class Store:
    save: Callable[[int, str, str], None]
    delete: Callable[[int], bool]
    # Account link (code hash, chat, language) -> linked; unlink (chat) -> was linked.
    link: Callable[[str, int, str], bool] = lambda code_hash, chat_id, lang: False
    unlink: Callable[[int], bool] = lambda chat_id: False
    # (chat, application id, status or None to only read it) -> the application, or None when it is not the
    # linked account's.
    application: Callable[[int, str, str | None], dict | None] = lambda chat_id, application_id, status: None
    origin: str = ''
    followed: Callable[[int], str | None] = lambda chat_id: None  # what the chat follows
    week: Callable[[str], tuple[dict, list[dict]]] | None = None  # digest_text()'s market and postings, as of today


def handle_update(update: dict, store: Store) -> dict | None:
    """The reply to one Telegram update, as a Bot API method call to return from the webhook; None to stay silent.

    Only private chats are served: the digest is personal and groups would collect everyone's commands."""
    if callback := update.get('callback_query'):
        message = callback.get('message') or {}
        chat = message.get('chat') or {}
        lang = language((callback.get('from') or {}).get('language_code'))
        data = str(callback.get('data') or '')
        if chat.get('type') != 'private':
            return None
        if data.startswith('app:'):
            return _answer_reminder(chat['id'], message.get('message_id'), data, lang, store)
        if data.startswith('market:'):
            country = 'RU' if data == 'market:RU' else COUNTRY
            return {'method': 'editMessageText', 'chat_id': chat['id'], 'message_id': message.get('message_id'),
                    'text': market_text(lang, country)['choose'], 'reply_markup': keyboard(lang, country)}
        if data == 'now':
            return _now(chat['id'], store.followed(chat['id']), lang, store)
        followed = followable(data.partition(':')[2])
        if followed is None:
            return None
        if data.startswith('add:'):  # under a digest, which stays
            return _follow(chat['id'], followed, lang, store)
        return _follow(chat['id'], followed, lang, store, edit=message.get('message_id'))
    message = update.get('message') or {}
    chat = message.get('chat') or {}
    text = str(message.get('text') or '').strip()
    if chat.get('type') != 'private' or not text:
        return None
    lang = language((message.get('from') or {}).get('language_code'))
    if not text.startswith('/'):
        profession = named(text) if len(text) <= 60 else None
        if profession is None:
            return _send(chat['id'], TEXT[lang]['help'])
        russian = (store.followed(chat['id']) or '').startswith(RUSSIA)
        return _now(chat['id'], RUSSIA + profession if russian else profession, lang, store)
    command, _, argument = text.partition(' ')
    command = command.split('@', 1)[0].lower()
    if command == '/start' and argument.strip().startswith(LINK_PREFIX):
        linked = store.link(link_code_hash(argument.strip()[len(LINK_PREFIX):]), chat['id'], lang)
        return _send(chat['id'], TEXT[lang]['linked' if linked else 'link_expired'])
    if command == '/unlink':
        return _send(chat['id'], TEXT[lang]['unlinked' if store.unlink(chat['id']) else 'not_linked'])
    if command == '/start':
        profession = followable(argument)
        if profession:
            return _follow(chat['id'], profession, lang, store)
        return _send(chat['id'], TEXT[lang]['choose'], reply_markup=keyboard(lang))
    if command == '/now':
        return _now(chat['id'], store.followed(chat['id']), lang, store)
    if command == '/stop':
        return _send(chat['id'], TEXT[lang]['stopped' if store.delete(chat['id']) else 'not_following'])
    return _send(chat['id'], TEXT[lang]['help'])


def _follow(chat_id: int, profession: str, lang: str, store: Store, edit: int | None = None) -> dict:
    store.save(chat_id, profession, lang)
    text = TEXT[lang]['following'].format(name=local_name(profession, lang))
    extra = {'reply_markup': _button(TEXT[lang]['show_now'], 'now')} if store.week else {}
    if edit is not None:
        return {'method': 'editMessageText', 'chat_id': chat_id, 'message_id': edit, 'text': text, **extra}
    return _send(chat_id, text, **extra)


def _button(text: str, data: str) -> dict:
    return {'inline_keyboard': [[{'text': text, 'callback_data': data}]]}


def _now(chat_id: int, followed: str | None, lang: str, store: Store) -> dict:
    """The digest as of today; for a profession the chat does not follow, with a button to follow it."""
    if followed is None or store.week is None:
        return _send(chat_id, TEXT[lang]['choose'], reply_markup=keyboard(lang))
    mine = store.followed(chat_id) == followed
    market, postings = store.week(followed)
    text = digest_text(followed, lang, market, postings, store.origin, footer=mine)
    extra = {} if mine else {'reply_markup': _button(TEXT[lang]['follow'], f'add:{follow_slug(followed)}')}
    return _send(chat_id, text, parse_mode='HTML', link_preview_options={'is_disabled': True}, **extra)


def _application_name(item: dict, lang: str) -> str:
    """The title of an application; a single posting of a restricted source is not named in Telegram."""
    return html.escape(item['title'] if shareable(item) else TEXT[lang]['a_vacancy'].format(source=item['source']))


def reminder_message(chat_id: int, item: dict, lang: str, origin: str = '') -> dict:
    """The sendMessage call that asks how an application went, with a button per possible next status."""
    text = TEXT[lang]
    company = f' · {html.escape(item["company"])}' if item.get('company') and shareable(item) else ''
    body = text[f'remind_{item["status"]}'].format(title=_application_name(item, lang), company=company,
                                                   day=short_day(market_day(status_since(item)), lang))
    buttons = [{'text': text['choices'][status], 'callback_data': f'app:{item["id"]}:{status}'}
               for status in (*NEXT[item['status']], 'wait')]
    if origin and not shareable(item):  # which one it is, the site says
        buttons.append({'text': text['my_applications'], 'url': site_link(origin, '/#applications', lang)})
    return _send(chat_id, body, parse_mode='HTML', reply_markup={'inline_keyboard': [[button] for button in buttons]})


def plan_reminder_message(chat_id: int, plan: dict, progress: dict, lang: str, origin: str) -> dict:
    """The sendMessage call with the next step of a learning plan (application.plan_reminders.next_step)."""
    text = TEXT[lang]
    step = progress['step']
    gain = text['plan_gain'].format(n=step['gain']) if step.get('gain') else ''
    weekly = progress.get('weekly_hours')
    pace = text['plan_pace'].format(weekly=weekly, weeks=max(1, -(-progress['hours_left'] // weekly))) if weekly else ''
    profession = str(LOCAL_NAMES.get(lang, {}).get(plan['profession']) or plan['profession'])
    body = text['plan_next'].format(profession=html.escape(profession), done=progress['done'], total=progress['total'],
                                    skill=html.escape(skill_label(step['skill'], lang)), hours=step['hours'], gain=gain, pace=pace)
    button = {'text': text['plan_open'], 'url': site_link(origin, f'/#results/{plan["session_id"]}', lang)}
    return _send(chat_id, body, parse_mode='HTML', reply_markup={'inline_keyboard': [[button]]})


def _answer_reminder(chat_id: int, message_id: int | None, data: str, lang: str, store: Store) -> dict | None:
    _, application_id, status = (data.split(':', 2) + ['', ''])[:3]
    if status != 'wait' and status not in {value for values in NEXT.values() for value in values}:
        return None
    text = TEXT[lang]
    item = store.application(chat_id, application_id, None if status == 'wait' else status)
    url = site_link(store.origin, '/#applications', lang)
    if item is None:
        reply = text['gone']
    else:
        title = _application_name(item, lang)
        key = 'waiting' if status == 'wait' else 'updated_rejected' if status == 'rejected' else 'updated'
        reply = text[key].format(title=title, status=text['status_names'].get(status, ''), url=url)
    return {'method': 'editMessageText', 'chat_id': chat_id, 'message_id': message_id, 'text': reply, 'parse_mode': 'HTML'}


def _send(chat_id: int, text: str, **extra) -> dict:
    return {'method': 'sendMessage', 'chat_id': chat_id, 'text': text, **extra}


def saved_search_url(search: dict, lang: str, origin: str, since: datetime | None = None) -> str:
    """Build the site URL that restores a saved search's filters and highlights postings new since `since`."""
    filters = search.get('filters') or {}
    prefix = f'/{lang}' if lang in ('ru', 'kk') else ''
    query: dict[str, str] = {}
    if (filters.get('country') or 'KZ') != 'KZ':
        query['country'] = str(filters['country']).lower()
    if filters.get('profession'):
        query['profession'] = str(filters['profession'])
    for key in ('place', 'level', 'city', 'work_format', 'eligibility', 'source', 'skill', 'q', 'exclude', 'sort'):
        if filters.get(key):
            query[key] = str(filters[key])
    if filters.get('has_salary'):
        query['has_salary'] = '1'
    if filters.get('fresh_days'):
        query['fresh'] = str(filters['fresh_days'])
    if filters.get('min_salary'):
        query['min_salary'] = str(filters['min_salary'])
    if search.get('id'):
        query['search_id'] = str(search['id'])
    if since is not None:
        query['new_since'] = since.isoformat()
    qs = urlencode(query)
    return f'{origin.rstrip("/")}{prefix}/market{f"?{qs}" if qs else ""}'


def saved_search_message(chat_id: int, search: dict, new_count: int, lang: str, origin: str,
                         since: datetime | None = None) -> dict:
    """Daily saved-search alert: carries ONLY the search name, new count and site URL (never hh vacancy titles)."""
    code = lang if lang in TEXT else 'ru'
    url = saved_search_url(search, code, origin, since)
    body = TEXT[code]['saved_search_new'].format(
        name=html.escape(str(search.get('name') or '')[:80]),
        count=_count(new_count),
        url=html.escape(url, quote=True),
    )
    return _send(chat_id, body, parse_mode='HTML', disable_web_page_preview=True)


def _count(value: int) -> str:
    return f'{value:,}'.replace(',', '\u202f')


def short_day(day: date, lang: str) -> str:
    return day.strftime('%d %b') if lang == 'en' else day.strftime('%d.%m')


def digest_text(profession: str, lang: str, market: dict, new_postings: list[dict], origin: str, footer: bool = True) -> str:
    """HTML for Telegram. `market`: application.market_history.build() for the last 7 days, optionally with
    'junior_open' (open postings open to juniors), 'junior_postings' (the newest of them) and 'salary'
    (application.profession_pages.salary_summary() of the open postings); `new_postings`: postings first seen in
    those days, newest first."""
    country = followed_market(profession)[0]
    text = market_text(lang, country)
    name = html.escape(local_name(profession, lang))
    lines = [text['title'].format(name=name), '']
    snapshot = market.get('snapshot') or {}
    open_now = snapshot.get('open', 0)
    if not open_now and not new_postings:
        lines.append(text['empty'])
    else:
        added_sources = market.get('new_sources') or []
        change = week_change(market)
        since = compared_since(market)
        if change is not None and since:
            lines.append(text['open_since'].format(open=_count(open_now), change=_signed(change), day=short_day(since, lang)))
        elif change is not None:
            lines.append(text['open'].format(open=_count(open_now), change=_signed(change)))
        else:
            lines.append(text['open_short'].format(open=_count(open_now)))
        if added_sources:
            names = ', '.join(html.escape(source_label(source, country)) for source in added_sources)
            lines.append(text['new_sources'].format(sources=names))
        if open_now:
            lines.append(text['split'].format(country=_count(snapshot.get('country', 0)), remote=_count(snapshot.get('remote', 0))))
        if market.get('junior_open'):
            lines.append(text['junior_open'].format(count=_count(market['junior_open'])))
        lines.append(text['new'].format(count=_count(len(new_postings))))
        facts = []
        groups = (market.get('salary') or {}).get('groups') or []
        if groups:
            group = groups[0]
            facts.append(text['salary'].format(median=_count(group['median']), currency=html.escape(group['currency']),
                                               p25=_count(group['p25']), p75=_count(group['p75']), count=_count(group['count'])))
        skills = market.get('skills') or []
        if skills:
            shown = ', '.join(f'{html.escape(skill_label(row["skill"], lang))} {round(row["share"] * 100)}%' for row in skills[:SKILLS_SHOWN])
            facts.append(text['skills'].format(skills=shown))
        if not added_sources:
            rising = sorted((row for row in skills if row.get('change', 0) >= RISING_MIN), key=lambda row: -row['change'])
            if rising:
                shown = ', '.join(f'{html.escape(skill_label(row["skill"], lang))} +{round(row["change"] * 100)} {text["points"]}'
                                  for row in rising[:RISING_SHOWN])
                since = compared_since(market, 'skills_compared_from')
                facts.append(text['rising_since'].format(skills=shown, day=short_day(since, lang)) if since
                             else text['rising'].format(skills=shown))
        if facts:
            lines += ['', *facts]
        # Counts include every source; single postings only from sources that allow passing them on (hh does not).
        newest = [posting for posting in new_postings if shareable(posting)][:NEW_SHOWN]
        if newest:
            lines += ['', text['newest'], *(_posting(posting, text, country) for posting in newest)]
        shown_urls = {posting.get('url') for posting in newest}
        juniors = [posting for posting in market.get('junior_postings') or []
                   if posting.get('url') not in shown_urls and shareable(posting)]
        if juniors:
            lines += ['', text['juniors'], *(_posting(posting, text, country) for posting in juniors[:JUNIOR_SHOWN])]
    lines += ['', text['more'].format(url=site_link(origin, page_path(profession), lang)), *([text['footer']] if footer else [])]
    return '\n'.join(lines)


def _signed(value: int) -> str:
    return f'{"+" if value > 0 else ""}{_count(value)}'


def _posting(posting: dict, text: dict, country: str = COUNTRY) -> str:
    """One line: linked title, company, where it is and the salary it states."""
    title = html.escape(str(posting.get('title') or '')[:120])
    url = html.escape(str(posting.get('url') or ''), quote=True)
    link = f'<a href="{url}">{title}</a>' if url.startswith('https://') else title
    parts = [link]
    if posting.get('company'):
        parts.append(html.escape(str(posting['company'])[:80]))
    # Postings of a market are either located there or remote (application.market_history.segment).
    parts.append(text['in_country'] if posting.get('location_country') == country else text['remote'])
    salary = _salary(posting, text)
    if salary:
        parts.append(salary)
    return '• ' + ' · '.join(parts)


def _salary(posting: dict, text: dict) -> str | None:
    values = [value for value in (posting.get('salary_min'), posting.get('salary_max')) if value and value > 0]
    if not values or not posting.get('salary_currency'):
        return None
    amount = _count(values[0]) if len(set(values)) == 1 else f'{_count(min(values))}–{_count(max(values))}'
    period = text['per'].get(str(posting.get('salary_period') or '').lower(), '')
    return f'{amount} {html.escape(str(posting["salary_currency"]).upper())}{period}'


# The bot's own profile: the description on the empty chat before Start (up to 512 characters), the short
# description on its profile page (up to 120) and the command hints. Telegram shows the version for the user's app
# language and the default (None, Russian) otherwise. ingestion/telegram_digest.py sets them through the Bot API.
PROFILE = {
    None: {
        'description': (
            'Следите за IT-профессией без лишнего шума.\n\n'
            'Каждый понедельник — карточка рынка по выбранной профессии:\n'
            '• сколько вакансий открыто и как это изменилось за неделю\n'
            '• в Казахстане, удалённо и для джуниоров\n'
            '• какие навыки требуют чаще всего и какие растут\n'
            '• зарплаты из вакансий\n'
            '• новые вакансии со ссылками\n\n'
            'Рынок Казахстана или России, на выбор. Данные собираются каждый день.\n\n'
            '/start — выбрать профессию\n/now — рынок сейчас\n/stop — отписаться'),
        'short': 'Еженедельная карточка IT-рынка Казахстана или России: вакансии, навыки, зарплаты по вашей профессии. careerflow.live',
        'commands': {'start': 'выбрать профессию', 'now': 'рынок по вашей профессии сейчас', 'stop': 'отписаться от дайджеста'},
    },
    'en': {
        'description': (
            'Follow one IT profession without the noise.\n\n'
            'Every Monday, a market card for the profession you choose:\n'
            '• how many vacancies are open and how that changed in a week\n'
            '• in Kazakhstan, remote and open to juniors\n'
            '• the skills asked for most and the ones rising\n'
            '• salaries stated in postings\n'
            '• new vacancies with links\n\n'
            'The market of Kazakhstan or Russia, as you choose. Collected every day.\n\n'
            '/start — choose a profession\n/now — the market now\n/stop — unsubscribe'),
        'short': "A weekly card of the IT job market in Kazakhstan or Russia: vacancies, skills, salaries for your role. careerflow.live",
        'commands': {'start': 'choose a profession', 'now': 'the market of your profession now', 'stop': 'unsubscribe from the digest'},
    },
    'kk': {
        'description': (
            'IT мамандығын артық шусыз бақылаңыз.\n\n'
            'Әр дүйсенбі сайын таңдаған мамандық бойынша нарық карточкасы:\n'
            '• қанша бос орын ашық және апта ішінде қалай өзгерді\n'
            '• Қазақстанда, қашықтан және джуниорларға\n'
            '• қандай дағдылар жиі талап етіледі және қайсысы өсуде\n'
            '• бос орындардағы жалақы\n'
            '• сілтемелері бар жаңа бос орындар\n\n'
            'Қазақстан немесе Ресей нарығы, таңдауыңызша. Деректер күн сайын жиналады.\n\n'
            '/start — мамандық таңдау\n/now — нарық қазір\n/stop — жазылымды тоқтату'),
        'short': 'Қазақстан не Ресей IT нарығының апталық карточкасы: мамандығыңыз бойынша бос орындар, дағдылар, жалақы. careerflow.live',
        'commands': {'start': 'мамандық таңдау', 'now': 'мамандығыңыздың нарығы қазір', 'stop': 'дайджесттен шығу'},
    },
}
