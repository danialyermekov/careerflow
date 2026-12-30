import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import { translations } from '../i18n'
import * as api from '../utils/api'
import SkillPage from './SkillPage'
import MarketVacancyList from '../components/MarketVacancyList'
import { savedSearchHref } from '../components/SavedSearches'
import { SKILL_PAGES, SKILL_ROUTES, skillFromPage, skillPath } from '../data/skillPages'
import seo from '../data/seo'
import { pageMetadata } from '../data/seoLocalized'

vi.mock('../utils/api')

let root, container
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  window.history.replaceState({}, '', '/')
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
  api.getMarketVacancies.mockResolvedValue({ total: 0, offset: 0, items: [] })
  api.getMarketCompanies.mockResolvedValue({ total: 0, items: [] })
})
afterEach(() => { act(() => root.unmount()); container.remove(); vi.resetAllMocks(); window.history.replaceState({}, '', '/') })

const render = async (node, lang = 'ru') => act(async () => root.render(<AppProvider initialLanguage={lang}>{node}</AppProvider>))
const react = {
  country: 'KZ', updated: '2026-12-24', skill: 'react.js', total: 1000, open: 120, share: .12, in_country: 20, remote: 100, new_7d: 30, junior: 15,
  professions: [{ profession: 'Frontend Developer', slug: 'frontend-developer', open: 80, share: .6 }],
  with: [{ skill: 'typescript', open: 70, share: .58 }, { skill: 'java', open: 20, share: .17 }, { skill: 'agile', open: 10, share: .08 }],
  with_salary: 0, period: 'month', groups: [], levels: [{ level: 'junior', open: 15, groups: [] }],
  history: { counted_since: '2026-12-23', compared_from: '2026-12-23', change: .01, notes: [],
    series: [{ day: '2026-12-23', open: 110, share: .11, reconstructed: false }, { day: '2026-12-24', open: 120, share: .12, reconstructed: false }] },
}

test('what a skill pays stands next to the median of the whole market', async () => {
  const pay = (median, count) => ({ currency: 'KZT', median, count, p25: median - 100000, p75: median + 100000 })
  api.getMarketSkill.mockResolvedValue({ ...react, with_salary: 9, groups: [pay(900000, 9)], market_salary: pay(700000, 770) })
  await render(<SkillPage page="skills/react" />)
  expect(container.querySelector('[aria-labelledby="skill-salaries"]').textContent).toMatch(/900.000.*Медиана по всем IT-вакансиям: 700.000.₸ в месяц \(вакансий: 770\)/)
})

test('every skill has an address and metadata; languages lead to the pages of their developers', () => {
  expect(new Set(SKILL_ROUTES).size).toBe(SKILL_PAGES.length)
  for (const route of ['skills', ...SKILL_ROUTES]) expect(seo.pages[`/${route}`].title).toMatch(/CareerFlow$/)
  expect(skillPath('powerbi')).toBe('/skills/power-bi')
  expect(skillPath('java')).toBe('/professions/java-developer')
  expect(skillPath('agile')).toBeNull()
  expect(skillFromPage('skills/react')).toBe('react.js')
  expect(skillFromPage('skills/unknown')).toBeNull()
})

test('shows who asks for the skill, with what, and only the vacancies that ask for it', async () => {
  api.getMarketSkill.mockResolvedValue(react)
  await render(<SkillPage page="skills/react" />)
  const text = translations.ru.shell.skillPage
  expect(container.querySelector('h1').textContent).toBe(text.title('React'))
  expect(api.getMarketSkill).toHaveBeenCalledWith('react.js', 'KZ')
  expect(container.querySelector('dl').textContent).toContain('120')
  expect(container.querySelector('[aria-labelledby="skill-professions"] a').getAttribute('href')).toBe('/ru/professions/frontend-developer')
  const rows = [...container.querySelectorAll('[aria-labelledby="skill-with"] tbody th')]
  expect(rows.map(row => [row.textContent, row.querySelector('a')?.getAttribute('href')])).toEqual([
    ['TypeScript', '/ru/skills/typescript'], ['Java', '/ru/professions/java-developer'], ['Agile', undefined]])
  expect(container.querySelector('[aria-labelledby="market-levels"] a').getAttribute('href')).toBe('/ru/market?skill=react.js&level=junior#market-vacancies')
  expect(api.getMarketVacancies).toHaveBeenCalledWith(expect.objectContaining({ skill: 'react.js' }))
  expect(api.getMarketCompanies).toHaveBeenCalledWith(expect.objectContaining({ skill: 'react.js' }))
})

test('says where to learn the skill: our own tasks and free courses', async () => {
  api.getMarketSkill.mockResolvedValue(react)
  api.getSkillCourses.mockResolvedValue({ skill: 'react.js', items: [{ title: 'React с нуля', platform: 'Stepik', language: 'ru', hours: 12, access: null, url: 'https://stepik.org/course/1' }] })
  await render(<SkillPage page="skills/react" />)
  const card = () => container.querySelector('[aria-labelledby="skill-learn"]')
  expect(api.getSkillCourses).toHaveBeenCalledWith('react.js', 'ru')
  expect(card().querySelector('a').getAttribute('href')).toBe('https://stepik.org/course/1')
  expect(card().textContent).toContain('Stepik · Русский · 12 ч · бесплатно')

  api.getSkillCourses.mockRejectedValue(new Error('503'))  // the page does without the courses
  await render(<SkillPage key="docker" page="skills/docker" />)
  expect(card()).toBeNull()
  expect(container.querySelector('[role="alert"]')).toBeNull()
  await render(<SkillPage key="sql" page="skills/sql" />)
  expect([...card().querySelectorAll('a')].map(link => link.getAttribute('href'))).toEqual(['/ru/learn'])
})

test('a skill nobody asks for now says so instead of empty tables', async () => {
  api.getMarketSkill.mockResolvedValue({ ...react, open: 0, share: 0, professions: [], with: [], history: null })
  await render(<SkillPage page="skills/react" />)
  expect(container.textContent).toContain(translations.ru.shell.skillPage.none('React'))
  expect(container.querySelector('table')).toBeNull()
})

test('the list of skills shows the numbers and keeps the market in its links', async () => {
  window.history.replaceState({}, '', '/skills?country=ru')
  api.getMarketSkills.mockResolvedValue({ total: 1000, items: [{ skill: 'sql', slug: 'sql', open: 500, share: .5 }, { skill: 'ci/cd', slug: 'ci-cd', open: 200, share: .2 }] })
  await render(<SkillPage page="skills" />, 'en')
  expect([...container.querySelectorAll('section li')].map(row => [row.textContent, row.querySelector('a').getAttribute('href')]))
    .toEqual([['SQL50050%', '/skills/sql?country=ru'], ['CI/CD20020%', '/skills/ci-cd?country=ru']])
})

test('the market takes a skill from the address and lets it go with its chip', async () => {
  window.history.replaceState({}, '', '/market?skill=react.js')
  await render(<MarketVacancyList profession={null} place={null} level={null} />)
  expect(api.getMarketVacancies).toHaveBeenLastCalledWith(expect.objectContaining({ skill: 'react.js' }))
  const chip = [...container.querySelectorAll('button')].find(button => button.getAttribute('aria-label')?.includes('React') || button.parentElement.textContent.startsWith('React'))
  await act(async () => chip.click())
  expect(api.getMarketVacancies.mock.lastCall[0].skill).toBeUndefined()
  expect(window.location.search).toBe('')
})

test('a saved search keeps its skill in the link', () => {
  expect(savedSearchHref({ filters: { skill: 'react.js', level: 'junior' } }, 'ru')).toBe('/ru/market?level=junior&skill=react.js')
})

test('the other market starts without the company clicked in this one, and loads its lists once', async () => {
  api.getMarketSkill.mockResolvedValue(react)
  api.getMarketCompanies.mockResolvedValue({ total: 1, items: [{ company: 'Kaspi', open: 5, junior: 0, professions: [], top_skills: [] }] })
  await render(<SkillPage page="skills/react" />)
  const button = name => [...container.querySelectorAll('button')].find(item => item.textContent.includes(name))
  await act(async () => button('Kaspi').click())
  await act(async () => new Promise(resolve => setTimeout(resolve, 400)))
  expect(window.location.search).toContain('q=Kaspi')
  api.getMarketVacancies.mockClear()
  api.getMarketCompanies.mockClear()
  await act(async () => button('Россия').click())
  await act(async () => new Promise(resolve => setTimeout(resolve, 400)))
  expect(window.location.search).toBe('?country=ru')
  expect(api.getMarketCompanies).toHaveBeenCalledTimes(1)
  expect(api.getMarketVacancies.mock.calls.map(([filters]) => [filters.country, filters.q || ''])).toEqual([['RU', '']])
})

test('a skill in the address of the market is found by the name people write', async () => {
  window.history.replaceState({}, '', '/market?skill=React')
  await render(<MarketVacancyList country="KZ" />)
  expect(api.getMarketVacancies).toHaveBeenCalledWith(expect.objectContaining({ skill: 'react.js' }))
})

test('networking has a page, and its Russian name stands in sentences that need a case', async () => {
  expect(skillPath('networking')).toBe('/skills/networking')
  api.getMarketSkill.mockResolvedValue({ ...react, skill: 'networking' })
  await render(<SkillPage page="skills/networking" />)
  expect(container.querySelector('h1').textContent).toMatch(/^Сети в /)
  expect(container.textContent).toContain('Что просят вместе с навыком «Сети»')
  expect(container.textContent).toContain('У кого просят навык «Сети»')
  expect(pageMetadata('/skills/networking', 'ru', translations.ru).title).toContain('Вакансии с навыком «Сети» в Казахстане')
  expect(pageMetadata('/skills/sql', 'ru', translations.ru).title).toContain('Вакансии с SQL в Казахстане')
})
