import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import * as api from '../utils/api'
import { forgetTelegramBot } from '../components/TelegramFollow'
import { translations } from '../i18n'
import JuniorsPage from './JuniorsPage'

vi.mock('../utils/api')

let root, container
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  window.history.replaceState(null, '', '/juniors')
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
  api.getMarketVacancies.mockResolvedValue({ total: 0, offset: 0, items: [] })
})
afterEach(() => { act(() => root.unmount()); container.remove(); vi.resetAllMocks() })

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
  await act(async () => [...container.querySelectorAll('button')].find(button => button.textContent === 'Kaspi.kz').click())
  expect(api.getMarketVacancies).toHaveBeenLastCalledWith(expect.objectContaining({ q: 'Kaspi.kz', level: 'junior' }))
  // A search cleared since then stays cleared when the level changes.
  await act(async () => { const input = container.querySelector('input[type="search"]'); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, ''); input.dispatchEvent(new Event('input', { bubbles: true })) })
  await act(async () => new Promise(resolve => setTimeout(resolve, 500)))
  await act(async () => [...container.querySelectorAll('button')].find(button => button.textContent === translations.en.shell.juniorsPage.modes['1-3']).click())
  expect(container.querySelector('input[type="search"]').value).toBe('')
})

test('says when too few junior vacancies state a salary and hides an empty employer list', async () => {
  api.getMarketJuniors.mockResolvedValue(summary({ companies: [], salary: { open: 240, with_salary: 3, period: 'month', groups: [] } }))
  await render('ru')
  expect(container.textContent).toContain('Зарплата указана только в 3 джуниорских вакансиях')
  expect(container.querySelector('#juniors-companies')).toBeNull()
})

test('offers a retry when the data cannot be loaded', async () => {
  api.getMarketJuniors.mockRejectedValue(new Error('down'))
  await render()
  expect(container.querySelector('[role="alert"], button')).toBeTruthy()
})

test('offers the junior digest in Telegram when the bot is configured', async () => {
  forgetTelegramBot()
  api.getMarketJuniors.mockResolvedValue(summary())
  api.getTelegramBot.mockResolvedValue({ username: 'careerflow_live_bot' })
  await render('ru')
  const link = container.querySelector('a[href="https://t.me/careerflow_live_bot?start=juniors"]')
  expect(link).toBeTruthy()
  expect(container.textContent).toContain('Вакансии для джуниоров в Telegram')
})

test('toggles 1-3 years experience, syncs URL query, reloads summary and vacancies, and explains 1-3 in method', async () => {
  api.getMarketJuniors.mockImplementation(exp => Promise.resolve(summary(exp === '1-3' ? { junior: 540, in_country: 450, remote: 90 } : {})))
  await render('ru')
  expect(api.getMarketJuniors).toHaveBeenCalledWith('')
  expect(container.textContent).toContain('Режим «1–3 года»')
  const buttons = [...container.querySelector('[role="group"]').querySelectorAll('button')]
  expect(buttons.map(button => button.textContent)).toEqual(['Только для джуниоров', 'Плюс опыт 1–3 года'])
  expect(buttons[0].getAttribute('aria-pressed')).toBe('true')

  await act(async () => { buttons[1].click() })
  expect(window.location.search).toBe('?experience=1-3')
  expect(buttons[1].getAttribute('aria-pressed')).toBe('true')
  expect(api.getMarketJuniors).toHaveBeenLastCalledWith('1-3')
  expect(api.getMarketVacancies).toHaveBeenLastCalledWith(expect.objectContaining({ profession: null, level: 'junior-1-3' }))
  expect(container.textContent).toContain('Включая 500 вакансий на hh.kz с опытом 1–3 года.')

  await act(async () => { buttons[0].click() })
  expect(window.location.search).toBe('')
  expect(api.getMarketJuniors).toHaveBeenLastCalledWith('')
  expect(api.getMarketVacancies).toHaveBeenLastCalledWith(expect.objectContaining({ profession: null, level: 'junior' }))
})

test('initializes 1-3 years toggle from ?experience=1-3 in the address', async () => {
  window.history.replaceState(null, '', '/juniors?experience=1-3')
  api.getMarketJuniors.mockResolvedValue(summary({ junior: 540 }))
  await render('en')
  expect(api.getMarketJuniors).toHaveBeenCalledWith('1-3')
  expect(api.getMarketVacancies).toHaveBeenCalledWith(expect.objectContaining({ profession: null, level: 'junior-1-3' }))
  const buttons = [...container.querySelector('[role="group"]').querySelectorAll('button')]
  expect(buttons[1].getAttribute('aria-pressed')).toBe('true')
})

test('long lists show their top rows first and the rest on request', async () => {
  const professions = Array.from({ length: 12 }, (_, i) => ({ profession: `Role ${i}`, junior: 12 - i, open: 100, share: (12 - i) / 100 }))
  api.getMarketJuniors.mockResolvedValue(summary({ professions }))
  await render()
  const card = container.querySelector('[aria-labelledby="juniors-professions"]')
  expect(card.querySelectorAll('tbody tr')).toHaveLength(8)
  const more = [...card.querySelectorAll('button')].find(button => button.textContent === 'Show 4 more')
  await act(async () => more.click())
  expect(card.querySelectorAll('tbody tr')).toHaveLength(12)
  expect([...card.querySelectorAll('button')].some(button => button.textContent.startsWith('Show'))).toBe(false)
})

test("juniors of Russia's market: the switch asks for RU and keeps the Telegram follow for Kazakhstan", async () => {
  window.history.replaceState({}, '', '/juniors?country=ru')
  api.getMarketJuniors.mockResolvedValue(summary({ country: 'RU' }))
  api.getTelegramBot.mockResolvedValue({ username: 'careerflow_live_bot' })
  await render('ru')
  expect(api.getMarketJuniors).toHaveBeenLastCalledWith('', 'RU')
  expect(container.querySelector('h1').textContent).toBe('IT-вакансии для джуниоров в России')
  expect(api.getMarketVacancies).toHaveBeenLastCalledWith(expect.objectContaining({ country: 'RU', level: 'junior' }))
  expect(api.getTelegramBot).not.toHaveBeenCalled()
  const kazakhstan = [...container.querySelectorAll('button')].find(button => button.textContent === 'Казахстан')
  await act(async () => kazakhstan.click())
  expect(api.getMarketJuniors).toHaveBeenLastCalledWith('')
  expect(window.location.search).not.toContain('country')
})
