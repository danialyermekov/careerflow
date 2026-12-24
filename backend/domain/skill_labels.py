"""How a canonical skill name (ingestion.classify.SKILL_PATTERNS) is shown to people. The site's own copy is SKILL_LABELS
in frontend/src/components/VacancyMatches.jsx."""

SKILL_LABELS = {
    'sql': 'SQL', 'aws': 'AWS', 'gcp': 'GCP', 'llm': 'LLM', 'dbt': 'dbt', 'php': 'PHP', 'c#': 'C#', 'c++': 'C++', 'vba': 'VBA',
    'sas': 'SAS', 'powerbi': 'Power BI', 'power bi': 'Power BI', 'react.js': 'React', 'react native': 'React Native',
    'vue.js': 'Vue', 'angular.js': 'Angular', 'next.js': 'Next.js', 'node.js': 'Node.js', 'ruby on rails': 'Ruby on Rails',
    'postgresql': 'PostgreSQL', 'mongodb': 'MongoDB', 'mysql': 'MySQL', 'no-sql': 'NoSQL', 'nosql': 'NoSQL',
    'bigquery': 'BigQuery', 'clickhouse': 'ClickHouse', 'rabbitmq': 'RabbitMQ', 'javascript': 'JavaScript',
    'typescript': 'TypeScript', 'ci/cd': 'CI/CD', 'ios': 'iOS', 'rest api': 'REST API', 'graphql': 'GraphQL', 'grpc': 'gRPC',
    'api': 'API', 'rag': 'RAG', 'numpy': 'NumPy', 'pytorch': 'PyTorch', 'tensorflow': 'TensorFlow',
    'scikit-learn': 'scikit-learn', 'fastapi': 'FastAPI', 'ml': 'ML', 'ai': 'AI', 'mlops': 'MLOps', 'nlp': 'NLP', 'etl': 'ETL',
    'a/b testing': 'A/B testing', 'html': 'HTML', 'css': 'CSS', 'go': 'Go', 'bpmn': 'BPMN', 'uml': 'UML', 'pmp': 'PMP',
    'ms project': 'MS Project', 'adobe photoshop': 'Adobe Photoshop', 'adobe illustrator': 'Adobe Illustrator',
    'adobe after effects': 'Adobe After Effects', 'adobe indesign': 'Adobe InDesign', 'ux research': 'UX research',
    'jmeter': 'JMeter', 'siem': 'SIEM', 'soc': 'SOC', 'iam': 'IAM', 'owasp': 'OWASP', 'iso 27001': 'ISO 27001',
    'windows server': 'Windows Server', 'active directory': 'Active Directory', 'vmware': 'VMware', 'vpn': 'VPN',
    'microsoft 365': 'Microsoft 365', 'itil': 'ITIL', '1c': '1C', 'sap': 'SAP', 'soap': 'SOAP', 'xml': 'XML',
    'bitrix': '1C-Bitrix', 'ms sql server': 'MS SQL Server', 'greenplum': 'Greenplum', 'dwh': 'DWH', 'datalens': 'DataLens',
    'nestjs': 'NestJS', 'entity framework': 'Entity Framework', 'unreal engine': 'Unreal Engine', 'pytest': 'pytest',
    'nginx': 'nginx', 'yandex cloud': 'Yandex Cloud', 'voip': 'VoIP', 'pc hardware': 'PC hardware', 'dlp': 'DLP',
    'requirements': 'Requirements analysis',
    'fstec': 'FSTEC / 152-FZ', 'plc': 'PLC / SCADA', 'fpga': 'FPGA',
}


def skill_label(skill: str) -> str:
    return SKILL_LABELS.get(skill.lower(), skill[:1].upper() + skill[1:])
