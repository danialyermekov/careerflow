// How a canonical skill name (backend/ingestion/classify.py) is shown to people. backend/tests/test_skill_pages.py compares
// the names with the server's (backend/domain/skill_labels.py).
const SKILL_LABELS = {
  sql: 'SQL', aws: 'AWS', gcp: 'GCP', llm: 'LLM', dbt: 'dbt', vba: 'VBA', sas: 'SAS', php: 'PHP', 'c#': 'C#', 'c++': 'C++',
  powerbi: 'Power BI', 'react.js': 'React', 'vue.js': 'Vue', 'angular.js': 'Angular', 'next.js': 'Next.js', 'node.js': 'Node.js',
  postgresql: 'PostgreSQL', mongodb: 'MongoDB', 'no-sql': 'NoSQL', numpy: 'NumPy', 'scikit-learn': 'scikit-learn',
  pytorch: 'PyTorch', tensorflow: 'TensorFlow', fastapi: 'FastAPI', javascript: 'JavaScript', typescript: 'TypeScript',
  elasticsearch: 'Elasticsearch', github: 'GitHub', r: 'R', go: 'Go', c: 'C', html: 'HTML', css: 'CSS',
  'rest api': 'REST API', graphql: 'GraphQL', grpc: 'gRPC', 'ci/cd': 'CI/CD', ios: 'iOS', mlops: 'MLOps', nlp: 'NLP',
  rag: 'RAG', etl: 'ETL', 'a/b testing': 'A/B testing', bigquery: 'BigQuery', clickhouse: 'ClickHouse', rabbitmq: 'RabbitMQ',
  'ruby on rails': 'Ruby on Rails', 'react native': 'React Native', 'power bi': 'Power BI', sql_server: 'SQL Server',
  'sql server': 'SQL Server', 'ms sql': 'MS SQL', mysql: 'MySQL', 'tableau': 'Tableau', 'excel': 'Excel',
  dwh: 'DWH', bi: 'BI', crm: 'CRM', erp: 'ERP', vpn: 'VPN', jira: 'Jira',
  bpmn: 'BPMN', uml: 'UML', siem: 'SIEM', soc: 'SOC', iam: 'IAM', owasp: 'OWASP', 'iso 27001': 'ISO 27001', '1c': '1C',
  xml: 'XML', soap: 'SOAP', sap: 'SAP', itil: 'ITIL', pmp: 'PMP', jmeter: 'JMeter', vmware: 'VMware', 'ms project': 'MS Project',
  'adobe photoshop': 'Adobe Photoshop', 'adobe illustrator': 'Adobe Illustrator', 'adobe after effects': 'Adobe After Effects',
  'adobe indesign': 'Adobe InDesign', 'active directory': 'Active Directory', 'windows server': 'Windows Server',
  'microsoft 365': 'Microsoft 365', 'ux research': 'UX research', requirements: 'Requirements analysis',
  bitrix: '1C-Bitrix', 'ms sql server': 'MS SQL Server', datalens: 'DataLens', nestjs: 'NestJS', 'entity framework': 'Entity Framework',
  'unreal engine': 'Unreal Engine', pytest: 'pytest', nginx: 'nginx', 'yandex cloud': 'Yandex Cloud', voip: 'VoIP',
  'pc hardware': 'PC hardware', dlp: 'DLP', fstec: 'FSTEC / 152-FZ', plc: 'PLC / SCADA', fpga: 'FPGA',
  'ai agents': 'AI agents', 'ai coding tools': 'AI coding tools', oop: 'OOP',
}

// Skills that are ordinary words, not the name of a tool, are written in the language of the page, except
// those people here call in English (Machine learning, Microservices): their pages build sentences around the name. Addresses
// and stored lists keep the English name; backend/tests/test_skill_pages.py compares these too.
export const LOCAL_SKILLS = {
  ru: {
    'requirements': 'Анализ требований', 'networking': 'Сети', 'statistics': 'Статистика', 'monitoring': 'Мониторинг',
    'manual testing': 'Ручное тестирование', 'test automation': 'Автоматизация тестирования',
    'test design': 'Тест-дизайн', 'backup': 'Резервное копирование', 'antivirus': 'Антивирусы',
    'firewalls': 'Межсетевые экраны', 'pc hardware': 'Аппаратная часть ПК', 'risk management': 'Управление рисками',
    'product analytics': 'Продуктовая аналитика', 'product management': 'Управление продуктом',
    'stakeholder management': 'Работа со стейкхолдерами', 'prototyping': 'Прототипирование',
    'penetration testing': 'Пентест', 'vulnerability management': 'Управление уязвимостями',
    'cryptography': 'Криптография', 'microcontrollers': 'Микроконтроллеры', 'data modeling': 'Моделирование данных',
    'design systems': 'Дизайн-системы', 'ux research': 'UX-исследования', 'a/b testing': 'A/B-тесты',
  },
  kk: {
    'requirements': 'Талаптарды талдау', 'networking': 'Желілер', 'statistics': 'Статистика',
    'monitoring': 'Мониторинг', 'manual testing': 'Қолмен тестілеу', 'test automation': 'Тестілеуді автоматтандыру',
    'test design': 'Тест-дизайн', 'backup': 'Сақтық көшірме жасау', 'antivirus': 'Антивирустар',
    'firewalls': 'Желіаралық экрандар', 'pc hardware': 'ДК аппараттық бөлігі',
    'risk management': 'Тәуекелдерді басқару', 'product analytics': 'Өнім аналитикасы',
    'product management': 'Өнімді басқару', 'stakeholder management': 'Стейкхолдерлермен жұмыс',
    'prototyping': 'Прототип жасау', 'penetration testing': 'Пентест',
    'vulnerability management': 'Осалдықтарды басқару', 'cryptography': 'Криптография',
    'microcontrollers': 'Микроконтроллерлер', 'data modeling': 'Деректерді модельдеу',
    'design systems': 'Дизайн-жүйелер', 'ux research': 'UX-зерттеу', 'a/b testing': 'A/B-тесттер',
  },
}
// By the canonical name or, for a skill kept as the site wrote it, by the English one.
const CANONICAL = { 'requirements analysis': 'requirements' }

const localName = (skill, lang) => {
  const key = String(skill).toLowerCase()
  return LOCAL_SKILLS[lang]?.[CANONICAL[key] || key]
}

export const skillLabel = (skill, lang) => localName(skill, lang) || SKILL_LABELS[String(skill).toLowerCase()]
  || skill.charAt(0).toUpperCase() + skill.slice(1)
// A skill of the person's own list: the ones the site offers are translated, a word they typed stays as typed.
export const ownSkill = (skill, lang) => localName(skill, lang) || skill
