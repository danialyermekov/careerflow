// Every profession the vacancy classifier assigns (backend/ingestion/classify.py) has a public page at
// /professions/<slug>. backend/tests/test_profession_pages.py checks this list and the slug rule against the
// backend's, and seo.json holds each page's English title and description.
export const PROFESSION_NAMES = [
  'Machine Learning Engineer',
  'AI Engineer',
  'Data Scientist',
  'Data Engineer',
  'Business Analyst',
  'System Analyst',
  'Data Analyst',
  'Product Manager',
  'Project Manager',
  'UI/UX Designer',
  'QA Engineer',
  'Mobile Developer',
  'Frontend Developer',
  'Full-stack Developer',
  'Backend Developer',
  '1C Developer',
  'Cloud Engineer',
  'Security Engineer',
  'System Administrator',
  'IT Support Specialist',
  'Solutions Architect',
  'Software Engineer',
  'Embedded Engineer',
]

// Developers of one language (backend/domain/languages.py): pages of their own, counted inside LANGUAGE_PROFESSIONS.
export const LANGUAGE_NAMES = [
  'Java Developer',
  'Python Developer',
  'Go Developer',
  'C# Developer',
  'PHP Developer',
  'C++ Developer',
]
export const LANGUAGE_PROFESSIONS = ['Backend Developer', 'Software Engineer', 'Embedded Engineer']
export const PAGE_NAMES = [...PROFESSION_NAMES, ...LANGUAGE_NAMES]

// 'UI/UX Designer' -> 'ui-ux-designer', 'C++ Developer' -> 'cpp-developer'; the same rule as application/profession_pages.py.
export const professionSlug = name => name.toLowerCase().replace(/\+/g, 'p').replace(/#/g, 'sharp').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '')
// The profession a link names in any case, or as a page's slug; '' for one that is not followed.
export const professionFromLink = value => PAGE_NAMES.find(name => professionSlug(name) === professionSlug(value || '')) || ''
export const professionPath = name => `/professions/${professionSlug(name)}`
export const PROFESSION_PAGES = PAGE_NAMES.map(name => `professions/${professionSlug(name)}`)
export const professionFromPage = page => PAGE_NAMES.find(name => `professions/${professionSlug(name)}` === page) || null
