// Short and Russian spellings of skills in the profile's skill field -> the name the site shows. The server knows them
// too (backend/domain/skill_synonyms.py); backend/tests/test_skill_suggestions.py checks that every one is recognised.
export const SYNONYMS = {
  'ml': 'Machine learning', 'ai': 'Machine learning', 'ии': 'Machine learning', 'нейросети': 'Machine learning',
  'машинное обучение': 'Machine learning', 'искусственный интеллект': 'Machine learning',
  'bi': 'Power BI', 'js': 'JavaScript', 'ts': 'TypeScript', 'k8s': 'Kubernetes', 'golang': 'Go', 'postgres': 'PostgreSQL',
  'питон': 'Python', 'пайтон': 'Python', 'джава': 'Java', 'джаваскрипт': 'JavaScript', 'тайпскрипт': 'TypeScript',
  'голанг': 'Go', 'котлин': 'Kotlin', 'свифт': 'Swift', 'с++': 'C++', 'с#': 'C#', 'си шарп': 'C#',
  'скл': 'SQL', 'эскюэль': 'SQL', 'постгрес': 'PostgreSQL', 'монго': 'MongoDB', 'докер': 'Docker',
  'кубернетес': 'Kubernetes', 'кубер': 'Kubernetes', 'линукс': 'Linux', 'гит': 'Git', 'гитхаб': 'Git',
  'эксель': 'Excel', 'ексель': 'Excel', 'пауэр би': 'Power BI', 'табло': 'Tableau', 'фигма': 'Figma',
  'фотошоп': 'Adobe Photoshop', 'реакт': 'React', 'джанго': 'Django', 'статистика': 'Statistics', 'джира': 'Jira',
  '1с': '1C',
}
