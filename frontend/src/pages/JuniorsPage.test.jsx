import React, { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import * as api from '../utils/api'
import JuniorsPage from './JuniorsPage'

jest.mock('../utils/api')

let root, container
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
  api.getMarketVacancies.mockResolvedValue({ total: 0, offset: 0, items: [] })
})
afterEach(() => { act(() => root.unmount()); container.remove(); jest.resetAllMocks() })

const render = async (lang = 'en') => act(async () => root.render(<AppProvider initialLanguage={lang}><JuniorsPage /></AppProvider>))
const summary = extra => ({
  country: 'KZ', updated: '2026-12-17', open: 3000, junior: 240, in_country: 150, remote: 90,
  experience: { none: 120, one_to_three: 500 },
  professions: [{ profession: 'IT Support Specialist', junior: 30, open: 120, share: 0.25 }, { profession: 'Data Analyst', junior: 12, open: 100, share: 0.12 }],
  skills: [{ skill: 'sql', share: 0.41 }, { skill: 'ci/cd', share: 0.1 }],
  companies: [{ company: 'Kaspi.kz', open: 6 }],
  salary: { open: 240, with_salary: 60, period: 'month', groups: [{ currency: 'KZT', count: 50, median: 350000, p25: 280000, p75: 450000 }] },
  ...extra,
})

test('shows junior counts, easier professions, skills, salaries, employers and junior vacancies', async () => {
  api.getMarketJuniors.mockResolvedValue(summary())
  await render()
  const text = container.textContent
  expect(text).toContain('240 of 3,000 open IT vacancies.')
  expect(text).toContain('Another 500 on hh.kz ask for 1–3 years of experience.')
  expect(container.querySelector('a[href="/professions/it-support-specialist"]').closest('tr').textContent).toContain('25%')
  expect(text).toContain('SQL'); expect(text).toContain('41%')
  expect(text).toContain('Kaspi.kz')
  expect(text).toMatch(/350,000/)
  expect(api.getMarketVacancies).toHaveBeenCalledWith(expect.objectContaining({ profession: null, level: 'junior' }))
})

test('says when too few junior vacancies state a salary and hides an empty employer list', async () => {
  api.getMarketJuniors.mockResolvedValue(summary({ companies: [], salary: { open: 240, with_salary: 3, period: 'month', groups: [] } }))
  await render('ru')
  expect(container.textContent).toContain('Зарплату указывают только 3 джуниорских вакансий')
  expect(container.querySelector('#juniors-companies')).toBeNull()
})

test('offers a retry when the data cannot be loaded', async () => {
  api.getMarketJuniors.mockRejectedValue(new Error('down'))
  await render()
  expect(container.querySelector('[role="alert"], button')).toBeTruthy()
})

test('offers the junior digest in Telegram when the bot is configured', async () => {
  require('../components/TelegramFollow').forgetTelegramBot()
  api.getMarketJuniors.mockResolvedValue(summary())
  api.getTelegramBot.mockResolvedValue({ username: 'careerflow_live_bot' })
  await render('ru')
  const link = container.querySelector('a[href="https://t.me/careerflow_live_bot?start=juniors"]')
  expect(link).toBeTruthy()
  expect(container.textContent).toContain('Вакансии для джуниоров в Telegram')
})
