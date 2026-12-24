import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import { translations } from '../i18n'
import * as api from '../utils/api'
import VacancyMatches from './VacancyMatches'
import { skillLabel } from '../data/skillLabels'

vi.mock('../utils/api')

const job = (title, extra = {}) => ({
  title, company: 'Acme', url: `https://himalayas.app/${title}`, source: 'himalayas', seniority: 'Entry-level',
  salary_min: 60000, salary_max: 80000, salary_currency: 'EUR', salary_period: 'annual', worldwide: false,
  published_at: null, matched_skills: ['python', 'sql'], missing_skills: ['airflow'], ...extra,
})

let root, container
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
})
afterEach(() => { act(() => root.unmount()); container.remove(); vi.clearAllMocks() })

const render = async (lang = 'en') => act(async () => root.render(
  <AppProvider initialLanguage={lang}><VacancyMatches profession="Data Engineer" professionLabel="Data Engineer" skills={['Python', 'SQL']} /></AppProvider>))

test.each(['en', 'ru', 'kk'])('lists matched jobs with missing skills, clickable titles, and followed links in %s', async lang => {
  const text = translations[lang].vacancies
  api.getVacancyMatches.mockResolvedValue({ profession: 'Data Engineer', total: 12, days: 30,
    ready: [job('etl'), job('platform', { source: 'remoteok', url: 'https://remoteok.com/1', worldwide: true })],
    almost: [job('streaming', { missing_skills: ['kafka', 'spark'], eligibility: 'kz_listed' })] })
  await render(lang)
  expect(api.getVacancyMatches).toHaveBeenCalledWith('Data Engineer', ['Python', 'SQL'])
  expect(container.textContent).toContain(text.summary(12, 'Data Engineer', 30))
  expect(container.textContent).toContain(text.allMatched(3))
  expect(container.textContent).toContain(text.oneAway(2))
  expect(container.textContent).toContain(text.almost(1))
  expect(container.textContent).toContain('Airflow')
  expect(container.textContent).toContain(text.worldwide)
  expect(container.textContent).toContain(text.kzListed)
  const links = [...container.querySelectorAll('a[target]')]
  expect(links.map(link => link.textContent)).toEqual(['etl', 'platform', 'streaming'])
  expect(links.every(link => link.rel === 'noopener noreferrer' && link.target === '_blank')).toBe(true)
  expect(container.textContent).toContain('Himalayas')
  expect(container.textContent).toContain('Remote OK')
  expect(container.textContent).toContain(text.sourceNote)
})

test('switches between 0 missing, 1 skill away, and 2-3 skills away buckets', async () => {
  api.getVacancyMatches.mockResolvedValue({ profession: 'Data Engineer', total: 3, days: 30, ready: [],
    almost: [job('streaming', { missing_skills: ['kafka', 'spark'] })] })
  await render()
  expect(container.textContent).toContain('streaming')
  expect(container.textContent).toContain('Kafka')
  const exactButton = [...container.querySelectorAll('button')].find(button => button.textContent === translations.en.vacancies.exact(0))
  await act(async () => exactButton.click())
  expect(container.textContent).toContain(translations.en.vacancies.exactEmpty)
})

test('filters matched jobs by level, place, source, salary and query', async () => {
  api.getVacancyMatches.mockResolvedValue({ profession: 'Data Scientist', total: 3, days: 30,
    ready: [
      job('Junior KZ DS', { company: 'Kaspi', source: 'hh', seniority: 'Entry-level', location_country: 'KZ', is_remote: false, missing_skills: [], salary_min: 500000, salary_max: null, salary_currency: 'KZT' }),
      job('Senior Remote DS', { company: 'Global', source: 'freehire', seniority: 'Senior', location_country: null, is_remote: true, missing_skills: ['r'], salary_min: null, salary_max: null }),
    ],
    almost: [
      job('Mid Remote DS', { company: 'RemoteCo', source: 'himalayas', seniority: 'Mid-level', location_country: null, is_remote: true, missing_skills: ['spark', 'docker'], salary_min: 70000, salary_max: 90000 }),
    ] })
  await render('en')
  const selects = container.querySelectorAll('select')
  const [levelSel, placeSel, sourceSel] = selects
  await act(async () => { levelSel.value = 'junior'; levelSel.dispatchEvent(new Event('change', { bubbles: true })) })
  expect(container.textContent).toContain('Junior KZ DS')
  expect(container.textContent).not.toContain('Senior Remote DS')
  expect(container.textContent).toContain(translations.en.vacancies.exact(1))

  await act(async () => { levelSel.value = ''; levelSel.dispatchEvent(new Event('change', { bubbles: true })) })
  await act(async () => { placeSel.value = 'remote'; placeSel.dispatchEvent(new Event('change', { bubbles: true })) })
  expect(container.textContent).not.toContain('Junior KZ DS')
  expect(container.textContent).toContain('Senior Remote DS')
  expect(container.textContent).toContain('Mid Remote DS')

  await act(async () => { sourceSel.value = 'himalayas'; sourceSel.dispatchEvent(new Event('change', { bubbles: true })) })
  expect(container.textContent).toContain('Mid Remote DS')
  expect(container.textContent).not.toContain('Senior Remote DS')

  const resetBtn = [...container.querySelectorAll('button')].find(b => b.textContent === translations.en.vacancies.filters.reset)
  await act(async () => resetBtn.click())
  expect(container.textContent).toContain('Junior KZ DS')
  expect(container.textContent).toContain('Senior Remote DS')
})

test('explains an empty market and a failed request', async () => {
  api.getVacancyMatches.mockResolvedValue({ profession: 'Data Engineer', total: 0, days: 30, ready: [], almost: [] })
  await render()
  expect(container.textContent).toContain(translations.en.vacancies.noJobs)
  api.getVacancyMatches.mockRejectedValue(new Error('503'))
  await act(async () => root.render(<AppProvider initialLanguage="en"><VacancyMatches profession="Data Analyst" professionLabel="Data Analyst" skills={[]} /></AppProvider>))
  expect(container.textContent).toContain(translations.en.vacancies.error)
})

test('formats canonical skill names for display', () => {
  expect(['powerbi', 'react.js', 'c#', 'airflow', 'sql'].map(skillLabel)).toEqual(['Power BI', 'React', 'C#', 'Airflow', 'SQL'])
})

test('uses matches passed by the page instead of loading them again', async () => {
  const matches = { status: 'done', data: { profession: 'Data Engineer', total: 1, days: 30, ready: [job('shared')], almost: [] } }
  await act(async () => root.render(<AppProvider initialLanguage="en"><VacancyMatches profession="Data Engineer" professionLabel="Data Engineer" skills={['Python']} matches={matches} /></AppProvider>))
  expect(api.getVacancyMatches).not.toHaveBeenCalled()
  expect(container.textContent).toContain('shared')
})

test('lists nice-to-have skills apart from the ones to learn', async () => {
  api.getVacancyMatches.mockResolvedValue({ profession: 'Data Engineer', total: 3, days: 30, almost: [],
    ready: [job('etl', { nice_skills: ['kafka', 'ci/cd'] })], market: { sample: 3, reliable: false, coverage: null, skills: [] } })
  await render('ru')
  expect(container.textContent).toContain(`${translations.ru.vacancies.nice}: Kafka, CI/CD`)
})

test('names freehire and tells remote jobs from office jobs in Kazakhstan', async () => {
  api.getVacancyMatches.mockResolvedValue({ profession: 'Data Engineer', total: 2, days: 30, almost: [],
    ready: [job('office', { source: 'freehire', url: 'https://freehire.me/jobs/office', is_remote: false, location_country: 'KZ' }),
      job('remote', { url: 'https://himalayas.app/remote', is_remote: true })],
    market: { sample: 2, reliable: false, coverage: null, skills: [] } })
  await render('ru')
  const text = translations.ru.vacancies
  expect(container.textContent).toContain(text.onsiteKz)
  expect(container.textContent).toContain(text.remote)
  expect(container.textContent).toContain('freehire.me')
})

test('names the city of an office job, and every city of a job open in several', async () => {
  const office = { source: 'hh', is_remote: false, location_country: 'KZ', location_city: 'almaty', work_format: 'office' }
  api.getVacancyMatches.mockResolvedValue({ profession: 'Data Engineer', total: 3, days: 30, almost: [],
    ready: [job('one', office), job('two', { ...office, other_cities: ['astana'], work_format: 'hybrid' }),
      job('abroad', { is_remote: true, worldwide: true, location_country: 'DE', location_city: 'berlin' })],
    market: { sample: 3, reliable: false, coverage: null, skills: [] } })
  await render('ru')
  const text = translations.ru.vacancies
  expect([...container.querySelectorAll('.place')].map(place => place.textContent))
    .toEqual(['Алматы · Офис', 'Алматы, Астана · Гибрид', text.worldwide])
})

test.each(['en', 'ru', 'kk'])('paginates all matching jobs by 10 with real tab counts, keyboard-accessible controls and focus transfer in %s', async lang => {
  HTMLElement.prototype.scrollIntoView = vi.fn()
  const ready = Array.from({ length: 47 }, (_, index) => job(`ready-${index + 1}`))
  const almost = Array.from({ length: 14 }, (_, index) => job(`almost-${index + 1}`, { missing_skills: ['kafka', 'spark'] }))
  api.getVacancyMatches.mockResolvedValue({ profession: 'Data Engineer', total: 80, days: 30, ready, almost })
  await render(lang)

  const vacText = translations[lang].vacancies
  const pagText = translations[lang].shell.vacanciesPagination
  expect(container.textContent).toContain(vacText.allMatched(61))
  expect(container.textContent).toContain(vacText.oneAway(47))
  expect(container.textContent).toContain(vacText.almost(14))
  const oneTab = [...container.querySelectorAll('header button')].find(button => button.textContent === vacText.oneAway(47))
  await act(async () => oneTab.click())
  expect(container.querySelectorAll('ul li')).toHaveLength(10)
  expect(container.textContent).toContain('ready-1')
  expect(container.textContent).not.toContain('ready-11')
  expect(container.textContent).toContain(pagText.showing('1', '10', '47'))

  const nav = container.querySelector(`nav[aria-label="${pagText.nav}"]`)
  expect(nav).not.toBeNull()
  const prev = nav.querySelector(`button[aria-label="${pagText.prev}"]`)
  const next = nav.querySelector(`button[aria-label="${pagText.next}"]`)
  expect(prev.disabled).toBe(true)
  expect(next.disabled).toBe(false)
  expect(nav.querySelector('button[aria-current="page"]').textContent).toBe('1')

  const page2 = nav.querySelector(`button[aria-label="${pagText.page(2)}"]`)
  await act(async () => page2.click())
  expect(container.textContent).toContain(pagText.showing('11', '20', '47'))
  expect(container.textContent).toContain('ready-11')
  expect(container.textContent).not.toContain('ready-10')
  expect(HTMLElement.prototype.scrollIntoView).toHaveBeenCalled()
  expect(document.activeElement).toBe(container.querySelector('ul'))

  const page5 = nav.querySelector(`button[aria-label="${pagText.page(5)}"]`)
  await act(async () => page5.click())
  expect(container.querySelectorAll('ul li')).toHaveLength(7)
  expect(container.textContent).toContain(pagText.showing('41', '47', '47'))
  expect(nav.querySelector(`button[aria-label="${pagText.next}"]`).disabled).toBe(true)

  const almostTab = [...container.querySelectorAll('header button')].find(button => button.textContent === vacText.almost(14))
  await act(async () => almostTab.click())
  expect(container.textContent).toContain(pagText.showing('1', '10', '14'))
  expect(container.textContent).toContain('almost-1')
})

test.each(['en', 'ru', 'kk'])('renders column headers, nothing-to-learn label, visible learn prefix and full company title in %s', async lang => {
  const longCompany = 'Very Long International Analytics And Engineering Corporation LLC'
  api.getVacancyMatches.mockResolvedValue({
    profession: 'Data Analyst', total: 2, days: 30, almost: [],
    ready: [
      job('analyst', { company: longCompany, missing_skills: [] }),
      job('bi-analyst', { company: 'Kaspi', missing_skills: ['power bi'] }),
    ],
  })
  await render(lang)
  const cols = translations[lang].shell.columns
  const vac = translations[lang].vacancies
  const head = container.querySelector('.tableHead')
  expect(head.textContent).toContain(cols.title)
  expect(head.textContent).toContain(cols.place)
  expect(head.textContent).toContain(cols.missing)
  expect(head.textContent).toContain(cols.source)
  expect(container.textContent).toContain(vac.nothingToLearn)
  expect(container.textContent).toContain(`${vac.learn}:`)
  const companyEl = container.querySelector(`span[title="${longCompany}"]`)
  expect(companyEl).not.toBeNull()
  expect(companyEl.textContent).toBe(longCompany)
})

test.each(['en', 'ru', 'kk'])('the Russian market has its own wording and places in %s', async lang => {
  const text = translations[lang].vacancies
  api.getVacancyMatches.mockResolvedValue({ profession: 'Data Engineer', total: 2, days: 30, almost: [],
    ready: [job('office', { source: 'hh', url: 'https://hh.ru/vacancy/1', is_remote: false, location_country: 'RU', eligibility: 'ru' }),
      job('listed', { is_remote: true, eligibility: 'ru_listed' })] })
  await act(async () => root.render(<AppProvider initialLanguage={lang}>
    <VacancyMatches profession="Data Engineer" professionLabel="Data Engineer" skills={['SQL']} country="RU" /></AppProvider>))
  expect(api.getVacancyMatches).toHaveBeenCalledWith('Data Engineer', ['SQL'], 'RU')
  for (const part of [text.russia.summary(2, 'Data Engineer', 30), text.russia.onsiteKz, text.russia.kzListed, text.russia.sourceNote, 'hh.ru']) {
    expect(container.textContent).toContain(part)
  }
  expect(container.textContent).not.toMatch(/Kazakhstan|Казахстан|Қазақстан|hh\.kz/)
})
