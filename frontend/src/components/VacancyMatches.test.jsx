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
  const readyButton = [...container.querySelectorAll('button')].find(button => button.textContent.startsWith('Ready'))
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

test.each(['en', 'ru', 'kk'])('shows what the jobs ask for and the weighted coverage in %s', async lang => {
  const text = translations[lang].vacancies
  api.getVacancyMatches.mockResolvedValue({ profession: 'Data Engineer', total: 40, days: 30, ready: [job('etl')], almost: [],
    market: { sample: 40, reliable: true, coverage: 0.583, skills: [
      { skill: 'sql', share: 0.82, known: true }, { skill: 'airflow', share: 0.54, known: false }] } })
  await render(lang)
  expect(container.textContent).toContain(text.marketTitle)
  expect(container.textContent).toContain(text.coverage(58))
  expect(container.textContent).toContain(text.marketShare(82))
  expect(container.textContent).toContain(`✓ ${text.known}`)
  expect(container.textContent).not.toContain(text.unreliable(40))
  const bars = [...container.querySelectorAll('[aria-hidden="true"] i')].map(bar => bar.style.width)
  expect(bars).toEqual(['82%', '54%'])
})

test('marks a small sample as an early signal', async () => {
  api.getVacancyMatches.mockResolvedValue({ profession: 'Data Engineer', total: 7, days: 30, ready: [], almost: [],
    market: { sample: 7, reliable: false, coverage: 0, skills: [{ skill: 'sql', share: 0.5, known: false }] } })
  await render()
  expect(container.textContent).toContain(translations.en.vacancies.unreliable(7))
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
