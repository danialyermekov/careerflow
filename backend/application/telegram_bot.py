"""The Telegram bot behind the weekly digest: following a profession, unfollowing and the digest text.

A chat follows one profession. The site's "Follow in Telegram" link opens the bot with /start <slug>; /start alone
shows a keyboard of professions; /stop unfollows. Replies go back in the webhook's own response (Telegram calls
the method named in it), so answering a command needs no request from the server to Telegram.

The digest describes the last 7 days for the followed profession: vacancies open now and their change, new
postings with links, and the skills asked for most often. It is sent by ingestion/telegram_digest.py.
"""
import hashlib
import hmac
import html
from collections.abc import Callable
from dataclasses import dataclass

from application.profession_pages import PROFESSIONS_BY_SLUG, profession_slug
from domain.postings import shareable

LANGS = ('ru', 'kk', 'en')
COUNTRY = 'KZ'
NEW_SHOWN = 5
JUNIOR_SHOWN = 3
SKILLS_SHOWN = 5
RISING_SHOWN = 3
RISING_MIN = 0.01  # a skill counts as rising when its share grew by at least one percentage point

LOCAL_NAMES = {
    'ru': {
        'Data Scientist': 'Специалист по Data Science', 'Data Analyst': 'Аналитик данных', 'Data Engineer': 'Инженер данных',
        'Business Analyst': 'Бизнес-аналитик', 'Machine Learning Engineer': 'ML-инженер', 'Software Engineer': 'Инженер-программист',
        'Cloud Engineer': 'Облачный инженер', 'Backend Developer': 'Бэкенд-разработчик', 'Frontend Developer': 'Фронтенд-разработчик',
        'Full-stack Developer': 'Fullstack-разработчик', 'Mobile Developer': 'Мобильный разработчик', 'QA Engineer': 'QA-инженер',
        '1C Developer': 'Программист 1С', 'Security Engineer': 'Специалист по информационной безопасности',
        'System Administrator': 'Системный администратор', 'IT Support Specialist': 'Специалист техподдержки',
        'Solutions Architect': 'Архитектор решений', 'Product Manager': 'Продакт-менеджер', 'Project Manager': 'Проджект-менеджер',
        'UI/UX Designer': 'UI/UX-дизайнер',
    },
    'kk': {
        'Data Scientist': 'Data Science маманы', 'Data Analyst': 'Деректер аналитигі', 'Data Engineer': 'Деректер инженері',
        'Business Analyst': 'Бизнес-аналитик', 'Machine Learning Engineer': 'ML инженері', 'Software Engineer': 'Бағдарламалық инженер',
        'Cloud Engineer': 'Бұлттық инженер', 'Backend Developer': 'Бэкенд-әзірлеуші', 'Frontend Developer': 'Фронтенд-әзірлеуші',
        'Full-stack Developer': 'Fullstack-әзірлеуші', 'Mobile Developer': 'Мобильді әзірлеуші', 'QA Engineer': 'QA инженері',
        '1C Developer': '1С бағдарламашысы', 'Security Engineer': 'Ақпараттық қауіпсіздік маманы',
        'System Administrator': 'Жүйелік әкімші', 'IT Support Specialist': 'Техникалық қолдау маманы',
        'Solutions Architect': 'Шешімдер сәулетшісі', 'Product Manager': 'Өнім менеджері', 'Project Manager': 'Жоба менеджері',
        'UI/UX Designer': 'UI/UX дизайнері',
    },
}

SKILL_LABELS = {
    'sql': 'SQL', 'aws': 'AWS', 'gcp': 'GCP', 'llm': 'LLM', 'dbt': 'dbt', 'php': 'PHP', 'c#': 'C#', 'c++': 'C++',
    'powerbi': 'Power BI', 'power bi': 'Power BI', 'react.js': 'React', 'vue.js': 'Vue', 'node.js': 'Node.js',
    'postgresql': 'PostgreSQL', 'javascript': 'JavaScript', 'typescript': 'TypeScript', 'ci/cd': 'CI/CD', 'ios': 'iOS',
    'rest api': 'REST API', 'rag': 'RAG', 'numpy': 'NumPy', 'pytorch': 'PyTorch', 'tensorflow': 'TensorFlow', 'scikit-learn': 'scikit-learn', 'fastapi': 'FastAPI', 'graphql': 'GraphQL', 'api': 'API', 'ml': 'ML', 'ai': 'AI', 'nosql': 'NoSQL', 'html': 'HTML', 'css': 'CSS', 'go': 'Go', 'mysql': 'MySQL', 'etl': 'ETL', 'nlp': 'NLP',
}

TEXT = {
    'en': {
        'choose': 'Which profession to follow? Once a week you get its new vacancies open to Kazakhstan and how its demand and skills changed.',
        'following': '{name}: subscribed. The digest comes on Mondays. Another profession replaces this one; /stop unfollows.',
        'stopped': 'Unfollowed. No more digests; /start to follow a profession again.',
        'not_following': 'You do not follow a profession. /start to choose one.',
        'help': '/start choose a profession\n/stop unfollow',
        'title': '<b>{name}</b>: the week on the market',
        'open': 'Open now: {open} ({change} in 7 days)',
        'open_short': 'Open now: {open}',
        'new': 'New this week and still open: {count}',
        'split': 'In Kazakhstan: {country} · remote: {remote}',
        'junior_open': 'Open to juniors: {count}',
        'salary': '<b>Salary</b>: median {median} {currency} a month, middle half {p25}–{p75} (from {count} postings)',
        'skills': '<b>Skills asked for</b>: {skills}',
        'rising': '<b>Rising this week</b>: {skills}',
        'points': 'pp',
        'newest': '<b>Newest</b>',
        'juniors': '<b>Open to juniors</b>',
        'in_country': 'Kazakhstan', 'remote': 'remote',
        'per': {'month': '/mo', 'annual': '/yr', 'hour': '/h'},
        'more': 'All vacancies, skills and salaries: {url}',
        'footer': 'Unfollow: /stop',
        'empty': 'No open vacancies for this profession this week.',
    },
    'ru': {
        'choose': 'За какой профессией следить? Раз в неделю придут новые вакансии, доступные из Казахстана, и как изменились спрос и навыки.',
        'following': '{name}: подписка оформлена. Дайджест приходит по понедельникам. Другая профессия заменит эту; /stop отписаться.',
        'stopped': 'Подписка отменена, дайджестов больше не будет. /start, чтобы снова выбрать профессию.',
        'not_following': 'Вы ни за какой профессией не следите. /start, чтобы выбрать.',
        'help': '/start выбрать профессию\n/stop отписаться',
        'title': '<b>{name}</b>: неделя на рынке',
        'open': 'Открыто сейчас: {open} ({change} за 7 дней)',
        'open_short': 'Открыто сейчас: {open}',
        'new': 'Новых за неделю и ещё открыты: {count}',
        'split': 'В Казахстане: {country} · удалённо: {remote}',
        'junior_open': 'Открыты джуниорам: {count}',
        'salary': '<b>Зарплата</b>: медиана {median} {currency} в месяц, средняя половина {p25}–{p75} (по {count} вакансиям)',
        'skills': '<b>Чаще всего требуют</b>: {skills}',
        'rising': '<b>Растут за неделю</b>: {skills}',
        'points': 'п.п.',
        'newest': '<b>Самые новые</b>',
        'juniors': '<b>Для джуниоров</b>',
        'in_country': 'Казахстан', 'remote': 'удалённо',
        'per': {'month': '/мес', 'annual': '/год', 'hour': '/час'},
        'more': 'Все вакансии, навыки и зарплаты: {url}',
        'footer': 'Отписаться: /stop',
        'empty': 'На этой неделе открытых вакансий по профессии нет.',
    },
    'kk': {
        'choose': 'Қай мамандықты бақылаймыз? Аптасына бір рет Қазақстаннан қолжетімді жаңа бос орындар және сұраныс пен дағдылардың өзгерісі келеді.',
        'following': '{name}: жазылым рәсімделді. Дайджест дүйсенбі сайын келеді. Басқа мамандық мұны ауыстырады; /stop жазылымнан шығу.',
        'stopped': 'Жазылым тоқтатылды. /start арқылы мамандықты қайта таңдауға болады.',
        'not_following': 'Сіз ешбір мамандықты бақыламайсыз. Таңдау үшін /start.',
        'help': '/start мамандық таңдау\n/stop жазылымнан шығу',
        'title': '<b>{name}</b>: нарықтағы апта',
        'open': 'Қазір ашық: {open} (7 күнде {change})',
        'open_short': 'Қазір ашық: {open}',
        'new': 'Осы аптада жаңа және әлі ашық: {count}',
        'split': 'Қазақстанда: {country} · қашықтан: {remote}',
        'junior_open': 'Джуниорларға ашық: {count}',
        'salary': '<b>Жалақы</b>: медиана айына {median} {currency}, ортаңғы жартысы {p25}–{p75} ({count} бос орын бойынша)',
        'skills': '<b>Жиі талап етіледі</b>: {skills}',
        'rising': '<b>Осы аптада өсуде</b>: {skills}',
        'points': 'п.п.',
        'newest': '<b>Ең жаңалары</b>',
        'juniors': '<b>Джуниорларға</b>',
        'in_country': 'Қазақстан', 'remote': 'қашықтан',
        'per': {'month': '/ай', 'annual': '/жыл', 'hour': '/сағ'},
        'more': 'Барлық бос орындар, дағдылар және жалақы: {url}',
        'footer': 'Жазылымнан шығу: /stop',
        'empty': 'Бұл аптада мамандық бойынша ашық бос орын жоқ.',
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


def local_name(profession: str, lang: str) -> str:
    return LOCAL_NAMES.get(lang, {}).get(profession, profession)


def skill_label(skill: str) -> str:
    return SKILL_LABELS.get(skill.lower(), skill[:1].upper() + skill[1:])


def keyboard(lang: str) -> dict:
    names = sorted(PROFESSIONS_BY_SLUG.items(), key=lambda item: local_name(item[1], lang))
    buttons = [{'text': local_name(name, lang), 'callback_data': f'follow:{slug}'} for slug, name in names]
    return {'inline_keyboard': [buttons[index:index + 2] for index in range(0, len(buttons), 2)]}


@dataclass
class Store:
    save: Callable[[int, str, str], None]
    delete: Callable[[int], bool]


def handle_update(update: dict, store: Store) -> dict | None:
    """The reply to one Telegram update, as a Bot API method call to return from the webhook; None to stay silent.

    Only private chats are served: the digest is personal and groups would collect everyone's commands."""
    if callback := update.get('callback_query'):
        message = callback.get('message') or {}
        chat = message.get('chat') or {}
        lang = language((callback.get('from') or {}).get('language_code'))
        slug = str(callback.get('data') or '').removeprefix('follow:')
        if chat.get('type') != 'private' or slug not in PROFESSIONS_BY_SLUG:
            return None
        return _follow(chat['id'], PROFESSIONS_BY_SLUG[slug], lang, store, edit=message.get('message_id'))
    message = update.get('message') or {}
    chat = message.get('chat') or {}
    text = str(message.get('text') or '').strip()
    if chat.get('type') != 'private' or not text.startswith('/'):
        return None
    lang = language((message.get('from') or {}).get('language_code'))
    command, _, argument = text.partition(' ')
    command = command.split('@', 1)[0].lower()
    if command == '/start':
        profession = PROFESSIONS_BY_SLUG.get(argument.strip().lower())
        if profession:
            return _follow(chat['id'], profession, lang, store)
        return _send(chat['id'], TEXT[lang]['choose'], reply_markup=keyboard(lang))
    if command == '/stop':
        return _send(chat['id'], TEXT[lang]['stopped' if store.delete(chat['id']) else 'not_following'])
    return _send(chat['id'], TEXT[lang]['help'])


def _follow(chat_id: int, profession: str, lang: str, store: Store, edit: int | None = None) -> dict:
    store.save(chat_id, profession, lang)
    text = TEXT[lang]['following'].format(name=local_name(profession, lang))
    if edit is not None:
        return {'method': 'editMessageText', 'chat_id': chat_id, 'message_id': edit, 'text': text}
    return _send(chat_id, text)


def _send(chat_id: int, text: str, **extra) -> dict:
    return {'method': 'sendMessage', 'chat_id': chat_id, 'text': text, **extra}


def _count(value: int) -> str:
    return f'{value:,}'.replace(',', '\u202f')


def digest_text(profession: str, lang: str, market: dict, new_postings: list[dict], origin: str) -> str:
    """HTML for Telegram. `market`: application.market_history.build() for the last 7 days, optionally with
    'junior_open' (open postings open to juniors), 'junior_postings' (the newest of them) and 'salary'
    (application.profession_pages.salary_summary() of the open postings); `new_postings`: postings first seen in
    those days, newest first."""
    text = TEXT[lang]
    name = html.escape(local_name(profession, lang))
    lines = [text['title'].format(name=name), '']
    series = market.get('series') or []
    snapshot = market.get('snapshot') or {}
    open_now = snapshot.get('open', 0)
    if not open_now and not new_postings:
        lines.append(text['empty'])
    else:
        counted = [point for point in series if not point.get('reconstructed')]
        if len(counted) >= 2:
            change = counted[-1]['open'] - counted[0]['open']
            lines.append(text['open'].format(open=_count(open_now), change=_signed(change)))
        else:
            lines.append(text['open_short'].format(open=_count(open_now)))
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
            shown = ', '.join(f'{html.escape(skill_label(row["skill"]))} {round(row["share"] * 100)}%' for row in skills[:SKILLS_SHOWN])
            facts.append(text['skills'].format(skills=shown))
        rising = sorted((row for row in skills if row.get('change', 0) >= RISING_MIN), key=lambda row: -row['change'])
        if rising:
            shown = ', '.join(f'{html.escape(skill_label(row["skill"]))} +{round(row["change"] * 100)} {text["points"]}'
                              for row in rising[:RISING_SHOWN])
            facts.append(text['rising'].format(skills=shown))
        if facts:
            lines += ['', *facts]
        # Counts include every source; single postings only from sources that allow passing them on (hh does not).
        newest = [posting for posting in new_postings if shareable(posting)][:NEW_SHOWN]
        if newest:
            lines += ['', text['newest'], *(_posting(posting, text) for posting in newest)]
        shown_urls = {posting.get('url') for posting in newest}
        juniors = [posting for posting in market.get('junior_postings') or []
                   if posting.get('url') not in shown_urls and shareable(posting)]
        if juniors:
            lines += ['', text['juniors'], *(_posting(posting, text) for posting in juniors[:JUNIOR_SHOWN])]
    lines += ['', text['more'].format(url=f'{origin}/professions/{profession_slug(profession)}'), text['footer']]
    return '\n'.join(lines)


def _signed(value: int) -> str:
    return f'{"+" if value > 0 else ""}{_count(value)}'


def _posting(posting: dict, text: dict) -> str:
    """One line: linked title, company, where it is and the salary it states."""
    title = html.escape(str(posting.get('title') or '')[:120])
    url = html.escape(str(posting.get('url') or ''), quote=True)
    link = f'<a href="{url}">{title}</a>' if url.startswith('https://') else title
    parts = [link]
    if posting.get('company'):
        parts.append(html.escape(str(posting['company'])[:80]))
    # Postings open to Kazakhstan are either located there or remote (application.market_history.segment).
    parts.append(text['in_country'] if posting.get('location_country') == COUNTRY else text['remote'])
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
            'Считаем только вакансии, на которые можно откликнуться из Казахстана. Данные собираются каждый день.\n\n'
            '/start — выбрать профессию\n/stop — отписаться'),
        'short': 'Еженедельная карточка IT-рынка Казахстана: вакансии, навыки, зарплаты по вашей профессии. careerflow.live',
        'commands': {'start': 'выбрать профессию', 'stop': 'отписаться от дайджеста'},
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
            'Only vacancies you can apply to from Kazakhstan are counted. Collected every day.\n\n'
            '/start — choose a profession\n/stop — unsubscribe'),
        'short': "A weekly card of Kazakhstan's IT job market: vacancies, skills and salaries for your profession. careerflow.live",
        'commands': {'start': 'choose a profession', 'stop': 'unsubscribe from the digest'},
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
            'Тек Қазақстаннан өтінім беруге болатын бос орындар саналады. Деректер күн сайын жиналады.\n\n'
            '/start — мамандық таңдау\n/stop — жазылымды тоқтату'),
        'short': 'Қазақстанның IT нарығының апталық карточкасы: мамандығыңыз бойынша бос орындар, дағдылар, жалақы. careerflow.live',
        'commands': {'start': 'мамандық таңдау', 'stop': 'дайджесттен шығу'},
    },
}
