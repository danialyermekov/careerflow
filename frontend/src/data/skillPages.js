// The skills with a page of their own at /skills/<slug>: the same list as backend/application/skill_pages.py, which
// backend/tests/test_skill_pages.py checks.
import { skillLabel } from './skillLabels'
import { professionPath, professionSlug } from './professionPages'

export const SKILL_PAGES = [
  'sql', 'python', 'javascript', 'typescript', 'kotlin', 'bash', 'html', 'css', 'react.js', 'vue.js', 'angular.js',
  'node.js', 'spring', 'django', 'fastapi', 'rest api', 'microservices', 'postgresql', 'oracle', 'clickhouse',
  'mongodb', 'redis', 'kafka', 'rabbitmq', 'airflow', 'spark', 'etl', 'git', 'linux', 'docker', 'kubernetes',
  'ci/cd', 'jenkins', 'ansible', 'terraform', 'aws', 'azure', 'gcp', 'windows server', 'active directory', 'vmware',
  'cisco', 'networking', 'zabbix', 'siem', 'excel', 'powerbi', 'tableau', 'pandas', 'machine learning', 'pytorch', 'llm', 'rag',
  'bpmn', 'jira', 'confluence', 'figma', 'postman', 'selenium', 'playwright',
]

// These skills are professions here: their developers have a page already.
const PROFESSION_OF = {
  '1c': '1C Developer', java: 'Java Developer', go: 'Go Developer', 'c#': 'C# Developer', php: 'PHP Developer', 'c++': 'C++ Developer',
}

export const skillSlug = skill => professionSlug(skillLabel(skill))
const BY_SLUG = Object.fromEntries(SKILL_PAGES.map(skill => [skillSlug(skill), skill]))
export const SKILL_ROUTES = Object.keys(BY_SLUG).map(slug => `skills/${slug}`)
export const skillFromPage = page => BY_SLUG[page.replace(/^skills\//, '')] || null
// The page about a skill, or null when it has none.
export const skillPath = skill => {
  const name = String(skill).toLowerCase()
  if (PROFESSION_OF[name]) return professionPath(PROFESSION_OF[name])
  return SKILL_PAGES.includes(name) ? `/skills/${skillSlug(name)}` : null
}
