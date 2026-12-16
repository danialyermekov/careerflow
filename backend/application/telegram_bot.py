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
import re
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import quote

from ingestion.classify import PROFESSION_RULES

LANGS = ('ru', 'kk', 'en')
NEW_SHOWN = 5
SKILLS_SHOWN = 5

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
    'rest api': 'REST API', 'html': 'HTML', 'css': 'CSS', 'go': 'Go', 'mysql': 'MySQL', 'etl': 'ETL', 'nlp': 'NLP',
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
        'new': 'New postings in 7 days: {count}',
        'skills': 'Asked for most often: {skills}',
        'newest': 'Newest:',
        'more': 'All vacancies: {url}',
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
        'new': 'Новых вакансий за 7 дней: {count}',
        'skills': 'Чаще всего требуют: {skills}',
        'newest': 'Самые новые:',
        'more': 'Все вакансии: {url}',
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
        'new': '7 күндегі жаңа бос орындар: {count}',
        'skills': 'Жиі талап етіледі: {skills}',
        'newest': 'Ең жаңалары:',
        'more': 'Барлық бос орындар: {url}',
        'footer': 'Жазылымнан шығу: /stop',
        'empty': 'Бұл аптада мамандық бойынша ашық бос орын жоқ.',
    },
}


def profession_slug(name: str) -> str:
    """'UI/UX Designer' -> 'ui-ux-designer'; the same rule as the site's profession addresses."""
    return re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')


PROFESSIONS_BY_SLUG = {profession_slug(name): name for name, _ in PROFESSION_RULES}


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
    """HTML for Telegram. `market`: application.market_history.build() for the last 7 days; `new_postings`: postings
    first seen in those days, newest first."""
    text = TEXT[lang]
    name = html.escape(local_name(profession, lang))
    lines = [text['title'].format(name=name), '']
    series = market.get('series') or []
    open_now = market.get('snapshot', {}).get('open', 0)
    if not open_now and not new_postings:
        lines.append(text['empty'])
    else:
        counted = [point for point in series if not point.get('reconstructed')]
        if len(counted) >= 2:
            change = counted[-1]['open'] - counted[0]['open']
            lines.append(text['open'].format(open=_count(open_now), change=f'{"+" if change > 0 else ""}{_count(change)}'))
        else:
            lines.append(text['open_short'].format(open=_count(open_now)))
        lines.append(text['new'].format(count=_count(len(new_postings))))
        skills = market.get('skills') or []
        if skills:
            shown = ', '.join(f'{html.escape(skill_label(row["skill"]))} {round(row["share"] * 100)}%' for row in skills[:SKILLS_SHOWN])
            lines.append(text['skills'].format(skills=shown))
        if new_postings:
            lines += ['', text['newest']]
            for posting in new_postings[:NEW_SHOWN]:
                title = html.escape(str(posting.get('title') or '')[:120])
                url = html.escape(str(posting.get('url') or ''), quote=True)
                company = html.escape(str(posting.get('company') or '')[:80])
                link = f'<a href="{url}">{title}</a>' if url.startswith('https://') else title
                lines.append(f'• {link}{", " + company if company else ""}')
    lines += ['', text['more'].format(url=f'{origin}/market?profession={quote(profession)}'), text['footer']]
    return '\n'.join(lines)
