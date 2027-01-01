// One portfolio project per profession, shown as the last step of the learning plan. Each uses skills the
// profession's vacancies ask for most, and data or tools anyone can get for free.
const PROJECTS = {
  'Data Analyst': {
    skills: ['sql', 'excel', 'power bi'],
    en: ['A dashboard of IT vacancies', 'Collect a few hundred postings into a table, clean them with SQL, and build a Power BI dashboard: vacancies by city, skill and month. End with three conclusions in plain words.'],
    ru: ['Дашборд IT-вакансий', 'Соберите несколько сотен вакансий в таблицу, почистите их SQL-запросами и постройте дашборд в Power BI: вакансии по городам, навыкам и месяцам. В конце — три вывода простыми словами.'],
    kk: ['IT бос орындарының дашборды', 'Бірнеше жүз бос орынды кестеге жинап, SQL арқылы тазалаңыз да, Power BI-да дашборд құрыңыз: қалалар, дағдылар және айлар бойынша бос орындар. Соңында үш қорытындыны қарапайым тілмен жазыңыз.'],
  },
  'Data Scientist': {
    skills: ['python', 'pandas', 'scikit-learn'],
    en: ['Apartment price prediction', 'Take an open dataset of apartment listings, explore it in pandas, and train a scikit-learn model that predicts the price. Compare it with a simple baseline and explain which features matter.'],
    ru: ['Прогноз цены квартиры', 'Возьмите открытый датасет объявлений о квартирах, исследуйте его в pandas и обучите модель scikit-learn, которая предсказывает цену. Сравните с простой базовой моделью и объясните, какие признаки важны.'],
    kk: ['Пәтер бағасын болжау', 'Пәтер хабарландыруларының ашық датасетін алып, pandas-та зерттеңіз де, бағаны болжайтын scikit-learn моделін үйретіңіз. Қарапайым базалық модельмен салыстырып, қай белгілер маңызды екенін түсіндіріңіз.'],
  },
  'Data Engineer': {
    skills: ['python', 'sql', 'airflow'],
    en: ['A daily pipeline for exchange rates', 'Load the central bank exchange rates every day with an Airflow job, store them in PostgreSQL, and keep a clean table for analysts. Add a check that fails the run when a day is missing.'],
    ru: ['Ежедневный пайплайн курсов валют', 'Загружайте курсы валют центрального банка каждый день задачей Airflow, храните их в PostgreSQL и ведите чистую таблицу для аналитиков. Добавьте проверку, которая роняет запуск, если пропущен день.'],
    kk: ['Валюта бағамдарының күнделікті пайплайны', 'Орталық банктің валюта бағамдарын Airflow тапсырмасымен күн сайын жүктеп, PostgreSQL-да сақтаңыз және аналитиктерге таза кесте жүргізіңіз. Бір күн түсіп қалса, іске қосуды тоқтататын тексеріс қосыңыз.'],
  },
  'Business Analyst': {
    skills: ['requirements', 'bpmn', 'sql'],
    en: ['Requirements for a food delivery app', 'Describe a feature of a delivery app: user stories, a BPMN diagram of the order process, and the acceptance criteria. Back one decision with a SQL query over sample orders.'],
    ru: ['Требования к приложению доставки еды', 'Опишите функцию приложения доставки: пользовательские истории, BPMN-схему процесса заказа и критерии приёмки. Подкрепите одно решение SQL-запросом к примеру заказов.'],
    kk: ['Тамақ жеткізу қосымшасына талаптар', 'Жеткізу қосымшасының бір функциясын сипаттаңыз: пайдаланушы тарихтары, тапсырыс процесінің BPMN сызбасы және қабылдау критерийлері. Бір шешімді тапсырыстар үлгісіне SQL сұрауымен дәлелдеңіз.'],
  },
  'System Analyst': {
    skills: ['rest api', 'sql', 'bpmn'],
    en: ['The specification of a delivery service', 'Describe one scenario of a delivery app from order to payment: a BPMN diagram, the tables, and a REST API with requests, answers and errors. A developer should be able to build it without asking you.'],
    ru: ['Спецификация сервиса доставки', 'Опишите один сценарий доставки от заказа до оплаты: схему BPMN, таблицы и REST API с запросами, ответами и ошибками. Разработчик должен суметь сделать это без вопросов к вам.'],
    kk: ['Жеткізу сервисінің спецификациясы', 'Тапсырыстан төлемге дейінгі бір сценарийді сипаттаңыз: BPMN сызбасы, кестелер және сұраулары, жауаптары мен қателері бар REST API. Әзірлеуші оны сізден сұрамай-ақ жасай алуы керек.'],
  },
  'Embedded Engineer': {
    skills: ['c', 'microcontrollers', 'linux'],
    en: ['A weather station on a microcontroller', 'Read a temperature sensor with an STM32 or ESP32 board or its simulator, keep the last day of values and send them over UART. Handle a lost sensor and describe how you tested it.'],
    ru: ['Метеостанция на микроконтроллере', 'Считывайте датчик температуры на плате STM32 или ESP32 либо в симуляторе, храните значения за сутки и отправляйте их по UART. Обработайте отключение датчика и опишите, как вы это проверили.'],
    kk: ['Микроконтроллердегі метеостанция', 'STM32 немесе ESP32 платасында не симуляторда температура датчигін оқып, бір тәуліктік мәндерді сақтаңыз және UART арқылы жіберіңіз. Датчиктің ажырауын өңдеп, оны қалай тексергеніңізді сипаттаңыз.'],
  },
  'Machine Learning Engineer': {
    skills: ['python', 'pytorch', 'docker'],
    en: ['A text classifier behind an API', 'Fine-tune a small model that sorts support messages into topics, serve it with FastAPI in a Docker container, and measure how fast and how well it answers.'],
    ru: ['Классификатор текстов за API', 'Дообучите небольшую модель, которая раскладывает обращения в поддержку по темам, отдайте её через FastAPI в Docker-контейнере и измерьте скорость и качество ответов.'],
    kk: ['API артындағы мәтін классификаторы', 'Қолдау қызметіне келген хаттарды тақырыптарға бөлетін шағын модельді қосымша үйретіп, оны Docker контейнерінде FastAPI арқылы ұсыныңыз және жауап жылдамдығы мен сапасын өлшеңіз.'],
  },
  'AI Engineer': {
    skills: ['python', 'llm', 'rag'],
    en: ['Answers from your own documents', 'Take twenty public documents, build a search over them, and let an LLM answer questions with a link to the source. Write thirty questions with known answers and measure how many it gets right.'],
    ru: ['Ответы по своим документам', 'Возьмите двадцать открытых документов, сделайте по ним поиск и пусть LLM отвечает на вопросы со ссылкой на источник. Составьте тридцать вопросов с известными ответами и измерьте долю верных.'],
    kk: ['Өз құжаттарыңыз бойынша жауаптар', 'Жиырма ашық құжат алып, олар бойынша іздеу жасаңыз, ал LLM сұрақтарға дереккөзге сілтемемен жауап берсін. Жауабы белгілі отыз сұрақ құрастырып, дұрыс жауаптардың үлесін өлшеңіз.'],
  },
  'Software Engineer': {
    skills: ['python', 'sql', 'git'],
    en: ['A link shortener with tests', 'Build a small web service that shortens links and counts clicks, with a database, tests and a README. Keep the history in Git with clear commits.'],
    ru: ['Сокращатель ссылок с тестами', 'Сделайте небольшой веб-сервис, который сокращает ссылки и считает переходы, с базой данных, тестами и README. Ведите историю в Git с понятными коммитами.'],
    kk: ['Тесттері бар сілтеме қысқартқыш', 'Сілтемелерді қысқартып, өтулерді санайтын шағын веб-сервис жасаңыз: дерекқоры, тесттері және README бар. Тарихты түсінікті коммиттермен Git-те жүргізіңіз.'],
  },
  'Cloud Engineer': {
    skills: ['aws', 'terraform', 'docker'],
    en: ['A website deployed with Terraform', 'Describe a small web app and its infrastructure in Terraform, deploy it to a free cloud tier in a container, and tear it down with one command.'],
    ru: ['Сайт, развёрнутый через Terraform', 'Опишите небольшое веб-приложение и его инфраструктуру в Terraform, разверните его в контейнере на бесплатном тарифе облака и удалите одной командой.'],
    kk: ['Terraform арқылы орналастырылған сайт', 'Шағын веб-қосымша мен оның инфрақұрылымын Terraform-да сипаттап, оны бұлттың тегін тарифінде контейнерде орналастырыңыз және бір командамен жойыңыз.'],
  },
  'Backend Developer': {
    skills: ['python', 'postgresql', 'docker'],
    en: ['A REST API for a library', 'Write an API for books and loans with PostgreSQL, authentication, pagination and tests. Run it all with docker compose and document the endpoints.'],
    ru: ['REST API для библиотеки', 'Напишите API книг и выдач с PostgreSQL, авторизацией, пагинацией и тестами. Запускайте всё через docker compose и опишите эндпоинты.'],
    kk: ['Кітапханаға арналған REST API', 'PostgreSQL, авторизация, беттеу және тесттері бар кітаптар мен берілімдер API-ін жазыңыз. Барлығын docker compose арқылы іске қосып, эндпоинттерді сипаттаңыз.'],
  },
  'Frontend Developer': {
    skills: ['javascript', 'react.js', 'css'],
    en: ['A weather app that works on a phone', 'Build a React app that shows the weather for a chosen city from a free API, with loading and error states, and a layout that works at 375 pixels wide.'],
    ru: ['Приложение погоды, удобное на телефоне', 'Сделайте React-приложение, которое показывает погоду в выбранном городе из бесплатного API, с состояниями загрузки и ошибки и вёрсткой, удобной на ширине 375 пикселей.'],
    kk: ['Телефонда ыңғайлы ауа райы қосымшасы', 'Таңдалған қаланың ауа райын тегін API-ден көрсететін React қосымшасын жасаңыз: жүктелу және қате күйлері болсын, 375 пиксель енінде де ыңғайлы болсын.'],
  },
  'Full-stack Developer': {
    skills: ['javascript', 'react.js', 'node.js'],
    en: ['A task tracker for a small team', 'A React front end and a Node.js API with a database: sign-in, tasks with statuses, and a board view. Deploy it so it opens by a link.'],
    ru: ['Трекер задач для небольшой команды', 'Фронтенд на React и API на Node.js с базой данных: вход, задачи со статусами и доска. Разверните так, чтобы он открывался по ссылке.'],
    kk: ['Шағын командаға арналған тапсырмалар трекері', 'React фронтенді мен дерекқоры бар Node.js API: кіру, күйлері бар тапсырмалар және тақта. Сілтеме арқылы ашылатындай етіп орналастырыңыз.'],
  },
  'Mobile Developer': {
    skills: ['kotlin', 'android', 'git'],
    en: ['An expense tracker app', 'An Android app that records expenses, groups them by category and month, and keeps them on the phone. Publish the code with screenshots in the README.'],
    ru: ['Приложение учёта расходов', 'Android-приложение, которое записывает расходы, группирует их по категориям и месяцам и хранит на телефоне. Опубликуйте код со скриншотами в README.'],
    kk: ['Шығындарды есепке алу қосымшасы', 'Шығындарды жазып, оларды санаттар мен айлар бойынша топтайтын және телефонда сақтайтын Android қосымшасы. Кодты README-дегі скриншоттармен жариялаңыз.'],
  },
  'QA Engineer': {
    skills: ['testing', 'postman', 'sql'],
    en: ['A test plan for a public website', 'Pick a public site, write a test plan and test cases, report a few bugs in a clear format, and automate API checks in Postman. Verify one result with SQL on test data.'],
    ru: ['Тест-план для публичного сайта', 'Выберите публичный сайт, напишите тест-план и тест-кейсы, оформите несколько баг-репортов и автоматизируйте проверки API в Postman. Сверьте один результат SQL-запросом на тестовых данных.'],
    kk: ['Жалпыға қолжетімді сайтқа тест-жоспар', 'Ашық сайтты таңдап, тест-жоспар мен тест-кейстер жазыңыз, бірнеше баг-репортты рәсімдеп, API тексерістерін Postman-да автоматтандырыңыз. Бір нәтижені тест деректерінде SQL сұрауымен тексеріңіз.'],
  },
  '1C Developer': {
    skills: ['1c', 'sql'],
    en: ['A small warehouse configuration', 'In the free training version of 1C:Enterprise, build a configuration with goods, receipts and sales documents, and a stock report by date.'],
    ru: ['Небольшая конфигурация склада', 'В бесплатной учебной версии 1С:Предприятие сделайте конфигурацию со справочником товаров, документами поступления и продажи и отчётом об остатках на дату.'],
    kk: ['Шағын қойма конфигурациясы', '1С:Кәсіпорынның тегін оқу нұсқасында тауарлар анықтамалығы, кіріс және сату құжаттары, күнге қалдық есебі бар конфигурация жасаңыз.'],
  },
  'Security Engineer': {
    skills: ['linux', 'networking', 'owasp'],
    en: ['A security review of a training app', 'Run an intentionally vulnerable web app on your computer, find issues from the OWASP Top 10, and write a report: what you found, how to reproduce it, how to fix it.'],
    ru: ['Аудит учебного приложения', 'Запустите у себя намеренно уязвимое учебное веб-приложение, найдите проблемы из OWASP Top 10 и напишите отчёт: что нашли, как воспроизвести, как исправить.'],
    kk: ['Оқу қосымшасының қауіпсіздік аудиті', 'Компьютеріңізде әдейі осал жасалған оқу веб-қосымшасын іске қосып, OWASP Top 10 тізіміндегі мәселелерді табыңыз және есеп жазыңыз: не таптыңыз, қалай қайталауға болады, қалай түзетуге болады.'],
  },
  'System Administrator': {
    skills: ['linux', 'networking', 'bash'],
    en: ['A home server with backups', 'Set up a Linux server in a virtual machine: users, SSH by key, a firewall, a web server, and a nightly backup script with a restore you have tested.'],
    ru: ['Домашний сервер с резервными копиями', 'Настройте Linux-сервер в виртуальной машине: пользователи, SSH по ключу, файрвол, веб-сервер и ночной скрипт резервного копирования с проверенным восстановлением.'],
    kk: ['Резервтік көшірмесі бар үй сервері', 'Виртуалды машинада Linux серверін баптаңыз: пайдаланушылар, кілтпен SSH, файрвол, веб-сервер және тексерілген қалпына келтіруі бар түнгі резервтік көшіру скрипті.'],
  },
  'IT Support Specialist': {
    skills: ['windows', 'active directory', 'networking'],
    en: ['A knowledge base for an office', 'In a virtual lab, set up a domain with users and groups, then write ten short how-to articles for common office requests: printers, passwords, Wi-Fi, mail.'],
    ru: ['База знаний для офиса', 'В виртуальной лаборатории поднимите домен с пользователями и группами, затем напишите десять коротких инструкций на частые офисные запросы: принтеры, пароли, Wi-Fi, почта.'],
    kk: ['Кеңсеге арналған білім базасы', 'Виртуалды зертханада пайдаланушылар мен топтары бар домен көтеріп, кеңседегі жиі сұрауларға он қысқа нұсқаулық жазыңыз: принтерлер, құпиясөздер, Wi-Fi, пошта.'],
  },
  'Solutions Architect': {
    skills: ['system design', 'aws', 'microservices'],
    en: ['The architecture of a ride-hailing service', 'Draw the system for a taxi app: services, data, queues and the cloud services you would use. Explain the trade-offs and what changes at ten times the load.'],
    ru: ['Архитектура сервиса такси', 'Нарисуйте систему приложения такси: сервисы, данные, очереди и облачные сервисы, которые вы бы выбрали. Объясните компромиссы и что изменится при десятикратной нагрузке.'],
    kk: ['Такси сервисінің архитектурасы', 'Такси қосымшасының жүйесін сызыңыз: сервистер, деректер, кезектер және сіз таңдайтын бұлттық сервистер. Ымыраларды және жүктеме он есе өскенде не өзгеретінін түсіндіріңіз.'],
  },
  'Product Manager': {
    skills: ['product analytics', 'a/b testing', 'sql'],
    en: ['A product case for a local app', 'Pick an app you use, find one problem in it, size it with public numbers, propose a change with a metric, and design the A/B test that would prove it.'],
    ru: ['Продуктовый кейс по местному приложению', 'Выберите приложение, которым пользуетесь, найдите в нём одну проблему, оцените её по открытым цифрам, предложите изменение с метрикой и спроектируйте A/B-тест, который это проверит.'],
    kk: ['Жергілікті қосымша бойынша өнім кейсі', 'Өзіңіз қолданатын қосымшаны таңдап, ондағы бір мәселені тауып, оны ашық сандармен бағалаңыз, метрикасы бар өзгерісті ұсыныңыз және оны тексеретін A/B тестті жобалаңыз.'],
  },
  'Project Manager': {
    skills: ['agile', 'risk management', 'jira'],
    en: ['A plan for launching a small website', 'Plan a three-month website launch: scope, a backlog in Jira, sprints, a risk register and a short weekly status report for the client.'],
    ru: ['План запуска небольшого сайта', 'Распланируйте запуск сайта за три месяца: объём работ, бэклог в Jira, спринты, реестр рисков и короткий еженедельный статус-отчёт для заказчика.'],
    kk: ['Шағын сайтты іске қосу жоспары', 'Сайтты үш айда іске қосуды жоспарлаңыз: жұмыс көлемі, Jira-дағы бэклог, спринттер, тәуекелдер тізілімі және тапсырыс берушіге апта сайынғы қысқа есеп.'],
  },
  'UI/UX Designer': {
    skills: ['figma', 'ux research', 'prototyping'],
    en: ['A redesign of a public service flow', 'Pick one task on a public service website, interview three people who did it, map their problems, and make a clickable Figma prototype of a better flow.'],
    ru: ['Редизайн сценария госуслуги', 'Выберите одну задачу на сайте госуслуг, поговорите с тремя людьми, которые её решали, опишите их проблемы и сделайте кликабельный прототип в Figma с более удобным сценарием.'],
    kk: ['Мемлекеттік қызмет сценарийінің редизайны', 'Мемлекеттік қызметтер сайтындағы бір тапсырманы таңдап, оны орындаған үш адаммен сөйлесіңіз, олардың қиындықтарын сипаттап, Figma-да ыңғайлырақ сценарийдің басылатын прототипін жасаңыз.'],
  },
}

// The project for a profession in a language: { title, brief, skills }, or null for a profession without one.
export function portfolioProject(profession, lang) {
  const project = PROJECTS[profession]
  if (!project) return null
  const [title, brief] = project[lang] || project.en
  return { title, brief, skills: project.skills }
}

export const PORTFOLIO_PROFESSIONS = Object.keys(PROJECTS)
