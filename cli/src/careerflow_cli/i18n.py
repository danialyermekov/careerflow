"""Three-language UI strings (en, ru, kk) for the CareerFlow CLI and TUI."""
from datetime import date

TEXT: dict[str, dict[str, object]] = {
    'en': {
        'tabs': {'market': 'MARKET', 'juniors': 'JUNIORS', 'vacancies': 'VACANCIES', 'match': 'MATCH'},
        'tabs_short': {'market': 'Mkt', 'juniors': 'Jun', 'vacancies': 'Vac', 'match': 'Mat'},
        'keys': {
            'market': 'Market', 'juniors': 'Juniors', 'vacancies': 'Vacancies', 'match': 'Match',
            'open': 'Open URL', 'exp': '1-3 yrs', 'telegram': 'Telegram', 'search': 'Search',
            'lang': 'Lang', 'help': 'Help', 'refresh': 'Refresh', 'quit': 'Quit',
        },
        'all_professions': 'All professions',
        'all_places': 'All places', 'kz': 'KZ', 'remote': 'Remote', 'junior': 'Junior',
        'juniors_only': 'Juniors only', 'plus_1_3': 'Plus 1-3 yrs',
        'salary_only': 'With salary', 'load_more': 'Load more', 'clear_prof': 'All roles',
        'sort_date': 'Sort: Date', 'sort_salary': 'Sort: Salary', 'sort_match': 'Sort: Match',
        'prof_placeholder': 'Filter professions... (Esc to leave)',
        'vac_placeholder': 'Filter loaded postings... (Esc to leave)',
        'match_placeholder': 'Your skills, comma-separated... (Esc to leave)',
        'open_now': 'Open now', 'in_kz': 'In KZ', 'median_salary': 'Median / mo', 'professions': 'Professions',
        'open_juniors': 'Open to juniors', 'open_juniors_plus': 'Juniors + 1-3 yrs',
        'one_to_three': '1-3 yrs on hh.kz', 'select_role': 'select a role',
        'updated': 'upd {day}', 'open_btn': 'Open original posting (o)', 'telegram_btn': 'Open Telegram bot (t)',
        'no_vacancies': 'No loaded postings match these filters.',
        'match_hint': 'Enter your skills above or pick a preset to run live matching via careerflow.live.',
        'help_title': 'CAREERFLOW TERMINAL · KEYBOARD SHORTCUTS',
        'help_body': (
            '  1 / 2 / 3 / 4     Switch tabs (Market, Juniors, Vacancies, Match)\n'
            '  j / k or ↑ / ↓    Move row cursor in the active table\n'
            '  Enter             Select profession or submit skills\n'
            '  /                 Focus search / skills input\n'
            '  Esc               Leave input back to table (or close dialog)\n'
            '  o                 Open selected posting / profession / course URL\n'
            '  e                 Toggle 1-3 years experience (on Juniors tab)\n'
            '  t                 Open @careerflow_live_bot digest (on Juniors tab)\n'
            '  l                 Switch interface language (EN / RU / KK)\n'
            '  r                 Clear cache and refresh live data\n'
            '  ?                 Toggle this help screen\n'
            '  q                 Quit\n\n'
            'CLI commands:\n'
            '  careerflow market | juniors | vacancies | match\n'
            '  careerflow professions | profession | learn | config'
        ),
        'months': ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'),
    },
    'ru': {
        'tabs': {'market': 'РЫНОК', 'juniors': 'ДЖУНИОРЫ', 'vacancies': 'ВАКАНСИИ', 'match': 'ПОДБОР'},
        'tabs_short': {'market': 'Рын', 'juniors': 'Джун', 'vacancies': 'Вак', 'match': 'Подб'},
        'keys': {
            'market': 'Рынок', 'juniors': 'Джуниоры', 'vacancies': 'Вакансии', 'match': 'Подбор',
            'open': 'Открыть', 'exp': '1-3 года', 'telegram': 'Telegram', 'search': 'Поиск',
            'lang': 'Язык', 'help': 'Справка', 'refresh': 'Обновить', 'quit': 'Выход',
        },
        'all_professions': 'Все профессии',
        'all_places': 'Все места', 'kz': 'КЗ', 'remote': 'Удалённо', 'junior': 'Джуниор',
        'juniors_only': 'Только джуниоры', 'plus_1_3': 'Плюс 1-3 года',
        'salary_only': 'С зарплатой', 'load_more': 'Ещё', 'clear_prof': 'Все профессии',
        'sort_date': 'Сорт.: Дата', 'sort_salary': 'Сорт.: Зарплата', 'sort_match': 'Сорт.: Навыки',
        'prof_placeholder': 'Фильтр профессий... (Esc — назад)',
        'vac_placeholder': 'Поиск по загруженным... (Esc — назад)',
        'match_placeholder': 'Ваши навыки через запятую... (Esc — назад)',
        'open_now': 'Открыто', 'in_kz': 'В КЗ', 'median_salary': 'Медиана / мес', 'professions': 'Профессий',
        'open_juniors': 'Для джуниоров', 'open_juniors_plus': 'Джуны + 1-3 г.',
        'one_to_three': '1-3 года на hh', 'select_role': 'выберите роль',
        'updated': 'обн. {day}', 'open_btn': 'Открыть вакансию (o)', 'telegram_btn': 'Открыть бота в Telegram (t)',
        'no_vacancies': 'Среди загруженных вакансий совпадений нет.',
        'match_hint': 'Введите навыки выше или выберите пресет для подбора на живых вакансиях careerflow.live.',
        'help_title': 'CAREERFLOW TERMINAL · ГОРЯЧИЕ КЛАВИШИ',
        'help_body': (
            '  1 / 2 / 3 / 4     Вкладки (Рынок, Джуниоры, Вакансии, Подбор)\n'
            '  j / k или ↑ / ↓   Навигация по строкам таблицы\n'
            '  Enter             Выбрать профессию или запустить подбор\n'
            '  /                 Перейти в поиск / поле навыков\n'
            '  Esc               Выйти из поля ввода к таблице (или закрыть окно)\n'
            '  o                 Открыть ссылку на вакансию / профессию / курс\n'
            '  e                 Переключить опыт 1-3 года (на вкладке Джуниоры)\n'
            '  t                 Открыть дайджест в Telegram (на вкладке Джуниоры)\n'
            '  l                 Переключить язык интерфейса (EN / RU / KK)\n'
            '  r                 Сбросить кэш и обновить данные с сервера\n'
            '  ?                 Показать или скрыть эту справку\n'
            '  q                 Выйти\n\n'
            'Команды CLI:\n'
            '  careerflow market | juniors | vacancies | match\n'
            '  careerflow professions | profession | learn | config'
        ),
        'months': ('янв', 'фев', 'мар', 'апр', 'мая', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'),
    },
    'kk': {
        'tabs': {'market': 'НАРЫҚ', 'juniors': 'ДЖУНИОРЛАР', 'vacancies': 'БОС ОРЫН', 'match': 'ІРІКТЕУ'},
        'tabs_short': {'market': 'Нар', 'juniors': 'Джун', 'vacancies': 'Орын', 'match': 'Ірік'},
        'keys': {
            'market': 'Нарық', 'juniors': 'Джуниор', 'vacancies': 'Орындар', 'match': 'Іріктеу',
            'open': 'Ашу', 'exp': '1-3 жыл', 'telegram': 'Telegram', 'search': 'Іздеу',
            'lang': 'Тіл', 'help': 'Анықтама', 'refresh': 'Жаңарту', 'quit': 'Шығу',
        },
        'all_professions': 'Барлық мамандықтар',
        'all_places': 'Барлығы', 'kz': 'ҚЗ', 'remote': 'Қашықтан', 'junior': 'Джуниор',
        'juniors_only': 'Тек джуниорлар', 'plus_1_3': 'Плюс 1-3 жыл',
        'salary_only': 'Жалақымен', 'load_more': 'Тағы', 'clear_prof': 'Барлығы',
        'sort_date': 'Сұр.: Күні', 'sort_salary': 'Сұр.: Жалақы', 'sort_match': 'Сұр.: Дағды',
        'prof_placeholder': 'Мамандық іздеу... (Esc — артқа)',
        'vac_placeholder': 'Жүктелгеннен іздеу... (Esc — артқа)',
        'match_placeholder': 'Дағдыларыңызды үтірмен жазыңыз... (Esc — артқа)',
        'open_now': 'Ашық', 'in_kz': 'ҚЗ-да', 'median_salary': 'Медиана / ай', 'professions': 'Мамандық',
        'open_juniors': 'Джуниорларға', 'open_juniors_plus': 'Джун + 1-3 ж.',
        'one_to_three': 'hh-те 1-3 жыл', 'select_role': 'рөлді таңдаңыз',
        'updated': 'жаң. {day}', 'open_btn': 'Бос орынды ашу (o)', 'telegram_btn': 'Telegram ботты ашу (t)',
        'no_vacancies': 'Жүктелген бос орындар ішінде сәйкестік жоқ.',
        'match_hint': 'Жоғарыда дағдыларыңызды жазыңыз немесе пресет таңдаңыз (careerflow.live).',
        'help_title': 'CAREERFLOW TERMINAL · ПЕРНЕЛЕР',
        'help_body': (
            '  1 / 2 / 3 / 4     Бөлімдер (Нарық, Джуниорлар, Бос орындар, Іріктеу)\n'
            '  j / k немесе ↑↓   Кесте жолдарымен жылжу\n'
            '  Enter             Мамандық таңдау немесе іріктеуді іске қосу\n'
            '  /                 Іздеу / дағды өрісіне өту\n'
            '  Esc               Өрістен кестеге қайту (немесе терезені жабу)\n'
            '  o                 Бос орын / мамандық / курс сілтемесін ашу\n'
            '  e                 1-3 жыл тәжірибені қосу/өшіру (Джуниорлар)\n'
            '  t                 Telegram дайджестін ашу (Джуниорлар)\n'
            '  l                 Тілді ауыстыру (EN / RU / KK)\n'
            '  r                 Кэшті тазалап, деректерді жаңарту\n'
            '  ?                 Осы анықтаманы ашу/жабу\n'
            '  q                 Шығу\n\n'
            'CLI командалары:\n'
            '  careerflow market | juniors | vacancies | match\n'
            '  careerflow professions | profession | learn | config'
        ),
        'months': ('қаң', 'ақп', 'нау', 'сәу', 'мам', 'мау', 'шіл', 'там', 'қыр', 'қаз', 'қар', 'жел'),
    },
}


def tr(lang: str) -> dict[str, object]:
    return TEXT.get(lang, TEXT['en'])


def fmt_short_day(iso_day: str | None, lang: str = 'en') -> str:
    if not iso_day:
        return ''
    try:
        parsed = date.fromisoformat(iso_day[:10])
    except ValueError:
        return iso_day
    months = tr(lang)['months']
    assert isinstance(months, tuple)
    return f'{parsed.day} {months[parsed.month - 1]}'
