import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import { translations } from '../i18n'
import * as api from '../utils/api'
import { skillLabel } from '../data/skillLabels'
import { Simulate } from 'react-dom/test-utils'
import MarketPage from './MarketPage'
import Hero from './Hero'

vi.mock('../utils/api')

let root, container
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  window.history.replaceState({}, '', '/')
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
  localStorage.clear()
  sessionStorage.clear()
  api.getMarketVacancies.mockResolvedValue({ total: 0, offset: 0, items: [] })
  api.getMarketCompanies.mockResolvedValue({ country: 'KZ', items: [] })
  api.matchMarketVacancies.mockResolvedValue({ total: 0, offset: 0, counts: { all: 0, exact: 0, one: 0, almost: 0, matched: 0 }, items: [] })
})
afterEach(() => { act(() => root.unmount()); container.remove(); vi.resetAllMocks() })

const render = async (node, lang = 'en') => act(async () => root.render(<AppProvider initialLanguage={lang}>{node}</AppProvider>))
const day = (date, open, reconstructed = false) => ({ day: date, open, new: reconstructed ? 0 : 3, reconstructed })
const counted = series => series.find(point => !point.reconstructed)?.day ?? null
const market = (series, extra = {}) => ({
  days: 30, updated: '2026-12-17T06:00:00Z', counted_since: counted(series), compared_from: counted(series), series,
  professions: [
    { profession: 'Data Analyst', open: 103, change: -3, series: [106, 100, 103].slice(-series.length) },
    { profession: 'QA Engineer', open: 199, change: -4, series: [203, 190, 199].slice(-series.length) },
  ],
  skills: [{ skill: 'sql', open: 900, share: .2234, change: .012 }, { skill: 'ci/cd', open: 700, share: .21, change: 0 }],
  snapshot: { open: 3645, country: 553, remote: 3092, sources: { freehire: 3093 } }, ...extra,
})

test('shows today, the daily line and per-skill shares with readable names', async () => {
  api.getMarket.mockResolvedValue(market([day('2026-12-15', 3700, true), day('2026-12-16', 3645)]))
  await render(<MarketPage />)
  const text = translations.en.shell.marketPage
  expect(container.querySelector('h1').textContent).toBe(text.title)
  expect([...container.querySelectorAll('dd')].map(node => node.textContent)).toEqual(['3,645', '553', '3,092'])
  expect(container.textContent).toContain(text.statsBase('3,645', 'December 17'))
  expect(container.querySelector('a[href="/about#methodology"]').textContent).toBe(text.methodLink)
  const skills = container.querySelector('[aria-labelledby="market-skills"]')
  expect([...skills.querySelectorAll('tbody th')].map(node => node.textContent)).toEqual(['SQL', 'CI/CD'])
  expect(skills.textContent).toContain('22%')
  expect(api.getMarket).toHaveBeenCalledWith(null, 30, { place: '', level: '' })
})

const levelSelect = () => [...container.querySelectorAll('select')].find(node => node.querySelector('option[value="senior"]'))
const choose = (select, value) => act(async () => { select.value = value; select.dispatchEvent(new Event('change', { bubbles: true })) })

test('filters by place and entry level, keeps them in the address and explains the level', async () => {
  window.history.replaceState({}, '', '/market?level=junior')
  api.getMarket.mockImplementation(async (profession, days, filters = {}) => filters.place === 'remote'
    ? market([day('2026-12-16', 0)], { snapshot: { open: 0, country: 0, remote: 0, sources: {} } })
    : market([day('2026-12-16', 33)], { snapshot: { open: 33, country: 33, remote: 0, sources: {} } }))
  await render(<MarketPage />, 'ru')
  const text = translations.ru.shell.marketPage
  expect(api.getMarket).toHaveBeenCalledWith(null, 30, { place: '', level: 'junior' })
  expect(container.textContent).toContain(text.juniorNote)
  expect(container.querySelector('dd').textContent).toBe('33')
  const button = label => [...container.querySelectorAll('button')].find(node => node.textContent === label)
  expect(levelSelect().value).toBe('junior')
  expect([...levelSelect().options].map(option => option.value)).toEqual(['', 'junior', 'junior-1-3', 'middle', 'senior', 'lead'])
  await act(async () => button(text.places.remote).click())
  expect(api.getMarket).toHaveBeenLastCalledWith(null, 30, { place: 'remote', level: 'junior' })
  expect(window.location.search).toBe('?level=junior&place=remote')
  expect(container.textContent).toContain(text.emptyFiltered)
  await choose(levelSelect(), '')
  await act(async () => button(text.places.all).click())
  expect(window.location.search).toBe('')
  expect(container.textContent).not.toContain(text.juniorNote)
  window.history.replaceState({}, '', '/')
})

test('hides changes until two days were counted, then measures them from the first comparable day', async () => {
  api.getMarket.mockResolvedValue(market([day('2026-12-15', 3700, true), day('2026-12-16', 3645)]))
  await render(<MarketPage />)
  const text = translations.en.shell.marketPage
  expect([...container.querySelectorAll('thead th')].map(node => node.textContent)).not.toContain(text.columns.change)
  expect(container.textContent).toContain(text.shortHistory('December 16'))
})

test('changes are measured from the day the server names, after a reconstructed day', async () => {
  api.getMarket.mockResolvedValue(market([day('2026-12-15', 3700, true), day('2026-12-16', 3645), day('2026-12-17', 3660)]))
  await render(<MarketPage />)
  const text = translations.en.shell.marketPage
  const professions = container.querySelector('[aria-labelledby="market-professions"]')
  expect([...professions.querySelectorAll('tbody td[data-change]')].map(node => node.textContent)).toEqual(['+3', '+9'])
  expect(professions.textContent).toContain(text.changeNote('December 16'))
  expect(container.querySelector('[aria-labelledby="market-skills"]').textContent).toContain(text.columns.change)
})

test('a source connected on the last day hides changes instead of showing its postings as growth', async () => {
  const series = [day('2026-12-15', 3300), day('2026-12-16', 3400), day('2026-12-17', 3650)]
  api.getMarket.mockResolvedValue(market(series, { compared_from: '2026-12-17' }))
  await render(<MarketPage />)
  const text = translations.en.shell.marketPage
  expect([...container.querySelectorAll('thead th')].map(node => node.textContent)).not.toContain(text.columns.change)
  expect(container.textContent).toContain(text.shortHistory('December 17'))
})

test('the period choice appears only once history is longer than a week', async () => {
  const text = translations.en.shell.marketPage
  const period = () => container.querySelector(`[role="group"][aria-label="${text.period}"]`)
  api.getMarket.mockResolvedValue(market([day('2026-12-15', 3700), day('2026-12-16', 3645)]))
  await render(<MarketPage />)
  expect(period()).toBeNull()
  act(() => root.unmount()); root = createRoot(container)
  const week = Array.from({ length: 8 }, (_, index) => day(`2026-12-${String(10 + index).padStart(2, '0')}`, 3600 + index))
  api.getMarket.mockResolvedValue(market(week))
  await render(<MarketPage />)
  expect(period()).not.toBeNull()
})

test('each profession in the table links to its own page', async () => {
  api.getMarket.mockResolvedValue(market([day('2026-12-16', 3645)]))
  await render(<MarketPage />, 'ru')
  const links = [...container.querySelectorAll('[aria-labelledby="market-professions"] tbody th a')]
  expect(links.map(link => link.getAttribute('href'))).toContain('/ru/professions/data-analyst')
})

test('choosing a profession loads its own history and the period can be changed', async () => {
  api.getMarket.mockResolvedValue(market(Array.from({ length: 8 }, (_, index) => day(`2026-12-${10 + index}`, 3600))))
  await render(<MarketPage />, 'ru')
  const select = container.querySelector('select')
  await act(async () => {
    select.value = 'Data Analyst'
    select.dispatchEvent(new Event('change', { bubbles: true }))
  })
  expect(api.getMarket).toHaveBeenLastCalledWith('Data Analyst', 30, { place: '', level: '' })
  expect(container.querySelector('select').value).toBe('Data Analyst')
  expect(window.location.search).toBe('?profession=Data+Analyst')
  expect(container.querySelector('[aria-labelledby="market-professions"]')).toBeNull()
  const period = container.querySelector(`[role="group"][aria-label="${translations.ru.shell.marketPage.period}"]`)
  await act(async () => period.querySelector('button').click())
  expect(api.getMarket).toHaveBeenLastCalledWith('Data Analyst', 7, { place: '', level: '' })
})

test('reports a failed load and retries on action', async () => {
  api.getMarket.mockRejectedValueOnce(new Error('down')).mockResolvedValue(market([day('2026-12-16', 3645)]))
  await render(<MarketPage />)
  expect(container.querySelector('[role="alert"]').textContent).toContain(translations.en.shell.marketPage.error)
  await act(async () => container.querySelector('[role="alert"] button').click())
  expect(container.querySelector('[role="alert"]')).toBeNull()
})

test.each(['en', 'ru', 'kk'])('landing states live counts and the sources it really uses in %s', async lang => {
  api.getMarket.mockResolvedValue(market([day('2026-12-15', 3700, true), day('2026-12-16', 3645)]))
  api.getVacancyMatches.mockResolvedValue({ total: 0, ready: [], almost: [], market: { sample: 0, reliable: false, coverage: 0, skills: [] } })
  await render(<Hero onStart={() => {}} onDemo={() => {}} />, lang)
  const text = translations[lang].shell.landing
  const format = value => value.toLocaleString(lang === 'kk' ? 'kk-KZ' : lang)
  expect(container.querySelector('p').textContent).toBe(text.subtitle(format(3645)))
  expect(container.textContent).toContain(text.ctaNote)
  expect(container.textContent).toContain(text.sources)
  expect(container.querySelector('h1').textContent).toBe(translations[lang].hero.title)
  expect(container.querySelector(`a[href="${lang === 'en' ? '' : `/${lang}`}/market"]`)).toBeTruthy()
})

test.each(['en', 'ru', 'kk'])('landing shows Kazakhstan snapshot matching the market page, single-line chart, and Russia link in %s', async lang => {
  const point = (date, kazakhstan, russia, remote, reconstructed) => ({ day: date, kazakhstan, russia, remote, reconstructed })
  api.getMarket.mockResolvedValue(market([day('2026-12-17', 3440), day('2026-12-18', 1946), day('2026-12-19', 1980), day('2026-12-20', 2010), day('2026-12-21', 2035)], {
    everywhere: [point('2026-12-17', 819, 0, 1427, true), point('2026-12-18', 770, 0, 1160, true), point('2026-12-19', 777, 11900, 3200, false)],
    notes: [{ day: '2026-12-18', kind: 'source', source: 'hh' }, { day: '2026-12-19', kind: 'rules', source: null }],
  }))
  api.getMarketSalariesOverview.mockResolvedValue({ currency: 'KZT', levels: {}, professions: [] })
  api.getVacancyMatches.mockResolvedValue({ total: 0, ready: [], almost: [], market: { sample: 0, reliable: false, coverage: 0, skills: [] } })
  await render(<Hero onStart={() => {}} onDemo={() => {}} />, lang)
  const text = translations[lang].shell
  const format = value => value.toLocaleString(lang === 'kk' ? 'kk-KZ' : lang)
  expect([...container.querySelectorAll('#market dl:first-of-type dd')].map(node => node.textContent)).toEqual([3645, 553, 3092].map(format))
  const chart = container.querySelector('#market figure')
  expect(chart.querySelector('figcaption strong').textContent).toContain(format(2035))
  expect(chart.textContent).toContain(text.chartNoteSource('hh.kz'))
  expect(container.querySelector('#market a[href*="country=ru"]').textContent).not.toContain(format(11900)) // the office part alone is not Russia's market
  await act(async () => chart.querySelector('svg').dispatchEvent(new KeyboardEvent('keydown', { key: 'Home', bubbles: true })))
  expect(chart.querySelector('figcaption strong').textContent).toContain(format(3440))
})

const job = (title, extra = {}) => ({ title, company: `Co ${title}`, url: `https://example.org/${title}`, source: 'freehire',
  profession: 'Data Analyst', skills: ['sql', 'power bi'], location_country: null, published_at: '2026-12-15T08:00:00+00:00', ...extra })

test('lists the open vacancies behind the numbers with links, filters and more pages', async () => {
  window.history.replaceState({}, '', '/market?profession=Data%20Analyst&level=junior')
  api.getMarket.mockResolvedValue(market([day('2026-12-16', 3645)]))
  api.getMarketVacancies.mockResolvedValueOnce({ total: 21, offset: 0, items: [job('Junior Analyst', { location_country: 'KZ' })] })
    .mockResolvedValueOnce({ total: 21, offset: 1, items: [job('Intern')] })
  await render(<MarketPage />, 'ru')
  const text = translations.ru.shell.marketPage
  expect(api.getMarket).toHaveBeenLastCalledWith('Data Analyst', 30, { place: '', level: 'junior' })
  expect(api.getMarketVacancies).toHaveBeenCalledWith({ profession: 'Data Analyst', place: null, level: 'junior', offset: 0, limit: 20 })
  const list = container.querySelector('[aria-labelledby="market-vacancies"]')
  expect(list.textContent).toContain(text.vacanciesCount('21'))
  // Signing in is asked for once above the list, not in every row.
  expect(list.querySelectorAll('.signIn')).toHaveLength(1)
  const link = list.querySelector('ul.jobs a')
  expect(link.getAttribute('href')).toBe('https://example.org/Junior Analyst')
  expect(link.getAttribute('target')).toBe('_blank')
  expect(list.textContent).toContain('Co Junior Analyst')
  expect(list.textContent).toContain(text.places.country)
  expect(list.textContent).toContain('SQL, Power BI')
  await act(async () => list.querySelector('.more').click())
  expect(api.getMarketVacancies).toHaveBeenLastCalledWith({ profession: 'Data Analyst', place: null, level: 'junior', offset: 1, limit: 20 })
  expect([...list.querySelectorAll('ul.jobs li a')].map(a => a.textContent)).toEqual(['Junior Analyst', 'Intern'])
})

test('long lists are cut to five rows on a phone until the reader opens them', async () => {
  const skills = ['sql', 'python', 'git', 'docker', 'excel', 'tableau', 'java'].map((skill, index) => ({ skill, open: 100 - index, share: .1, change: 0 }))
  api.getMarket.mockResolvedValue(market([day('2026-12-16', 3645)], { skills }))
  await render(<MarketPage />)
  const card = container.querySelector('[aria-labelledby="market-skills"]')
  expect(card.querySelector('table').hasAttribute('data-collapsed')).toBe(true)
  const more = [...card.querySelectorAll('button')].find(button => button.textContent === translations.en.shell.marketPage.showMore(2))
  await act(async () => more.click())
  expect(card.querySelector('table').hasAttribute('data-collapsed')).toBe(false)
  expect([...card.querySelectorAll('button')].some(button => button.textContent.startsWith('Show'))).toBe(false)
})

test('vacancy list formats salaries and sends server-side search, salary and source filters with pagination', async () => {
  api.getMarket.mockResolvedValue(market([day('2026-12-16', 3645)]))
  api.getMarketVacancies.mockImplementation(async params => {
    if (params.q === 'Kaspi' && params.hasSalary && params.source === 'hh') {
      return params.offset === 0
        ? { total: 2, offset: 0, items: [job('Kaspi Analyst', { company: 'Kaspi.kz', source: 'hh', salary_min: 900000, salary_currency: 'KZT', salary_period: 'month' })] }
        : { total: 2, offset: 1, items: [job('Kaspi Senior', { company: 'Kaspi.kz', source: 'hh', salary_min: 1200000, salary_currency: 'KZT', salary_period: 'month' })] }
    }
    return {
      total: 1, offset: 0,
      items: [job('Analyst', { salary_min: 800000, salary_max: 1000000, salary_currency: 'KZT', salary_period: 'month', source: 'hh' })],
    }
  })
  await render(<MarketPage />, 'ru')
  const list = container.querySelector('[aria-labelledby="market-vacancies"]')
  expect(list.textContent).toMatch(/800\s?000/)
  expect(list.textContent).toContain('/мес.')

  const search = list.querySelector('input[type="search"]')
  const sourceSelect = list.querySelector(`select[aria-label="${translations.ru.shell.marketPage.sourceLabel}"]`)
  const salaryCheck = list.querySelector('input[type="checkbox"]')
  await act(async () => {
    const nativeInput = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set
    nativeInput.call(search, 'Kaspi')
    search.dispatchEvent(new Event('input', { bubbles: true }))
    search.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
  })
  await act(async () => {
    sourceSelect.value = 'hh'
    sourceSelect.dispatchEvent(new Event('change', { bubbles: true }))
  })
  await act(async () => { salaryCheck.click() })
  expect(api.getMarketVacancies).toHaveBeenLastCalledWith({
    profession: null, place: null, level: null, offset: 0, limit: 20, q: 'Kaspi', hasSalary: true, source: 'hh',
  })
  const moreBtn = list.querySelector('.more')
  await act(async () => moreBtn.click())
  expect(api.getMarketVacancies).toHaveBeenLastCalledWith({
    profession: null, place: null, level: null, offset: 1, limit: 20, q: 'Kaspi', hasSalary: true, source: 'hh',
  })
})

test('supports Junior + 1-3 years experience filter on /market and updates URL, history and vacancies', async () => {
  api.getMarket.mockResolvedValue(market([day('2026-12-16', 500)]))
  await render(<MarketPage />, 'ru')
  const text = translations.ru.shell.marketPage
  await choose(levelSelect(), 'junior-1-3')
  expect(window.location.search).toBe('?level=junior-1-3')
  expect(api.getMarket).toHaveBeenLastCalledWith(null, 30, { place: '', level: 'junior-1-3' })
  expect(api.getMarketVacancies).toHaveBeenLastCalledWith(expect.objectContaining({ level: 'junior-1-3' }))
  expect(container.textContent).toContain(text.juniorPlusNote)
})

test('matches market vacancies against user skills across professions and filters by exact, 1-away and 2-3-away buckets', async () => {
  sessionStorage.setItem('careerflow-profile-skills', JSON.stringify(['Python', 'SQL']))
  api.getMarket.mockResolvedValue(market([day('2026-12-16', 3645)]))
  api.matchMarketVacancies.mockImplementation(async params => ({
    total: params.bucket === 'exact' ? 1 : 3,
    offset: 0,
    counts: { all: 10, matched: 3, exact: 1, one: 1, almost: 1 },
    items: params.bucket === 'exact'
      ? [job('Ready DS', { profession: 'Data Scientist', matched_skills: ['python', 'sql'], missing_skills: [], matchable: true })]
      : [
          job('Ready DS', { profession: 'Data Scientist', matched_skills: ['python', 'sql'], missing_skills: [], matchable: true }),
          job('Almost DE', { profession: 'Data Engineer', matched_skills: ['python', 'sql'], missing_skills: ['airflow'], matchable: true }),
        ],
  }))
  await render(<MarketPage />, 'en')
  expect(api.matchMarketVacancies).toHaveBeenCalledWith(expect.objectContaining({ skills: ['Python', 'SQL'], bucket: 'all', profession: null }))
  const list = container.querySelector('[aria-labelledby="market-vacancies"]')
  expect(list.textContent).toContain('Loaded from your profile')
  expect(list.textContent).toContain('0 missing (1)')
  expect(list.textContent).toContain('1 skill away (1)')
  expect(list.textContent).toContain('2–3 skills away (1)')
  expect(list.textContent).toContain('Nothing to learn')
  expect(list.textContent).toContain('Airflow')

  const exactBtn = [...list.querySelectorAll('.bucketToggle button')].find(b => b.textContent === '0 missing (1)')
  await act(async () => exactBtn.click())
  expect(api.matchMarketVacancies).toHaveBeenLastCalledWith(expect.objectContaining({ skills: ['Python', 'SQL'], bucket: 'exact' }))
  expect(list.textContent).toContain('Ready DS')
  expect(list.textContent).not.toContain('Almost DE')
})

test('landing links all 21 profession cards to /professions/<slug>', async () => {
  api.getMarket.mockResolvedValue(market([day('2026-12-16', 3645)]))
  api.getVacancyMatches.mockResolvedValue({ total: 0, ready: [], almost: [], market: { sample: 0, reliable: false, coverage: 0, skills: [] } })
  await render(<Hero onStart={() => {}} onDemo={() => {}} />, 'en')
  const links = [...container.querySelectorAll('#career-tracks a')]
  expect(links).toHaveLength(21)
  expect(links.every(link => link.getAttribute('href').startsWith('/professions/'))).toBe(true)
  expect(links.map(link => link.getAttribute('href'))).toContain('/professions/data-analyst')
  expect(links.map(link => link.getAttribute('href'))).toContain('/professions/ui-ux-designer')
})

test('vacancies filter by a city from the server\'s options and by work format, like the CLI', async () => {
  api.getMarket.mockResolvedValue(market([day('2026-12-16', 3645)]))
  api.getMarketVacancies.mockImplementation(async params => ({
    total: 1, offset: 0, cities: [{ city: 'almaty', count: 37 }, { city: 'astana', count: 12 }],
    items: [job(params.city === 'almaty' ? 'Almaty Analyst' : 'Analyst', { location_country: 'KZ', location_city: 'almaty', work_format: 'hybrid' })],
  }))
  await render(<MarketPage />, 'ru')
  const list = container.querySelector('[aria-labelledby="market-vacancies"]')
  const text = translations.ru.shell.marketPage
  const citySelect = list.querySelector(`select[aria-label="${text.cityLabel}"]`)
  expect([...citySelect.options].map(option => option.textContent)).toEqual([text.allCities, 'Алматы (37)', 'Астана (12)'])
  expect(list.textContent).toContain(`Алматы · ${text.formats.hybrid}`)
  const change = async (select, value) => act(async () => { select.value = value; select.dispatchEvent(new Event('change', { bubbles: true })) })
  await change(citySelect, 'almaty')
  await change(list.querySelector(`select[aria-label="${text.formatLabel}"]`), 'office')
  expect(api.getMarketVacancies).toHaveBeenLastCalledWith({
    profession: null, place: null, level: null, offset: 0, limit: 20, city: 'almaty', workFormat: 'office',
  })
  expect(list.textContent).toContain('Almaty Analyst')
})

test('a remote card says remote once, in its eligibility chip', async () => {
  api.getMarket.mockResolvedValue(market([day('2026-12-16', 3645)]))
  api.getMarketVacancies.mockResolvedValue({ total: 1, offset: 0, items: [
    job('Remote Analyst', { is_remote: true, work_format: 'remote', worldwide: true, eligibility: 'worldwide' })] })
  await render(<MarketPage />, 'ru')
  const text = translations.ru.shell.marketPage
  const tags = [...container.querySelectorAll('[aria-labelledby="market-vacancies"] li span')].map(span => span.textContent)
  expect(tags).toContain(text.eligibility.worldwide)
  expect(tags).not.toContain(text.places.remote)
})

test('active vacancy filters show as removable chips with reset all and mobile toggle', async () => {
  api.getMarket.mockResolvedValue(market([day('2026-12-16', 3645)]))
  api.getMarketVacancies.mockResolvedValue({
    total: 1, offset: 0, cities: [{ city: 'almaty', count: 10 }],
    items: [job('Analyst', { location_country: 'KZ', location_city: 'almaty', work_format: 'office', source: 'hh' })],
  })
  await render(<MarketPage />, 'ru')
  const text = translations.ru.shell.marketPage
  const list = container.querySelector('[aria-labelledby="market-vacancies"]')

  const mobileBtn = list.querySelector('.mobileFiltersBtn')
  expect(mobileBtn.getAttribute('aria-expanded')).toBe('false')
  expect(mobileBtn.textContent).toBe(text.filtersBtn(0))
  await act(async () => mobileBtn.click())
  expect(mobileBtn.getAttribute('aria-expanded')).toBe('true')

  const change = async (select, value) => act(async () => { select.value = value; select.dispatchEvent(new Event('change', { bubbles: true })) })
  await change(list.querySelector(`select[aria-label="${text.cityLabel}"]`), 'almaty')
  await change(list.querySelector(`select[aria-label="${text.formatLabel}"]`), 'office')
  expect(mobileBtn.textContent).toBe(text.filtersBtn(2))

  const chip = label => [...list.querySelectorAll('.filterChip')].find(btn => btn.textContent.includes(label))
  expect(chip('Алматы')).toBeTruthy()
  expect(chip(text.formats.office)).toBeTruthy()

  await act(async () => chip('Алматы').click())
  expect(chip('Алматы')).toBeUndefined()
  expect(chip(text.formats.office)).toBeTruthy()
  expect(api.getMarketVacancies).toHaveBeenLastCalledWith({
    profession: null, place: null, level: null, offset: 0, limit: 20, workFormat: 'office',
  })

  await act(async () => list.querySelector('.filterResetBtn').click())
  expect(list.querySelectorAll('.filterChip')).toHaveLength(0)
  expect(api.getMarketVacancies).toHaveBeenLastCalledWith({
    profession: null, place: null, level: null, offset: 0, limit: 20,
  })
})

test('extra vacancy filters send params, sync with URL, read initial URL and remove via chips', async () => {
  window.history.replaceState({}, '', '/market?city=almaty&fresh=3&exclude=senior,1c&min_salary=600000')
  api.getMarket.mockResolvedValue(market([day('2026-12-16', 3645)]))
  api.getMarketVacancies.mockResolvedValue({
    total: 1, offset: 0, cities: [{ city: 'almaty', count: 5 }],
    items: [job('Analyst', { location_country: 'KZ', location_city: 'almaty', source: 'hh' })],
  })
  await render(<MarketPage />, 'ru')
  const text = translations.ru.shell.marketPage
  const ef = text.extraFilters
  const list = container.querySelector('[aria-labelledby="market-vacancies"]')

  // Initial URL params are read on mount and sent to the API.
  expect(api.getMarketVacancies).toHaveBeenCalledWith({
    profession: null, place: null, level: null, offset: 0, limit: 20,
    city: 'almaty', freshDays: 3, exclude: 'senior,1c', minSalary: 600000,
  })
  expect(list.textContent).toContain(text.moreFiltersBtn(3))

  // Open "More filters" and adjust eligibility & sort.
  const moreBtn = [...list.querySelectorAll('button')].find(b => b.textContent === text.moreFiltersBtn(3))
  await act(async () => moreBtn.click())
  const change = async (el, value) => act(async () => { el.value = value; el.dispatchEvent(new Event('change', { bubbles: true })) })
  await change(list.querySelector(`select[aria-label="${ef.eligibilityLabel}"]`), 'worldwide')
  await change(list.querySelector(`select[aria-label="${ef.sortLabel}"]`), 'salary')

  expect(api.getMarketVacancies).toHaveBeenLastCalledWith({
    profession: null, place: null, level: null, offset: 0, limit: 20,
    city: 'almaty', freshDays: 3, exclude: 'senior,1c', minSalary: 600000,
    eligibility: 'worldwide', sort: 'salary',
  })
  expect(window.location.search).toContain('city=almaty')
  expect(window.location.search).toContain('fresh=3')
  expect(window.location.search).toContain('eligibility=worldwide')
  expect(window.location.search).toContain('sort=salary')

  // Removing one excluded word chip updates exclude and URL cleanly.
  const seniorChip = [...list.querySelectorAll('.filterChip')].find(btn => btn.textContent.includes(ef.excludeChip('senior')))
  expect(seniorChip).toBeTruthy()
  await act(async () => seniorChip.click())
  expect(api.getMarketVacancies).toHaveBeenLastCalledWith(expect.objectContaining({ exclude: '1c' }))
  expect(window.location.search).toContain('exclude=1c')
  expect(window.location.search).not.toContain('senior')
})

test('skill match mode exposes missing_max and fit sort under More filters', async () => {
  sessionStorage.setItem('careerflow-profile-skills', JSON.stringify(['Python', 'SQL']))
  api.getMarket.mockResolvedValue(market([day('2026-12-16', 3645)]))
  api.matchMarketVacancies.mockResolvedValue({
    total: 1, offset: 0, counts: { all: 1, exact: 1, one: 0, almost: 0, matched: 1 },
    items: [job('Ready DS', { matched_skills: ['python', 'sql'], missing_skills: [], matchable: true })],
  })
  await render(<MarketPage />, 'en')
  const text = translations.en.shell.marketPage
  const ef = text.extraFilters
  const list = container.querySelector('[aria-labelledby="market-vacancies"]')
  const moreBtn = [...list.querySelectorAll('button')].find(b => b.textContent === text.moreFiltersBtn(0))
  await act(async () => moreBtn.click())

  const change = async (el, value) => act(async () => { el.value = value; el.dispatchEvent(new Event('change', { bubbles: true })) })
  await change(list.querySelector(`select[aria-label="${ef.missingMaxLabel}"]`), '1')
  await change(list.querySelector(`select[aria-label="${ef.sortLabel}"]`), 'fit')

  expect(api.matchMarketVacancies).toHaveBeenLastCalledWith(expect.objectContaining({
    skills: ['Python', 'SQL'], missingMax: 1, sort: 'fit',
  }))
})

test('Who is hiring table shows top companies and clicking one filters the vacancy list', async () => {
  api.getMarket.mockResolvedValue(market([day('2026-12-16', 3645)]))
  api.getMarketCompanies.mockResolvedValue({
    country: 'KZ',
    items: [
      { company: 'Kaspi.kz', open: 14, with_salary: 9, top_skills: ['sql', 'python', 'kafka'], sources: ['hh'] },
      { company: 'Halyk Bank', open: 8, with_salary: 3, top_skills: ['java', 'sql'], sources: ['hh', 'freehire'] },
    ],
  })
  await render(<MarketPage />, 'ru')
  const section = container.querySelector('[aria-labelledby="market-companies"]')
  expect(section).not.toBeNull()
  expect(section.textContent).toContain('Kaspi.kz')
  expect(section.textContent).toContain('14')
  expect(section.textContent).toContain('SQL, Python, Kafka')

  const kaspiBtn = [...section.querySelectorAll('tbody th button')].find(btn => btn.textContent === 'Kaspi.kz')
  await act(async () => kaspiBtn.click())
  const search = container.querySelector('[aria-labelledby="market-vacancies"] input[type="search"]')
  expect(search.value).toBe('Kaspi.kz')
  expect(api.getMarketVacancies).toHaveBeenLastCalledWith(expect.objectContaining({ q: 'Kaspi.kz' }))
})

test('Download control under vacancy list exports CSV and Markdown via paged existing endpoint', async () => {
  api.getMarket.mockResolvedValue(market([day('2026-12-16', 3645)]))
  api.getMarketVacancies.mockResolvedValue({
    total: 1, offset: 0, cities: [],
    items: [job('BI Analyst', { company: 'Kaspi.kz', source: 'hh', location_city: 'almaty', work_format: 'office' })],
  })
  const origCreate = URL.createObjectURL
  const origRevoke = URL.revokeObjectURL
  URL.createObjectURL = vi.fn(() => 'blob:test')
  URL.revokeObjectURL = vi.fn()
  const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  try {
    await render(<MarketPage />, 'ru')
    const exp = translations.ru.shell.marketPage.export
    const list = container.querySelector('[aria-labelledby="market-vacancies"]')
    const downloadBtn = [...list.querySelectorAll('button')].find(btn => btn.textContent === exp.button)
    expect(downloadBtn).toBeTruthy()
    await act(async () => downloadBtn.click())
    const csvItem = [...list.querySelectorAll('button')].find(btn => btn.textContent === exp.csv)
    await act(async () => csvItem.click())
    expect(api.getMarketVacancies).toHaveBeenLastCalledWith(expect.objectContaining({ offset: 0, limit: 50 }))
    expect(clickSpy).toHaveBeenCalledTimes(1)
  } finally {
    clickSpy.mockRestore()
    URL.createObjectURL = origCreate
    URL.revokeObjectURL = origRevoke
  }
})

test("the country switch shows Russia's market: its requests, wording, cities, eligibility and hh.ru", async () => {
  window.history.replaceState({}, '', '/market?eligibility=kz')
  api.getMarket.mockResolvedValue(market([day('2026-12-16', 3645)]))
  api.getMarketVacancies.mockImplementation(async params => (params.country === 'RU'
    ? { total: 2, offset: 0, cities: [{ city: 'moscow', count: 1 }], items: [
        job('Moscow Analyst', { location_country: 'RU', location_city: 'moscow', work_format: 'office', eligibility: 'ru',
          source: 'hh', url: 'https://hh.ru/vacancy/1' }),
        job('Remote RU', { is_remote: true, work_format: 'remote', eligibility: 'ru_listed' })] }
    : { total: 0, offset: 0, items: [] }))
  await render(<MarketPage />, 'ru')
  const text = translations.ru.shell.marketPage
  const russia = [...container.querySelectorAll(`[aria-label="${text.countryLabel}"] button`)].find(b => b.textContent === 'Россия')
  await act(async () => russia.click())
  expect(window.location.search).toContain('country=ru')
  expect(container.querySelector('h1').textContent).toBe(text.russia.title)
  expect(api.getMarket).toHaveBeenLastCalledWith(null, 30, expect.objectContaining({ country: 'RU' }))
  // The Kazakhstan eligibility in the address does not carry over to Russia's market.
  expect(api.getMarketVacancies).toHaveBeenLastCalledWith(expect.objectContaining({ country: 'RU' }))
  expect(api.getMarketVacancies.mock.calls.at(-1)[0].eligibility).toBeUndefined()
  const list = container.querySelector('[aria-labelledby="market-vacancies"]')
  expect(list.textContent).toContain('Москва · ' + text.formats.office)
  expect(list.textContent).toContain(text.russia.eligibility.ru_listed)
  expect(list.textContent).toContain('hh.ru')
  const citySelect = list.querySelector(`select[aria-label="${text.cityLabel}"]`)
  expect([...citySelect.options].map(option => option.textContent)).toContain('Москва (1)')
  expect(api.getMarketCompanies).toHaveBeenLastCalledWith(expect.objectContaining({ country: 'RU' }))
})


test('another market starts without the city, the salary and the company chosen in this one', async () => {
  window.history.replaceState({}, '', '/market?city=almaty&min_salary=500000&source=hh')
  api.getMarket.mockResolvedValue(market([day('2026-12-16', 3645)]))
  api.getMarketVacancies.mockResolvedValue({ total: 1, offset: 0, cities: [{ city: 'almaty', count: 1 }], items: [job('Analyst')] })
  api.getMarketCompanies.mockResolvedValue({ country: 'KZ', items: [{ company: 'Kaspi', open: 12, with_salary: 3, top_skills: ['sql'] }] })
  await render(<MarketPage />)
  const text = translations.en.shell.marketPage
  const press = async name => act(async () => [...container.querySelectorAll('button')].find(b => b.textContent === name).click())
  await press('Kaspi')
  expect(api.getMarketVacancies.mock.calls.at(-1)[0]).toMatchObject({ q: 'Kaspi', city: 'almaty' })
  await act(async () => container.querySelector('.filterResetBtn, [class*="filterResetBtn"]').click())
  await press(text.countries.RU)
  const last = api.getMarketVacancies.mock.calls.at(-1)[0]
  expect(last).toMatchObject({ country: 'RU' })
  expect([last.q, last.city, last.minSalary].filter(Boolean)).toEqual([])
  window.history.replaceState({}, '', '/')
})

test('a link names the profession in any case', async () => {
  window.history.replaceState({}, '', '/market?profession=data%20analyst')
  api.getMarket.mockResolvedValue(market([day('2026-12-15', 100), day('2026-12-16', 103)]))
  await render(<MarketPage />)
  expect(api.getMarket).toHaveBeenCalledWith('Data Analyst', expect.anything(), expect.anything())
  window.history.replaceState({}, '', '/')
})

test('vacancies and companies stay on the page when the daily numbers fail', async () => {
  api.getMarket.mockRejectedValue(new Error('down'))
  api.getMarketCompanies.mockResolvedValue({ country: 'KZ', items: [{ company: 'Kaspi', open: 12, with_salary: 3, top_skills: ['sql'] }] })
  api.getMarketVacancies.mockResolvedValue({ total: 1, offset: 0, items: [{ id: 'a', title: 'Data Analyst at Kaspi', company: 'Kaspi', url: 'https://example.com/a', skills: ['sql'] }] })
  await render(<MarketPage />)
  const text = translations.en.shell.marketPage
  expect(container.textContent).toContain(text.error)
  expect(container.querySelector('[aria-labelledby="market-companies"]').textContent).toContain('Kaspi')
  expect(container.textContent).toContain('Data Analyst at Kaspi')
})

test('a vacancy list that fails to load says so and can be asked for again, also in the middle', async () => {
  api.getMarket.mockResolvedValue(market([day('2026-12-16', 3645)]))
  const text = translations.en.shell.marketPage
  const row = id => ({ id, title: `Vacancy ${id}`, company: 'Kaspi', url: `https://example.com/${id}`, skills: [] })
  api.getMarketVacancies.mockRejectedValueOnce(new Error('down')).mockResolvedValueOnce({ total: 2, offset: 0, items: [row('a')] })
    .mockRejectedValueOnce(new Error('down')).mockResolvedValue({ total: 2, offset: 1, items: [row('b')] })
  await render(<MarketPage />)
  const card = () => container.querySelector('[aria-labelledby="market-vacancies"]')
  const retry = () => card().querySelector('[role="alert"] button')
  expect(card().textContent).toContain(text.error)
  expect(card().textContent).not.toContain(text.vacanciesCount('0'))
  await act(async () => retry().click())
  expect(card().textContent).toContain('Vacancy a')
  await act(async () => [...card().querySelectorAll('button')].find(button => button.textContent === text.showMore('1')).click())
  expect(card().textContent).toContain('Vacancy a')
  await act(async () => retry().click())
  expect(card().textContent).toContain('Vacancy b')
  expect(retry()).toBe(null)
})

test('the skill field of the vacancy list is chosen with arrows and its chips are named in the reader\'s language', async () => {
  api.getMarket.mockResolvedValue(market([day('2026-12-16', 3645)]))
  await render(<MarketPage />, 'ru')
  const field = container.querySelector('input[role="combobox"]')
  await act(async () => { field.focus(); Simulate.change(field, { target: { value: 'pyt' } }) })
  const options = () => [...container.querySelectorAll('[role="option"]')]
  expect(options().length).toBeGreaterThan(1)
  await act(async () => { Simulate.keyDown(field, { key: 'ArrowDown' }) })
  await act(async () => { Simulate.keyDown(field, { key: 'ArrowDown' }) })
  const chosen = options()[1]
  expect(chosen.getAttribute('aria-selected')).toBe('true')
  expect(field.getAttribute('aria-activedescendant')).toBe(chosen.id)
  const name = chosen.textContent
  await act(async () => { Simulate.keyDown(field, { key: 'Enter' }) })
  expect(container.querySelector(`[aria-label="Удалить навык: ${skillLabel(name)}"]`)).not.toBe(null)
  expect(options()).toHaveLength(0)
})

test('companies that fail to load say so and can be asked for again', async () => {
  api.getMarket.mockResolvedValue(market([day('2026-12-16', 3645)]))
  api.getMarketCompanies.mockRejectedValueOnce(new Error('down')).mockResolvedValue({ country: 'KZ', items: [{ company: 'Kaspi', open: 12, with_salary: 3, top_skills: [] }] })
  await render(<MarketPage />)
  const card = () => container.querySelector('[aria-labelledby="market-companies"]')
  expect(card().textContent).toContain(translations.en.shell.marketPage.companiesError)
  await act(async () => card().querySelector('button').click())
  expect(card().textContent).toContain('Kaspi')
})

test('on a phone the vacancies come before the tables, eight rows first', async () => {
  window.matchMedia = vi.fn(query => ({ matches: query === '(max-width: 640px)', addEventListener() {}, removeEventListener() {} }))
  try {
    api.getMarket.mockResolvedValue(market([day('2026-12-16', 3645)]))
    const items = Array.from({ length: 20 }, (_, index) => ({ title: `Job ${index}`, url: `https://hh.kz/${index}`, source: 'hh', source_id: `${index}`, skills: [], published_at: '2026-12-16' }))
    api.getMarketVacancies.mockResolvedValue({ total: 20, offset: 0, items })
    await render(<MarketPage />)
    const list = container.querySelector('[aria-labelledby="market-vacancies"]')
    const tables = container.querySelector('[aria-labelledby="market-professions"]')
    expect(list.compareDocumentPosition(tables) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(list.querySelectorAll('li')).toHaveLength(8)
    const calls = api.getMarketVacancies.mock.calls.length
    const more = [...list.querySelectorAll('button')].find(node => node.textContent === translations.en.shell.marketPage.showMore('12'))
    await act(async () => more.click())
    expect(list.querySelectorAll('li')).toHaveLength(20)
    expect(api.getMarketVacancies.mock.calls).toHaveLength(calls)
  } finally { delete window.matchMedia }
})

test('the profession menu lists the languages apart and filters by one', async () => {
  api.getMarket.mockResolvedValue(market([day('2026-12-16', 3645)]))
  api.getMarketProfessions.mockResolvedValue({ country: 'KZ', items: [], languages: [{ profession: 'Java Developer', open: 90 }] })
  await render(<MarketPage />, 'ru')
  const group = container.querySelector('select optgroup')
  expect(group.label).toBe(translations.ru.shell.professionPage.languagesTitle)
  expect([...group.children].map(option => option.textContent)).toEqual(['Java-разработчик'])
  await act(async () => Simulate.change(container.querySelector('select'), { target: { value: 'Java Developer' } }))
  expect(api.getMarket).toHaveBeenLastCalledWith('Java Developer', 30, { place: '', level: '' })
  expect(window.location.search).toBe('?profession=Java+Developer')
})

test.each([['RU', true], ['KZ', false]])('the chart of %s marks the day Russia was added: %s', async (country, marked) => {
  const { default: MarketChart } = await import('../components/MarketChart')
  const notes = [{ day: '2026-12-19', kind: 'rules', source: null }]
  await render(<MarketChart series={[day('2026-12-18', 461), day('2026-12-19', 14521)]} title="IT" countedSince="2026-12-19" notes={notes} country={country} />, 'ru')
  const { chartNoteRussia, chartNoteRules } = translations.ru.shell
  expect(container.textContent.includes(chartNoteRussia)).toBe(marked)
  expect(container.textContent.includes(chartNoteRules('2026-12-19'))).toBe(!marked)
})
