import React, { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import { translations } from '../i18n'
import * as api from '../utils/api'
import VacancyMatches, { skillLabel } from './VacancyMatches'

jest.mock('../utils/api')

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
afterEach(() => { act(() => root.unmount()); container.remove(); jest.clearAllMocks() })

const render = async (lang = 'en') => act(async () => root.render(
  <AppProvider initialLanguage={lang}><VacancyMatches profession="Data Engineer" professionLabel="Data Engineer" skills={['Python', 'SQL']} /></AppProvider>))

test.each(['en', 'ru', 'kk'])('lists ready jobs with missing skills and a followed source link in %s', async lang => {
  const text = translations[lang].vacancies
  api.getVacancyMatches.mockResolvedValue({ profession: 'Data Engineer', total: 12, days: 30,
    ready: [job('etl'), job('platform', { source: 'remoteok', url: 'https://remoteok.com/1', worldwide: true })],
    almost: [job('streaming', { missing_skills: ['kafka', 'spark'] })] })
  await render(lang)
  expect(api.getVacancyMatches).toHaveBeenCalledWith('Data Engineer', ['Python', 'SQL'])
  expect(container.textContent).toContain(text.summary(12, 'Data Engineer', 30))
  expect(container.textContent).toContain(text.ready(2))
  expect(container.textContent).toContain('Airflow')
  expect(container.textContent).toContain(text.worldwide)
  const links = [...container.querySelectorAll('a')]
  expect(links.map(link => link.textContent)).toEqual([`${text.openOn('Himalayas')} ↗`, `${text.openOn('Remote OK')} ↗`])
  expect(links.every(link => link.rel === 'noopener noreferrer' && link.target === '_blank')).toBe(true)
  expect(container.textContent).toContain(text.sourceNote)
})

test('switches to almost-ready jobs, and opens there when nothing is ready', async () => {
  api.getVacancyMatches.mockResolvedValue({ profession: 'Data Engineer', total: 3, days: 30, ready: [],
    almost: [job('streaming', { missing_skills: ['kafka', 'spark'] })] })
  await render()
  expect(container.textContent).toContain('streaming')
  expect(container.textContent).toContain('Kafka')
  const readyButton = [...container.querySelectorAll('button')].find(button => button.textContent.startsWith('0–1'))
  await act(async () => readyButton.click())
  expect(container.textContent).toContain(translations.en.vacancies.readyEmpty)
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
  expect(container.textContent).toContain(text.openOn('freehire.me'))
})

test.each(['en', 'ru', 'kk'])('paginates all matching jobs by 10 with real tab counts, keyboard-accessible controls and focus transfer in %s', async lang => {
  HTMLElement.prototype.scrollIntoView = jest.fn()
  const ready = Array.from({ length: 47 }, (_, index) => job(`ready-${index + 1}`))
  const almost = Array.from({ length: 14 }, (_, index) => job(`almost-${index + 1}`, { missing_skills: ['kafka', 'spark'] }))
  api.getVacancyMatches.mockResolvedValue({ profession: 'Data Engineer', total: 80, days: 30, ready, almost })
  await render(lang)

  const vacText = translations[lang].vacancies
  const pagText = translations[lang].shell.vacanciesPagination
  expect(container.textContent).toContain(vacText.ready(47))
  expect(container.textContent).toContain(vacText.almost(14))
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
