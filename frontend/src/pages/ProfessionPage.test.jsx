import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import { translations } from '../i18n'
import * as api from '../utils/api'
import ProfessionPage from './ProfessionPage'
import { forgetTelegramBot } from '../components/TelegramFollow'
import { LANGUAGE_NAMES, PAGE_NAMES, PROFESSION_NAMES, professionFromPage, professionSlug } from '../data/professionPages'
import seo from '../data/seo'

vi.mock('../utils/api')

let root, container
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
  api.getMarketVacancies.mockResolvedValue({ total: 0, offset: 0, items: [] })
})
afterEach(() => { act(() => root.unmount()); container.remove(); vi.resetAllMocks() })

const render = async (node, lang = 'en') => act(async () => root.render(<AppProvider initialLanguage={lang}>{node}</AppProvider>))
const market = {
  days: 30, updated: '2026-12-16', counted_since: '2026-12-15',
  series: [{ day: '2026-12-15', open: 100, new: 3, reconstructed: false }, { day: '2026-12-16', open: 103, new: 4, reconstructed: false }],
  professions: [{ profession: 'Data Analyst', open: 103, change: 3, series: [100, 103] }, { profession: 'QA Engineer', open: 199, change: 0, series: [199, 199] }],
  skills: [{ skill: 'sql', open: 80, share: .78, change: 0 }],
  snapshot: { open: 103, country: 20, remote: 83, sources: {} },
}

test('slugs are readable, unique and each page has search metadata', () => {
  expect(professionSlug('UI/UX Designer')).toBe('ui-ux-designer')
  expect(professionSlug('1C Developer')).toBe('1c-developer')
  expect(professionFromPage('professions/data-analyst')).toBe('Data Analyst')
  expect(professionFromPage('professions/unknown')).toBeNull()
  expect(professionFromPage('professions/csharp-developer')).toBe('C# Developer')
  const slugs = PAGE_NAMES.map(professionSlug)
  expect(new Set(slugs).size).toBe(PAGE_NAMES.length)
  for (const { professions } of [translations.ru, translations.kk]) for (const name of PAGE_NAMES) expect(professions[name]).toBeTruthy()
  for (const slug of slugs) expect(seo.pages[`/professions/${slug}`].title).toMatch(/CareerFlow$/)
  expect(seo.pages['/professions']).toBeTruthy()
})

test('shows demand, skills, the salary median with its sample and the open vacancies', async () => {
  api.getMarket.mockResolvedValue(market)
  api.getMarketSalaries.mockResolvedValue({ open: 103, with_salary: 12, period: 'month', groups: [{ currency: 'USD', count: 12, median: 2500, p25: 1800, p75: 3200 }] })
  await render(<ProfessionPage page="professions/data-analyst" />, 'ru')
  const text = translations.ru.shell.professionPage
  expect(container.querySelector('h1').textContent).toBe(text.title(translations.ru.professions['Data Analyst']))
  expect(api.getMarket).toHaveBeenCalledWith('Data Analyst', 30, { place: '', level: '' })
  expect(api.getMarketSalaries).toHaveBeenCalledWith('Data Analyst')
  expect(api.getMarketVacancies).toHaveBeenCalledWith(expect.objectContaining({ profession: 'Data Analyst' }))
  expect(container.querySelector('[aria-labelledby="profession-skills"]').textContent).toContain('78%')
  const salaries = container.querySelector('[aria-labelledby="profession-salaries"]').textContent
  expect(salaries).toContain(text.salarySample('12', '103'))
  expect(salaries).toMatch(/2\s?500/)
})

test('shows every level with its vacancies, its salary in the currency of the market and a link to them', async () => {
  api.getMarket.mockResolvedValue(market)
  const usd = { currency: 'USD', count: 9, median: 3000, p25: 2000, p75: 4000 }
  const level = (name, open, groups = []) => ({ level: name, open, with_salary: 0, period: 'month', groups })
  api.getMarketSalaries.mockResolvedValue({ open: 103, with_salary: 0, period: 'month', groups: [], levels: [
    level('junior', 12), level('junior-1-3', 30, [usd, { currency: 'KZT', count: 5, median: 450000, p25: 300000, p75: 600000 }]), level('middle', 7, [usd]), level('senior', 0), level('lead', 1)] })
  await render(<ProfessionPage page="professions/data-analyst" />, 'ru')
  const text = translations.ru.shell
  const rows = [...container.querySelectorAll('[aria-labelledby="market-levels"] tbody tr')]
  expect(rows.map(row => row.querySelector('th').textContent)).toEqual(['junior', 'junior-1-3', 'middle', 'senior', 'lead'].map(name => text.marketPage.levels[name]))
  expect(rows.map(row => row.querySelector('a')?.getAttribute('href'))).toEqual(
    ['junior', 'junior-1-3', 'middle', undefined, 'lead'].map(name => name && `/ru/market?profession=Data+Analyst&level=${name}`))
  const [none, own, dollars] = rows.map(row => row.children)
  expect(none[2].textContent).toBe('—')
  expect(own[2].textContent).toMatch(/^450\s000\s₸ по 5 вакансиям$/)
  expect(dollars[2].textContent).toContain('$')
  // The band has one scale, so another currency is not drawn on it.
  expect([none, own, dollars].map(cells => cells[3].querySelector('span') !== null)).toEqual([false, true, false])
})

test('says so when too few postings state a salary', async () => {
  api.getMarket.mockResolvedValue(market)
  api.getMarketSalaries.mockResolvedValue({ open: 103, with_salary: 2, period: 'month', groups: [] })
  await render(<ProfessionPage page="professions/data-analyst" />)
  expect(container.textContent).toContain(translations.en.shell.professionPage.salaryNone)
})

test('the index links every profession, busiest first, and shows open count, median salary, junior share and top 3 skills', async () => {
  api.getMarketProfessions.mockResolvedValue({
    country: 'KZ',
    items: [
      { profession: 'QA Engineer', slug: 'qa-engineer', open: 199, junior: 40, junior_share: 0.201, top_skills: ['sql', 'python', 'jira'], salary: { currency: 'KZT', count: 12, median: 650000, p25: 500000, p75: 800000 } },
      { profession: 'Data Analyst', slug: 'data-analyst', open: 103, junior: 15, junior_share: 0.146, top_skills: ['sql', 'python', 'powerbi'], salary: { currency: 'USD', count: 10, median: 2500, p25: 1800, p75: 3200 } },
    ],
  })
  await render(<ProfessionPage page="professions" />, 'ru')
  const links = [...container.querySelectorAll('table tbody th a')]
  expect(links).toHaveLength(PROFESSION_NAMES.length)
  expect(links.slice(0, 2).map(link => link.getAttribute('href'))).toEqual(['/ru/professions/qa-engineer', '/ru/professions/data-analyst'])
  const firstRow = container.querySelector('table tbody tr').textContent
  expect(firstRow).toContain('199')
  expect(firstRow).toMatch(/650\s?000/)
  expect(firstRow).toContain('20%')
  expect(firstRow).toContain('SQL')
  expect(firstRow).toContain('Python')
  expect(firstRow).toContain('Jira')
  // Sort by median salary (Data Analyst $2500 = ~1.25M KZT > QA Engineer 650k KZT)
  const salarySort = [...container.querySelectorAll('table thead th button')][1]
  await act(async () => salarySort.click())
  expect(salarySort.closest('th').getAttribute('aria-sort')).toBe('descending')
  expect([...container.querySelectorAll('table tbody th a')].slice(0, 2).map(link => link.getAttribute('href')))
    .toEqual(['/ru/professions/data-analyst', '/ru/professions/qa-engineer'])
  // Toggle salary sort ascending
  await act(async () => salarySort.click())
  expect(salarySort.closest('th').getAttribute('aria-sort')).toBe('ascending')
  expect([...container.querySelectorAll('table tbody th a')].slice(0, 2).map(link => link.getAttribute('href')))
    .toEqual(['/ru/professions/qa-engineer', '/ru/professions/data-analyst'])
})

test('the index falls back to market summary when /market/professions is unavailable', async () => {
  api.getMarketProfessions.mockRejectedValue(new Error('404'))
  api.getMarket.mockResolvedValue(market)
  await render(<ProfessionPage page="professions" />)
  const links = [...container.querySelectorAll('table tbody th a')]
  expect(links).toHaveLength(PAGE_NAMES.length)
  expect(links.slice(0, 2).map(link => link.getAttribute('href'))).toEqual(['/professions/qa-engineer', '/professions/data-analyst'])
})

test('the index says so and offers a retry when no figures load', async () => {
  window.history.replaceState({}, '', '/professions')
  api.getMarketProfessions.mockRejectedValue(new Error('down'))
  api.getMarket.mockRejectedValue(new Error('down'))
  await render(<ProfessionPage page="professions" />)
  expect(container.querySelector('[role="alert"]').textContent).toContain(translations.en.shell.marketPage.error)
  const calls = api.getMarketProfessions.mock.calls.length
  await act(async () => [...container.querySelectorAll('button')].find(b => b.textContent === translations.en.product.retry).click())
  expect(api.getMarketProfessions.mock.calls.length).toBeGreaterThan(calls)
})

test('someone without skills can ask for a plan at the top and at the end, unless vacancies are too few for one', async () => {
  const text = translations.ru.shell.professionPage, onPlan = vi.fn()
  const buttons = () => [...container.querySelectorAll('button')].filter(node => node.textContent === text.planFromZero)
  api.getMarket.mockResolvedValue(market)
  await render(<ProfessionPage page="professions/data-analyst" onPlanFromZero={onPlan} />, 'ru')
  expect(api.getLearningPath).not.toHaveBeenCalled() // it has a limit, and 103 vacancies are enough
  expect(buttons()).toHaveLength(2)
  expect(buttons()[0].closest('header')).not.toBeNull()
  await act(async () => buttons()[1].click())
  expect(onPlan).toHaveBeenCalledWith('Data Analyst', 'KZ')
  api.getMarket.mockResolvedValue({ ...market, snapshot: { ...market.snapshot, open: 40 } })
  api.getLearningPath.mockResolvedValue({ total: 28, ready_before: 0, steps: [{ skill: 'python' }] })
  await render(<ProfessionPage page="professions/data-scientist" onPlanFromZero={onPlan} />, 'ru')
  expect(api.getLearningPath.mock.calls[0].slice(0, 2)).toEqual(['Data Scientist', []])
  expect(buttons()).toHaveLength(2)
  api.getLearningPath.mockResolvedValue({ total: 0, ready_before: 0, steps: [] })
  await render(<ProfessionPage page="professions/mobile-developer" onPlanFromZero={onPlan} />, 'ru')
  expect(buttons()).toHaveLength(0)
  expect(container.textContent).toContain(text.planFew)
  await render(<ProfessionPage page="professions/python-developer" onPlanFromZero={onPlan} />, 'ru')
  expect(buttons()).toHaveLength(0)
  expect(container.textContent).not.toContain(text.planFew)
})

test('offers to follow the profession in Telegram when the bot is set up', async () => {
  forgetTelegramBot()
  api.getMarket.mockResolvedValue(market)
  api.getMarketSalaries.mockResolvedValue({ open: 103, with_salary: 0, period: 'month', groups: [] })
  api.getTelegramBot.mockResolvedValue({ username: 'careerflow_live_bot' })
  await render(<ProfessionPage page="professions/data-analyst" />)
  expect(container.querySelector('a[href^="https://t.me/"]').getAttribute('href')).toBe('https://t.me/careerflow_live_bot?start=data-analyst')
  forgetTelegramBot()
})

test('selecting 2-4 professions on /professions shows compare bar and /professions/compare renders table with common skills and noindex', async () => {
  api.getMarketProfessions.mockResolvedValue({
    country: 'KZ',
    items: [
      { profession: 'Data Analyst', slug: 'data-analyst', open: 103, new_7d: 18, junior: 15, junior_share: 0.146, top_skills: ['sql', 'python', 'power bi'], skills: ['sql', 'python', 'power bi', 'excel'], salary: { currency: 'KZT', count: 10, median: 700000, p25: 500000, p75: 900000 }, salary_kzt: 700000 },
      { profession: 'Data Engineer', slug: 'data-engineer', open: 85, new_7d: 12, junior: 8, junior_share: 0.094, top_skills: ['sql', 'python', 'airflow'], skills: ['sql', 'python', 'airflow', 'spark'], salary: { currency: 'USD', count: 8, median: 3000, p25: 2000, p75: 4000 }, salary_kzt: 1500000 },
    ],
  })
  await render(<ProfessionPage page="professions" />, 'ru')
  const cmp = translations.ru.shell.professionPage.compare

  const checkboxes = [...container.querySelectorAll('input[type="checkbox"]')]
  expect(container.textContent).not.toContain(cmp.barBtn(2))

  await act(async () => checkboxes[0].click())
  await act(async () => checkboxes[1].click())
  const barLink = container.querySelector('a[href^="/ru/professions/compare?p="]')
  expect(barLink).not.toBeNull()
  expect(barLink.textContent).toBe(cmp.barBtn(2))
  expect(barLink.getAttribute('href')).toBe('/ru/professions/compare?p=data-analyst,data-engineer')

  // The choice is in the address, for Back from the comparison.
  expect(window.location.search).toBe('?p=data-analyst,data-engineer')

  // Unchecking hides the bar.
  await act(async () => checkboxes[1].click())
  expect(container.querySelector('a[href^="/ru/professions/compare?p="]')).toBeNull()

  // Opening /professions/compare?p=data-analyst,data-engineer renders metrics & common skills.
  window.history.replaceState({}, '', '/ru/professions/compare?p=data-analyst,data-engineer')
  act(() => root.unmount()); root = createRoot(container)
  await render(<ProfessionPage page="professions/compare" />, 'ru')
  expect(container.querySelector('h1').textContent).toBe(cmp.title)
  expect(container.textContent).toContain('+18')
  expect(container.textContent).toContain('+12')
  expect(container.textContent).toContain('15%')
  expect(container.textContent).toMatch(/700\s?000/)
  expect(container.textContent).toMatch(/1\s?500\s?000/)
  expect(container.textContent).toContain(cmp.rows.commonSkills)
  expect(container.textContent).toContain('SQL')
  expect(container.textContent).toContain('Python')

  // The comparison is changed on its own page, and its address follows.
  await act(async () => container.querySelector(`button[aria-label="${cmp.remove('Аналитик данных')}"]`).click())
  expect(window.location.search).toBe('?p=data-engineer')
  expect(container.querySelector('table')).toBeNull()
  expect(container.textContent).toContain(cmp.oneMore)
  const select = container.querySelector('select')
  expect([...select.options].map(option => option.value)).not.toContain('data-engineer')
  await act(async () => { select.value = 'data-analyst'; select.dispatchEvent(new Event('change', { bubbles: true })) })
  expect(window.location.search).toBe('?p=data-engineer,data-analyst')
  expect(container.querySelectorAll('thead th')).toHaveLength(2)

  // The arrows go through a closed list one by one, so with the keyboard nothing is added before Enter.
  const press = (key, value) => act(async () => {
    select.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }))
    if (value) { select.value = value; select.dispatchEvent(new Event('change', { bubbles: true })) }
  })
  select.focus()
  await press('ArrowDown', 'backend-developer')
  await press('ArrowDown', 'data-scientist')
  expect(window.location.search).toBe('?p=data-engineer,data-analyst')
  expect([...container.querySelectorAll('button')].some(button => button.textContent === cmp.addChosen)).toBe(true)
  await press('Enter')
  expect(window.location.search).toBe('?p=data-engineer,data-analyst,data-scientist')
  const remove = container.querySelector(`button[aria-label="${cmp.remove('Специалист по Data Science')}"]`)
  remove.focus()
  await act(async () => remove.click())
  expect(document.activeElement).toBe(container.querySelector('select')) // not lost with the button

  // Compare route must stay out of seo.json (and therefore out of sitemap.xml).
  expect(seo.pages['/professions/compare']).toBeUndefined()
  window.history.replaceState({}, '', '/')
})


test("the country switch shows Russia's market on the same page", async () => {
  window.history.replaceState({}, '', '/professions/data-analyst')
  api.getMarket.mockResolvedValue(market)
  api.getMarketSalaries.mockResolvedValue({ open: 103, with_salary: 2, period: 'month', groups: [] })
  await render(<ProfessionPage page="professions/data-analyst" />, 'ru')
  const russia = [...container.querySelectorAll('button')].find(node => node.textContent === translations.ru.shell.marketPage.countries.RU)
  await act(async () => russia.click())
  expect(window.location.search).toBe('?country=ru')
  expect(api.getMarket).toHaveBeenLastCalledWith('Data Analyst', 30, expect.objectContaining({ country: 'RU' }))
  expect(api.getMarketSalaries).toHaveBeenLastCalledWith('Data Analyst', 'RU')
  expect(container.textContent).not.toContain('Казахстане')
  window.history.replaceState({}, '', '/')
})

test('the other market starts without the company clicked in this one', async () => {
  window.history.replaceState({}, '', '/professions/data-analyst')
  api.getMarket.mockResolvedValue(market)
  api.getMarketSalaries.mockResolvedValue({ open: 103, with_salary: 2, period: 'month', groups: [] })
  api.getMarketCompanies.mockResolvedValue({ total: 1, items: [{ company: 'Kaspi', open: 5, junior: 0, professions: [], top_skills: [] }] })
  await render(<ProfessionPage page="professions/data-analyst" />, 'ru')
  const click = async name => act(async () => {
    [...container.querySelectorAll('button')].find(node => node.textContent.includes(name)).click()
    await new Promise(resolve => setTimeout(resolve, 400))
  })
  await click('Kaspi')
  expect(window.location.search).toContain('q=Kaspi')
  api.getMarketVacancies.mockClear()
  await click(translations.ru.shell.marketPage.countries.RU)
  expect(window.location.search).toBe('?country=ru')
  expect(api.getMarketVacancies.mock.calls.map(([filters]) => [filters.country, filters.q || ''])).toEqual([['RU', '']])
  window.history.replaceState({}, '', '/')
})

const summary = (profession, open) => ({ profession, slug: professionSlug(profession), open, new_7d: 1, junior: 0, junior_share: 0, top_skills: ['sql'], skills: ['sql'], salary: null, salary_kzt: null })
const overview = { country: 'KZ', items: [summary('Backend Developer', 200), summary('Software Engineer', 300)], languages: [summary('Java Developer', 90), summary('C# Developer', 40)] }

test('names the professions close by their skills, with what to learn for each', async () => {
  const rows = [['Data Analyst', ['sql', 'python', 'excel', 'git']], ['Data Engineer', ['sql', 'python', 'git', 'spark']], ['UI/UX Designer', ['figma']]]
  api.getMarket.mockResolvedValue(market)
  api.getMarketSalaries.mockResolvedValue({ open: 103, with_salary: 2, period: 'month', groups: [] })
  api.getMarketProfessions.mockResolvedValue({ country: 'KZ', languages: [], items: rows.map(([name, skills]) => ({ ...summary(name, 1200), skills })) })
  await render(<ProfessionPage page="professions/data-analyst" />, 'ru')
  const section = container.querySelector('[aria-labelledby="profession-related"]')
  expect([...section.querySelectorAll('a')].map(node => node.getAttribute('href'))).toEqual(['/ru/professions/data-engineer', '/ru/professions/compare?p=data-analyst,data-engineer'])
  expect([...section.querySelectorAll('dd')].map(node => node.textContent)).toEqual(['SQL, Python, Git', 'Spark'])
  expect(section.textContent).toContain('1\u00A0200 вакансий')
})

test('the index offers the languages with enough vacancies, apart from the professions', async () => {
  api.getMarketProfessions.mockResolvedValue(overview)
  await render(<ProfessionPage page="professions" />, 'ru')
  const section = container.querySelector('[aria-labelledby="professions-languages"]')
  expect([...section.querySelectorAll('table tbody th a')].map(link => link.getAttribute('href'))).toEqual(['/ru/professions/java-developer', '/ru/professions/csharp-developer'])
  expect(section.textContent).toContain('«Бэкенд-разработчик», «Инженер-программист» и «Embedded-разработчик»')
})

test('a market with too few vacancies in any language shows no languages', async () => {
  api.getMarketProfessions.mockResolvedValue({ ...overview, languages: [] })
  await render(<ProfessionPage page="professions" />)
  expect(container.querySelector('[aria-labelledby="professions-languages"]')).toBeNull()
})

test('Backend Developer links its languages, and a language links back to the professions it is counted in', async () => {
  api.getMarket.mockResolvedValue(market)
  api.getMarketSalaries.mockResolvedValue({ open: 0, with_salary: 0, period: 'month', groups: [] })
  api.getMarketProfessions.mockResolvedValue(overview)
  const links = () => [...container.querySelectorAll('[aria-labelledby="profession-languages"] a')].map(link => link.getAttribute('href'))
  await render(<ProfessionPage key="a" page="professions/backend-developer" />)
  expect(links()).toEqual(['/professions/java-developer', '/professions/csharp-developer'])
  await render(<ProfessionPage key="b" page="professions/java-developer" />)
  expect(api.getMarket).toHaveBeenLastCalledWith('Java Developer', 30, { place: '', level: '' })
  expect(links()).toEqual(['/professions/backend-developer', '/professions/software-engineer', '/professions/embedded-engineer', '/professions/csharp-developer'])
  await render(<ProfessionPage key="c" page="professions/data-analyst" />)
  expect(links()).toEqual([])
  expect(LANGUAGE_NAMES).toHaveLength(6)
})

test('an empty comparison offers pairs and is never a dead end', async () => {
  api.getMarketProfessions.mockResolvedValue({ country: 'KZ', items: [], languages: [] })
  window.history.replaceState({}, '', '/ru/professions/compare')
  await render(<ProfessionPage page="professions/compare" />, 'ru')
  const pair = [...container.querySelectorAll('main button')].find(button => button.textContent.includes('Фронтенд'))
  expect(container.textContent).not.toContain('Java') // no language has vacancies here
  await act(async () => pair.click())
  expect(window.location.search).toBe('?p=frontend-developer,backend-developer')
  expect(container.querySelector('table')).not.toBeNull()
  window.history.replaceState({}, '', '/')
})

test('the index offers no language to compare before it knows which have enough vacancies', async () => {
  let answer
  api.getMarketProfessions.mockReturnValue(new Promise(resolve => { answer = resolve }))
  await render(<ProfessionPage page="professions" />)
  expect(container.querySelector('[aria-labelledby="professions-languages"]')).toBeNull()
  await act(async () => answer(overview))
  expect(container.querySelector('[aria-labelledby="professions-languages"]').textContent).toContain('Java')
  expect(container.querySelector('[aria-labelledby="professions-languages"]').textContent).not.toContain('PHP')
})

test('a card without a median says there is little data, but only once the figures are known', async () => {
  const text = translations.ru.shell.professionPage
  api.getMarketProfessions.mockResolvedValue({ country: 'KZ', items: [
    { profession: 'QA Engineer', slug: 'qa-engineer', open: 199, junior: 40, junior_share: 0.201, top_skills: [], salary: { currency: 'KZT', count: 12, median: 650000, p25: 500000, p75: 800000 } },
    { profession: 'Data Scientist', slug: 'data-scientist', open: 22, junior: 2, junior_share: 0.1, top_skills: [], salary: null },
  ] })
  await render(<ProfessionPage page="professions" />, 'ru')
  const rows = () => [...container.querySelectorAll('table tbody tr')].map(row => row.textContent)
  expect(rows()[0]).not.toContain(text.salaryFew)
  expect(rows()[1]).toContain(text.salaryFew)
  act(() => root.unmount()); root = createRoot(container)
  api.getMarketProfessions.mockRejectedValue(new Error('404'))
  api.getMarket.mockResolvedValue(market)
  await render(<ProfessionPage page="professions" />, 'ru')
  expect(rows()[0]).not.toContain(text.salaryFew)
})

