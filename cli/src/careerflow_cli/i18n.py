"""Three-language UI strings (en, ru, kk) for the CareerFlow CLI and TUI."""
from datetime import date

TEXT: dict[str, dict[str, object]] = {
    'en': {
        'tabs': {'market': 'MARKET', 'juniors': 'JUNIORS', 'vacancies': 'VACANCIES', 'match': 'MATCH', 'applications': 'APPS'},
        'tabs_short': {'market': 'Mkt', 'juniors': 'Jun', 'vacancies': 'Vac', 'match': 'Mat', 'applications': 'App'},
        'keys': {
            'market': 'Market', 'juniors': 'Juniors', 'vacancies': 'Vacancies', 'match': 'Match', 'applications': 'Apps',
            'open': 'Open URL', 'track': 'Track', 'exp': '1-3 yrs', 'telegram': 'Telegram', 'search': 'Search',
            'lang': 'Lang', 'help': 'Help', 'refresh': 'Refresh', 'quit': 'Quit',
        },
        'all_professions': 'All professions',
        'all_places': 'All places', 'kz': 'KZ', 'remote': 'Remote', 'junior': 'Junior',
        'juniors_only': 'Juniors only', 'plus_1_3': 'Plus 1-3 yrs',
        'salary_only': 'With salary', 'load_more': 'Load more', 'clear_prof': 'Role: All (p)',
        'picker_title': 'FILTER VACANCIES BY PROFESSION',
        'picker_placeholder': 'Type name or alias (da, ml, qa, 1c)...',
        'match_vac_btn': 'Vacancies: {role} (v)',
        'match_vac_btn_default': 'View vacancies (v)',
        'match_btn': 'Match',
        'login_btn': 'Sign in to CareerFlow (u)',
        'logout_btn': 'Sign out',
        'login_title': 'SIGN IN TO CAREERFLOW',
        'login_connecting': 'Requesting one-time device code...',
        'login_prompt': 'Confirm this code in your browser to link this terminal:',
        'login_waiting': 'Waiting for browser confirmation...',
        'login_open_browser': 'Open browser',
        'login_cancel': 'Cancel (Esc)',
        'login_unavailable': 'CLI sign-in endpoint is not enabled on this server yet (deploy PR #115 or pass --api-url).',
        'zones': {
            'professions': 'PROFESSIONS',
            'skills': 'TOP SKILLS',
            'sources': 'SOURCES & SALARIES',
            'juniors_prof': 'WHERE ENTRY IS EASIER',
            'juniors_skills': 'JUNIOR SKILLS',
            'juniors_meta': 'SALARIES & EMPLOYERS',
            'vac_detail': 'POSTING INSPECTOR',
            'match_rank': 'RANKED PROFESSIONS',
            'match_gap': 'SKILL GAP & FREE COURSES',
            'apps_list': 'APPLICATIONS',
            'apps_detail': 'APPLICATION INSPECTOR',
        },
        'sort_date': 'Sort: Date', 'sort_salary': 'Sort: Salary', 'sort_match': 'Sort: Match',
        'prof_placeholder': 'Filter professions... (Esc to leave)',
        'vac_placeholder': 'Filter loaded postings... (Esc to leave)',
        'match_placeholder': 'Your skills, comma-separated... (Esc to leave)',
        'open_now': 'Open now', 'in_kz': 'In KZ', 'median_salary': 'Median / mo', 'professions': 'Professions',
        'open_juniors': 'Open to juniors', 'open_juniors_plus': 'Juniors + 1-3 yrs',
        'one_to_three': '1-3 yrs on hh.kz', 'select_role': 'select a role',
        'updated': 'upd {day}', 'open_btn': 'Open original posting (o)', 'track_btn': 'Add to applications (a)', 'telegram_btn': 'Open Telegram bot (t)',
        'apps_signed_out': 'Sign in with `careerflow login` in your terminal to track applications here.',
        'apps_empty': 'No tracked applications yet. Press `a` on any vacancy or run `careerflow apply <url>`.',
        'apps_all': 'All', 'apps_applied': 'Applied', 'apps_interview': 'Interview', 'apps_offer': 'Offer', 'apps_rejected': 'Rejected', 'apps_no_response': 'No reply',
        'apps_total': 'Tracked', 'apps_interviews': 'Interviews', 'apps_offers': 'Offers', 'apps_answer_rate': 'Answer rate',
        'no_vacancies': 'No loaded postings match these filters.',
        'match_hint': 'Enter your skills above or pick a preset to run live matching via careerflow.live.',
        'help_title': 'CAREERFLOW TERMINAL · KEYBOARD SHORTCUTS',
        'help_body': (
            '  1..5              Tabs: Market, Juniors, Vacancies, Match, Applications\n'
            '  j / k or ↑ / ↓    Move row cursor in the active table\n'
            '  Enter             Select profession or submit skills\n'
            '  /                 Focus search / skills input\n'
            '  Esc               Leave input back to table (or close dialog)\n'
            '  o                 Open selected posting / profession / course URL\n'
            '  v                 Open vacancies for selected role (Match/Market/Juniors)\n'
            '  p                 Filter vacancies by profession (on Vacancies)\n'
            '  a                 Add selected vacancy to Applications (on Vacancies)\n'
            '  u                 Sign in to CareerFlow account (or open Apps)\n'
            '  e / t             1-3 yrs toggle / Telegram digest (on Juniors)\n'
            '  l / r / ? / q     Language / Refresh / Help / Quit\n\n'
            'CLI commands:\n'
            '  careerflow login | logout | whoami | telegram\n'
            '  careerflow applications | apply | history | roadmap | ask\n'
            '  careerflow market | juniors | vacancies | match | courses'
        ),
        'months': ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'),
    },
    'ru': {
        'tabs': {'market': 'РЫНОК', 'juniors': 'ДЖУНИОРЫ', 'vacancies': 'ВАКАНСИИ', 'match': 'ПОДБОР', 'applications': 'ОТКЛИКИ'},
        'tabs_short': {'market': 'Рын', 'juniors': 'Джун', 'vacancies': 'Вак', 'match': 'Подб', 'applications': 'Откл'},
        'keys': {
            'market': 'Рынок', 'juniors': 'Джуниоры', 'vacancies': 'Вакансии', 'match': 'Подбор', 'applications': 'Отклики',
            'open': 'Открыть', 'track': 'В отклики', 'exp': '1-3 года', 'telegram': 'Telegram', 'search': 'Поиск',
            'lang': 'Язык', 'help': 'Справка', 'refresh': 'Обновить', 'quit': 'Выход',
        },
        'all_professions': 'Все профессии',
        'all_places': 'Все места', 'kz': 'КЗ', 'remote': 'Удалённо', 'junior': 'Джуниор',
        'juniors_only': 'Только джуниоры', 'plus_1_3': 'Плюс 1-3 года',
        'salary_only': 'С зарплатой', 'load_more': 'Ещё', 'clear_prof': 'Профессия: Все (p)',
        'picker_title': 'ФИЛЬТР ВАКАНСИЙ ПО ПРОФЕССИИ',
        'picker_placeholder': 'Название или сокращение (da, ml, qa, 1c)...',
        'match_vac_btn': 'Вакансии: {role} (v)',
        'match_vac_btn_default': 'Показать вакансии (v)',
        'match_btn': 'Подбор',
        'login_btn': 'Войти в CareerFlow (u)',
        'logout_btn': 'Выйти',
        'login_title': 'ВХОД В CAREERFLOW',
        'login_connecting': 'Запрашиваем одноразовый код устройства...',
        'login_prompt': 'Подтвердите этот код в браузере, чтобы подключить терминал:',
        'login_waiting': 'Ждём подтверждения в браузере...',
        'login_open_browser': 'Открыть браузер',
        'login_cancel': 'Отмена (Esc)',
        'login_unavailable': 'Вход из CLI ещё не развёрнут на этом сервере (нужен деплой PR #115 или --api-url).',
        'zones': {
            'professions': 'ПРОФЕССИИ',
            'skills': 'ТОП НАВЫКОВ',
            'sources': 'ИСТОЧНИКИ И ЗАРПЛАТЫ',
            'juniors_prof': 'ГДЕ ПРОЩЕ ВОЙТИ',
            'juniors_skills': 'НАВЫКИ ДЛЯ ДЖУНИОРОВ',
            'juniors_meta': 'ЗАРПЛАТЫ И РАБОТОДАТЕЛИ',
            'vac_detail': 'КАРТОЧКА ВАКАНСИИ',
            'match_rank': 'ПОДХОДЯЩИЕ ПРОФЕССИИ',
            'match_gap': 'ПРОБЕЛЫ И БЕСПЛАТНЫЕ КУРСЫ',
            'apps_list': 'ОТКЛИКИ',
            'apps_detail': 'КАРТОЧКА ОТКЛИКА',
        },
        'sort_date': 'Сорт.: Дата', 'sort_salary': 'Сорт.: Зарплата', 'sort_match': 'Сорт.: Навыки',
        'prof_placeholder': 'Фильтр профессий... (Esc — назад)',
        'vac_placeholder': 'Поиск по загруженным... (Esc — назад)',
        'match_placeholder': 'Ваши навыки через запятую... (Esc — назад)',
        'open_now': 'Открыто', 'in_kz': 'В КЗ', 'median_salary': 'Медиана / мес', 'professions': 'Профессий',
        'open_juniors': 'Для джуниоров', 'open_juniors_plus': 'Джуны + 1-3 г.',
        'one_to_three': '1-3 года на hh', 'select_role': 'выберите роль',
        'updated': 'обн. {day}', 'open_btn': 'Открыть вакансию (o)', 'track_btn': 'Добавить в отклики (a)', 'telegram_btn': 'Открыть бота в Telegram (t)',
        'apps_signed_out': 'Войдите командой `careerflow login`, чтобы видеть и вести отклики здесь.',
        'apps_empty': 'Откликов пока нет. Нажмите `a` на вакансии или запустите `careerflow apply <ссылка>`.',
        'apps_all': 'Все', 'apps_applied': 'Отклик', 'apps_interview': 'Интервью', 'apps_offer': 'Оффер', 'apps_rejected': 'Отказ', 'apps_no_response': 'Нет ответа',
        'apps_total': 'Всего', 'apps_interviews': 'Интервью', 'apps_offers': 'Офферы', 'apps_answer_rate': 'Ответы',
        'no_vacancies': 'Среди загруженных вакансий совпадений нет.',
        'match_hint': 'Введите навыки выше или выберите пресет для подбора на живых вакансиях careerflow.live.',
        'help_title': 'CAREERFLOW TERMINAL · ГОРЯЧИЕ КЛАВИШИ',
        'help_body': (
            '  1..5              Вкладки: Рынок, Джуниоры, Вакансии, Подбор, Отклики\n'
            '  j / k или ↑ / ↓   Навигация по строкам таблицы\n'
            '  Enter             Выбрать профессию или запустить подбор\n'
            '  /                 Перейти в поиск / поле навыков\n'
            '  Esc               Выйти из поля ввода к таблице (или закрыть окно)\n'
            '  o                 Открыть ссылку на вакансию / профессию / курс\n'
            '  v                 Вакансии по выбранной профессии (Подбор/Рынок/Джуниоры)\n'
            '  p                 Выбрать профессию для фильтра (на вкладке Вакансии)\n'
            '  a                 Добавить выбранную вакансию в отклики (Вакансии)\n'
            '  u                 Войти в аккаунт CareerFlow (или открыть Отклики)\n'
            '  e / t             Опыт 1-3 года / Telegram-дайджест (Джуниоры)\n'
            '  l / r / ? / q     Язык / Обновить / Справка / Выход\n\n'
            'Команды CLI:\n'
            '  careerflow login | logout | whoami | telegram\n'
            '  careerflow applications | apply | history | roadmap | ask\n'
            '  careerflow market | juniors | vacancies | match | courses'
        ),
        'months': ('янв', 'фев', 'мар', 'апр', 'мая', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'),
    },
    'kk': {
        'tabs': {'market': 'НАРЫҚ', 'juniors': 'ДЖУНИОРЛАР', 'vacancies': 'БОС ОРЫН', 'match': 'ІРІКТЕУ', 'applications': 'ӨТІНІМ'},
        'tabs_short': {'market': 'Нар', 'juniors': 'Джун', 'vacancies': 'Орын', 'match': 'Ірік', 'applications': 'Өтін'},
        'keys': {
            'market': 'Нарық', 'juniors': 'Джуниор', 'vacancies': 'Орындар', 'match': 'Іріктеу', 'applications': 'Өтінім',
            'open': 'Ашу', 'track': 'Тіркеу', 'exp': '1-3 жыл', 'telegram': 'Telegram', 'search': 'Іздеу',
            'lang': 'Тіл', 'help': 'Анықтама', 'refresh': 'Жаңарту', 'quit': 'Шығу',
        },
        'all_professions': 'Барлық мамандықтар',
        'all_places': 'Барлығы', 'kz': 'ҚЗ', 'remote': 'Қашықтан', 'junior': 'Джуниор',
        'juniors_only': 'Тек джуниорлар', 'plus_1_3': 'Плюс 1-3 жыл',
        'salary_only': 'Жалақымен', 'load_more': 'Тағы', 'clear_prof': 'Мамандық: Барлығы (p)',
        'picker_title': 'БОС ОРЫНДАРДЫ МАМАНДЫҚ БОЙЫНША СҮЗУ',
        'picker_placeholder': 'Атауы немесе қысқарту (da, ml, qa, 1c)...',
        'match_vac_btn': 'Бос орындар: {role} (v)',
        'match_vac_btn_default': 'Бос орындарды көру (v)',
        'match_btn': 'Іріктеу',
        'login_btn': 'CareerFlow-ға кіру (u)',
        'logout_btn': 'Шығу',
        'login_title': 'CAREERFLOW ЖҮЙЕСІНЕ КІРУ',
        'login_connecting': 'Бір реттік құрылғы коды сұралуда...',
        'login_prompt': 'Терминалды байланыстыру үшін осы кодты браузерде растаңыз:',
        'login_waiting': 'Браузерде растауды күтудеміз...',
        'login_open_browser': 'Браузерді ашу',
        'login_cancel': 'Бас тарту (Esc)',
        'login_unavailable': 'Бұл серверде CLI кіруі әлі іске қосылмаған (PR #115 деплойы немесе --api-url қажет).',
        'zones': {
            'professions': 'МАМАНДЫҚТАР',
            'skills': 'НЕГІЗГІ ДАҒДЫЛАР',
            'sources': 'ДЕРЕККӨЗДЕР МЕН ЖАЛАҚЫ',
            'juniors_prof': 'КІРУ ОҢАЙ БАҒЫТТАР',
            'juniors_skills': 'ДЖУНИОР ДАҒДЫЛАРЫ',
            'juniors_meta': 'ЖАЛАҚЫ ЖӘНЕ ЖҰМЫС БЕРУШІЛЕР',
            'vac_detail': 'БОС ОРЫН КАРТОЧКАСЫ',
            'match_rank': 'СӘЙКЕС МАМАНДЫҚТАР',
            'match_gap': 'ЖЕТІСПЕЙТІН ДАҒДЫЛАР ЖӘНЕ КУРСТАР',
            'apps_list': 'ӨТІНІМДЕР',
            'apps_detail': 'ӨТІНІМ КАРТОЧКАСЫ',
        },
        'sort_date': 'Сұр.: Күні', 'sort_salary': 'Сұр.: Жалақы', 'sort_match': 'Сұр.: Дағды',
        'prof_placeholder': 'Мамандық іздеу... (Esc — артқа)',
        'vac_placeholder': 'Жүктелгеннен іздеу... (Esc — артқа)',
        'match_placeholder': 'Дағдыларыңызды үтірмен жазыңыз... (Esc — артқа)',
        'open_now': 'Ашық', 'in_kz': 'ҚЗ-да', 'median_salary': 'Медиана / ай', 'professions': 'Мамандық',
        'open_juniors': 'Джуниорларға', 'open_juniors_plus': 'Джун + 1-3 ж.',
        'one_to_three': 'hh-те 1-3 жыл', 'select_role': 'рөлді таңдаңыз',
        'updated': 'жаң. {day}', 'open_btn': 'Бос орынды ашу (o)', 'track_btn': 'Өтінімдерге қосу (a)', 'telegram_btn': 'Telegram ботты ашу (t)',
        'apps_signed_out': 'Өтінімдерді көру үшін терминалда `careerflow login` арқылы кіріңіз.',
        'apps_empty': 'Өтінімдер әзірге жоқ. Бос орында `a` басыңыз немесе `careerflow apply <сілтеме>` іске қосыңыз.',
        'apps_all': 'Барлығы', 'apps_applied': 'Жіберілді', 'apps_interview': 'Сұхбат', 'apps_offer': 'Оффер', 'apps_rejected': 'Бас тарту', 'apps_no_response': 'Жауапсыз',
        'apps_total': 'Барлығы', 'apps_interviews': 'Сұхбаттар', 'apps_offers': 'Офферлер', 'apps_answer_rate': 'Жауап үлесі',
        'no_vacancies': 'Жүктелген бос орындар ішінде сәйкестік жоқ.',
        'match_hint': 'Жоғарыда дағдыларыңызды жазыңыз немесе пресет таңдаңыз (careerflow.live).',
        'help_title': 'CAREERFLOW TERMINAL · ПЕРНЕЛЕР',
        'help_body': (
            '  1..5              Бөлімдер: Нарық, Джуниор, Орындар, Іріктеу, Өтінім\n'
            '  j / k немесе ↑↓   Кесте жолдарымен жылжу\n'
            '  Enter             Мамандық таңдау немесе іріктеуді іске қосу\n'
            '  /                 Іздеу / дағды өрісіне өту\n'
            '  Esc               Өрістен кестеге қайту (немесе терезені жабу)\n'
            '  o                 Бос орын / мамандық / курс сілтемесін ашу\n'
            '  v                 Таңдалған мамандықтың бос орындары (Іріктеу/Нарық)\n'
            '  p                 Мамандық бойынша сүзу (Бос орындар)\n'
            '  a                 Бос орынды өтінімдерге қосу (Бос орындар)\n'
            '  u                 CareerFlow аккаунтына кіру (немесе Өтінімдер)\n'
            '  e / t             1-3 жыл тәжірибе / Telegram дайджесті (Джуниорлар)\n'
            '  l / r / ? / q     Тіл / Жаңарту / Анықтама / Шығу\n\n'
            'CLI командалары:\n'
            '  careerflow login | logout | whoami | telegram\n'
            '  careerflow applications | apply | history | roadmap | ask\n'
            '  careerflow market | juniors | vacancies | match | courses'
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
