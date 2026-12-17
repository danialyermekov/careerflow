# Черновики постов для запуска CareerFlow

Цифры в текстах взяты с прода (`GET https://careerflow.live/market/juniors` и `GET https://careerflow.live/market/history`) на 17.12.2026. Перед публикацией имеет смысл сверить актуальные значения на странице [careerflow.live/juniors](https://careerflow.live/juniors).

---

## 1. Для казахстанских IT-каналов в Telegram (RU)

Сделал страницу про вход в IT для Казахстана на реальных вакансиях, без опросов и ощущений: [careerflow.live/juniors](https://careerflow.live/juniors).

Скрипт каждый день собирает открытые IT-вакансии, на которые можно откликнуться из Казахстана (hh.kz, freehire.me, Himalayas и Remote OK), убирает дубли и старые объявления и раскладывает всё по 20 профессиям и навыкам.

Что видно в срезе на 17 декабря:

- Всего открыто 3 439 IT-вакансий (940 в Казахстане и 2 499 удалённо).
- Явно открыты для джуниоров и без опыта 160 из них: 58 в Казахстане и 102 на удалёнке. Ещё 312 вакансий на hh.kz просят опыт 1–3 года.
- Самая высокая доля джуниорских ролей — в техподдержке (12,2%, 24 из 197), аналитике данных (8,2%, 8 из 97), QA (7,4%, 13 из 175) и разработке 1С (7,3%, 4 из 55). По абсолютному числу также много позиций в Software Engineering (22) и Product Management (11).
- Чаще всего в джуниорских вакансиях требуют Python (26%), SQL (24%), Git (18%), JavaScript (13%) и Linux (12%).
- По зарплатам (указаны в 39 из 160 вакансий): медиана в тенге — 270 000 KZT в месяц (средняя половина 240–300 тыс., 28 вакансий), в долларах на удалёнке — 1 000 USD (6 вакансий).

Важное ограничение: уровень указан примерно в половине объявлений, поэтому реальных стартовых позиций может быть чуть больше, а зарплатная вилка видна только там, где работодатель её раскрыл.

На сайте можно посмотреть разбивку по каждой профессии, сравнить свои навыки с требованиями рынка и открыть конкретные вакансии. А чтобы не проверять руками, есть бесплатный Telegram-бот — раз в неделю по понедельникам присылает короткую сводку по джуниорским вакансиям или по одной выбранной профессии:
https://t.me/careerflow_live_bot?start=juniors

Если заметите неточность в классификации или чего-то не хватает — напишите, проект развивается открыто.

---

## 2. Для чатов джуниоров и выпускников курсов (RU)

Если вы сейчас ищете первую работу в IT в Казахстане или на удалёнке и непонятно, куда вообще берут без опыта и какие навыки реально просят в объявлениях, посмотрите [careerflow.live/juniors](https://careerflow.live/juniors).

Я собрал ежедневный срез по IT-вакансиям с hh.kz, freehire.me, Himalayas и Remote OK (только те, на которые можно откликнуться из Казахстана). Сейчас в базе 3 439 открытых вакансий, из них 160 явно подходят начинающим (58 локально в КЗ и 102 удалённо), плюс ещё 312 вакансий на hh.kz с порогом 1–3 года.

Что там можно посмотреть бесплатно и без регистрации:

- В каких направлениях проще найти вход: сейчас самая высокая доля джуниорских вакансий у IT-поддержки (12,2%), аналитиков данных (8,2%), QA-инженеров (7,4%) и разработчиков 1С (7,3%).
- Какие навыки действительно встречаются чаще всего на старте: Python (26%), SQL (24%), Git (18%), JavaScript (13%), Linux (12%), REST API (11%).
- Реальные вилки из объявлений: по 28 джуниорским вакансиям в тенге медиана 270 000 KZT/мес (средняя половина 240–300 тыс.), по 6 удалённым в долларах — 1 000 USD/мес.
- Ссылки на сами открытые вакансии и работодателей, которые сейчас нанимают начинающих.

Также можно подгрузить свой список навыков и посмотреть, чего не хватает до выбранной профессии, а SQL и Python потренировать прямо в браузере.

Чтобы не мониторить площадки каждый день, можно подписаться на еженедельный дайджест по джуниорским вакансиям в Telegram — приходит один раз в понедельник, без спама:
https://t.me/careerflow_live_bot?start=juniors

---

## 3. For LinkedIn (EN)

Where can a junior actually break into IT from Kazakhstan right now?

Instead of guessing from anecdotes, I built a daily tracker of open tech vacancies accessible from Kazakhstan across hh.kz, freehire.me, Himalayas, and Remote OK: https://careerflow.live/juniors

Here is what the December 17 snapshot shows across 3,439 open tech roles (940 in Kazakhstan, 2,499 remote):

- 160 postings are explicitly open to juniors or require no prior experience (58 in Kazakhstan, 102 remote). Another 312 postings on hh.kz ask for 1–3 years of experience.
- Highest junior share by profession: IT Support (12.2%, 24/197), Data Analyst (8.2%, 8/97), QA Engineer (7.4%, 13/175), 1C Developer (7.3%, 4/55), Mobile Developer (6.9%, 4/58), and Data Scientist (6.8%, 3/44).
- Most requested skills in junior listings: Python (26%), SQL (24%), Git (18%), JavaScript (13%), Linux (12%), and REST API (11%).
- Stated monthly salaries (present in 39 of 160 junior roles): median 270,000 KZT/month across 28 local listings (IQR 240,125–300,000 KZT) and 1,000 USD/month across 6 remote USD listings.

Caveats matter: roughly half of job postings do not specify a seniority level, and most do not publish compensation, so the page shows sample sizes next to every figure.

You can browse all 20 professions, check skill gaps against live demand, or follow the weekly Monday digest for junior roles in Telegram (one message a week, no noise):
https://t.me/careerflow_live_bot?start=juniors

Feedback on what data would be most useful for entry-level job seekers in Kazakhstan is very welcome.

---

## 4. Короткий вариант (RU)

Запустил открытый срез джуниорского IT-рынка Казахстана на реальных вакансиях (hh.kz, freehire.me, Himalayas, Remote OK): https://careerflow.live/juniors

Сейчас открыто 160 джуниорских вакансий из 3 439 (58 в КЗ, 102 удалённо), плюс 312 на hh.kz с опытом 1–3 года. Лидеры по доле стартовых позиций — IT-поддержка (12,2%), аналитика данных (8,2%) и QA (7,4%); в топе навыков — Python (26%), SQL (24%) и Git (18%); медиана зарплаты в тенге — 270 000 KZT/мес (по 28 вакансиям с указанной вилкой).

Чтобы получать короткую сводку по новым джуниорским вакансиям раз в понедельник, можно подписаться в Telegram-боте: https://t.me/careerflow_live_bot?start=juniors
