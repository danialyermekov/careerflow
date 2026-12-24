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
}
export const skillLabel = skill => SKILL_LABELS[String(skill).toLowerCase()] || skill.charAt(0).toUpperCase() + skill.slice(1)
