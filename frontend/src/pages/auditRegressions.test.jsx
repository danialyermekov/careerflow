import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { Simulate } from 'react-dom/test-utils'
import { AppProvider } from '../context/AppContext'
import * as auth from '../context/AuthContext'
import { translations } from '../i18n'
import * as api from '../utils/api'
import { clearPrivateBrowserState, getGuestHeaders } from '../utils/supabase'
import { CLI_RETURN_KEY, CLI_RETURN_TTL_MS, rememberCliReturn, takeCliReturn } from '../utils/authReturn'
import { stripMarkdown } from './results/AdvisorChat'
import MarketVacancyList from '../components/MarketVacancyList'
import Form from './Form'
import Results from './Results'
import LearnPage from './LearnPage'

vi.mock('../utils/api')

let container, root

beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  localStorage.clear()
  sessionStorage.clear()
  window.history.replaceState({}, '', '/')
  HTMLElement.prototype.scrollIntoView = vi.fn()
  api.getMarket.mockResolvedValue({ series: [], professions: [], skills: [], snapshot: { open: 0, country: 0, remote: 0, sources: {} } })
  api.getMarketVacancies.mockResolvedValue({ total: 0, offset: 0, items: [], cities: [] })
  api.getRecommendationHistory.mockResolvedValue({ items: [] })
  api.getRecommendationState.mockResolvedValue({ progress: {} })
  api.saveRoadmapProgress.mockResolvedValue({})
  api.saveCourseFilterPreferences.mockResolvedValue({})
  api.getTrialStatus.mockResolvedValue({ available: false, remaining: 0, total: 3 })
  api.getApplications.mockResolvedValue({ items: [], summary: null })
  container = document.createElement('div')
  document.body.appendChild(container)
  root = createRoot(container)
})

afterEach(() => {
  act(() => root.unmount())
  container.remove()
  vi.restoreAllMocks()
})

const wait = ms => act(async () => { await new Promise(r => setTimeout(r, ms)) })

test('F04: stripMarkdown keeps C#, F#, snake_case, comparisons, and ranges intact', () => {
  const sent = 'C# is asked for in 40 vacancies, F# in 2. Salary 500 000 - 700 000 KZT, juniors > 30%. Use train_test_split and group_by.'
  expect(stripMarkdown(sent)).toBe(sent)
  expect(stripMarkdown('# Heading\n- one\n> quote\n**bold** _em_ `code` [site](https://e.com)')).toBe(
    'Heading\n\u2022 one\nquote\nbold em code site'
  )
})

test('F12: sign-out clears AI consent and target profession keys', () => {
  sessionStorage.setItem('careerflow-ai-consent', 'true')
  sessionStorage.setItem('careerflow-target:abc', 'QA Engineer')
  localStorage.setItem('careerflow-ai-consent', 'true')
  localStorage.setItem('careerflow-target:abc', 'QA Engineer')
  clearPrivateBrowserState({ guest: true })
  expect(sessionStorage.getItem('careerflow-ai-consent')).toBeNull()
  expect(sessionStorage.getItem('careerflow-target:abc')).toBeNull()
  expect(localStorage.getItem('careerflow-ai-consent')).toBeNull()
  expect(localStorage.getItem('careerflow-target:abc')).toBeNull()
})

test('F08: CLI return expires after 10 minutes', () => {
  vi.spyOn(Date, 'now').mockReturnValue(1_000_000)
  rememberCliReturn('/cli?code=ABCD-EFGH')
  expect(takeCliReturn(1_000_000 + CLI_RETURN_TTL_MS - 1000)).toBe('/cli?code=ABCD-EFGH')
  rememberCliReturn('/cli?code=WXYZ-1234')
  expect(takeCliReturn(1_000_000 + CLI_RETURN_TTL_MS + 1000)).toBeNull()
  expect(sessionStorage.getItem(CLI_RETURN_KEY)).toBeNull()
})

test('F13: getGuestHeaders does not throw when storage quota is exceeded', () => {
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
    throw new DOMException('full', 'QuotaExceededError')
  })
  expect(() => getGuestHeaders()).not.toThrow()
  expect(getGuestHeaders()['X-Guest-Token']).toBeTruthy()
})

test('F02 and F01: onlyNew resets offset and filters export; minSalary >= 10000 is full amount', async () => {
  const job = (i, isNew) => ({
    title: `${isNew ? 'NEW' : 'OLD'} ${i}`,
    url: `https://hh.kz/vacancy/${i}`,
    source: 'hh',
    source_id: String(i),
    company: `Co${i}`,
    skills: ['sql'],
    is_new: isNew,
    published_at: '2026-12-29T10:00:00Z',
    location_country: 'KZ',
  })
  const all = Array.from({ length: 40 }, (_, i) => job(i, i % 2 === 0))
  const fresh = all.filter(j => j.is_new)
  api.getMarketVacancies.mockImplementation(params => {
    const src = params.onlyNew ? fresh : all
    const o = params.offset || 0
    return Promise.resolve({ total: src.length, offset: o, items: src.slice(o, o + params.limit), cities: [] })
  })
  window.history.replaceState({}, '', '/market?new_since=2026-12-25T00:00:00Z&search_id=s1')
  await act(async () => {
    root.render(<AppProvider initialLanguage="en"><MarketVacancyList /></AppProvider>)
  })
  await wait(20)
  const showMore = [...container.querySelectorAll('button')].find(b => /show/i.test(b.textContent))
  await act(async () => showMore.click())
  await wait(20)
  expect(container.textContent).toContain('OLD 21')
  const onlyNewCb = [...container.querySelectorAll('label')].find(l => /new/i.test(l.textContent)).querySelector('input[type=checkbox]')
  await act(async () => { onlyNewCb.checked = true; Simulate.change(onlyNewCb) })
  await wait(20)
  expect(api.getMarketVacancies.mock.calls.at(-1)[0].offset).toBe(0)
  expect(container.textContent).not.toContain('OLD ')

  const moreBtn = [...container.querySelectorAll('button')].find(b => /more filters/i.test(b.textContent))
  await act(async () => moreBtn.click())
  const numInput = container.querySelector('input[type=number]')
  await act(async () => { numInput.value = '450000'; Simulate.change(numInput) })
  await act(async () => { Simulate.keyDown(numInput, { key: 'Enter' }) })
  await wait(20)
  expect(api.getMarketVacancies.mock.calls.at(-1)[0].minSalary).toBe(450000)

  // Verify export passes newSince and onlyNew
  vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:test')
  vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  const callsBefore = api.getMarketVacancies.mock.calls.length
  const exportBtn = [...container.querySelectorAll('button')].find(b => /download/i.test(b.textContent))
  await act(async () => exportBtn.click())
  const csvBtn = [...container.querySelectorAll('button')].find(b => /csv/i.test(b.textContent))
  await act(async () => csvBtn.click())
  await wait(20)
  const exportParams = api.getMarketVacancies.mock.calls.slice(callsBefore)[0][0]
  expect(exportParams.onlyNew).toBe(true)
  expect(exportParams.newSince).toBe('2026-12-25T00:00:00Z')
})

test('F10: resume upload preserves skills added while parsing is in flight', async () => {
  let resolveResume
  api.parseResume.mockImplementation(() => new Promise(r => { resolveResume = r }))
  await act(async () => {
    root.render(<AppProvider initialLanguage="en"><Form onSubmit={() => {}} /></AppProvider>)
  })
  const fileInput = container.querySelector('input[type=file]')
  const file = new File(['SQL Excel'], 'cv.txt', { type: 'text/plain' })
  await act(async () => { Simulate.change(fileInput, { target: { files: [file] } }) })
  const skillInput = container.querySelector('input[role=combobox]')
  for (const s of ['Python', 'Docker']) {
    await act(async () => { skillInput.value = s; Simulate.change(skillInput) })
    await act(async () => { Simulate.keyDown(skillInput, { key: 'Enter' }) })
  }
  await act(async () => resolveResume({ skills: ['SQL', 'Excel'], unknown: [], role: '' }))
  await wait(20)
  expect(container.textContent).toContain('Python')
  expect(container.textContent).toContain('Docker')
  expect(container.textContent).toContain('SQL')
})

test('F06 and F07: filter reset clears busy state; failed clearHistory keeps items and alerts', async () => {
  const course = (platform, title) => ({ title, platform, course_url: `https://e.com/${title}`, price_type: 'free', language: 'en', level: 'Beginner' })
  const gap = { Programming: { tableau: { courses: [course('Stepik', 'A'), course('Coursera', 'B')] } } }
  const result = {
    session_id: 's1', top_profession: 'Data Analyst', final_scores: { 'Data Analyst': 0.8 },
    skill_scores: { 'Data Analyst': 1 }, demand_scores: {}, roadmap_with_courses: gap,
    full_roadmap: { Programming: ['tableau'] }, _formData: { skills: ['sql'] },
    roadmaps_by_profession: { 'Data Analyst': { full: { Programming: ['tableau'] }, gap: { Programming: ['tableau'] }, roadmap_with_courses: gap } },
  }
  let answer
  api.filterCourses.mockImplementation(() => new Promise(r => { answer = r }))
  window.history.replaceState({ resultsTab: 'roadmap' }, '')
  await act(async () => { root.render(<AppProvider initialLanguage="en"><Results results={result} /></AppProvider>) })
  const platform = [...container.querySelectorAll('select')].find(s => [...s.options].some(o => o.value === 'Stepik'))
  await act(async () => { Simulate.change(platform, { target: { value: 'Stepik' } }) })
  expect(container.querySelector('[aria-busy="true"]')).not.toBeNull()
  await act(async () => { Simulate.change(platform, { target: { value: 'all' } }) })
  await act(async () => answer({ courses_by_skills: { tableau: [course('Stepik', 'x')] } }))
  await wait(20)
  expect(container.querySelector('[aria-busy="true"]')).toBeNull()

  // F07
  vi.spyOn(auth, 'useAuth').mockReturnValue({ user: { id: 'u' }, loading: false })
  vi.spyOn(window, 'confirm').mockReturnValue(true)
  api.getRecommendationHistory.mockResolvedValue({
    items: [{ id: 'old', createdAt: '2026-12-01T10:00:00Z', top_profession: 'QA Engineer', results: { session_id: 'old', final_scores: {}, _formData: { skills: [] } } }],
  })
  api.clearRecommendationHistory.mockRejectedValue(new Error('500'))
  window.history.replaceState({ resultsTab: 'history' }, '')
  act(() => root.unmount())
  root = createRoot(container)
  await act(async () => { root.render(<AppProvider initialLanguage="en"><Results results={result} /></AppProvider>) })
  await wait(20)
  const clearBtn = [...container.querySelectorAll('button')].find(b => b.textContent.trim() === translations.en.results.clearHistory)
  await act(async () => clearBtn.click())
  await wait(20)
  expect(container.querySelector('#results-panel').textContent).toContain('QA Engineer')
  expect(container.querySelector('[role="alert"]')?.textContent).toContain(translations.en.beta.clearHistoryError)
})

test('F11: LearnPage merges solved tasks from localStorage before writing', async () => {
  localStorage.setItem('careerflow-learn-sql', JSON.stringify({ solved: ['q1'], topic: 't1', drafts: {} }))
  const sqlPlan = {
    skill: 'sql', intro: 'i',
    topics: [{ id: 't1', title: 'T', summary: 's', materials: [], tasks: [
      { id: 'q1', prompt: 'p1', ordered: false, expected: { columns: 1, rows: [[1]] } },
      { id: 'q2', prompt: 'p2', ordered: false, expected: { columns: 1, rows: [[1]] } },
    ] }],
    dataset: { description: 'd', schema: ['CREATE TABLE a (b int)'] },
  }
  api.getLearningPlan.mockResolvedValue(sqlPlan)
  vi.doMock('../utils/sqlPractice', () => ({ runSqlTask: vi.fn().mockResolvedValue({ status: 'ok', verdict: 'pass' }) }))
  // Simulate another tab writing 'q2' right after this tab mounted with only 'q1'
  await act(async () => { root.render(<AppProvider initialLanguage="en"><LearnPage skill="sql" /></AppProvider>) })
  localStorage.setItem('careerflow-learn-sql', JSON.stringify({ solved: ['q1', 'q2'], topic: 't1', drafts: {} }))
  const ta = container.querySelector('textarea')
  await act(async () => { ta.value = 'SELECT 1'; Simulate.change(ta) })
  await wait(20)
  expect(JSON.parse(localStorage.getItem('careerflow-learn-sql')).solved).toEqual(['q1', 'q2'])
})
