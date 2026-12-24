import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import { translations } from '../i18n'
import * as api from '../utils/api'
import { professionSlug } from '../data/professionPages'
import TelegramFollow, { forgetTelegramBot } from './TelegramFollow'

vi.mock('../utils/api')

let root, container
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  forgetTelegramBot()
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
})
afterEach(() => { act(() => root.unmount()); container.remove(); vi.resetAllMocks() })

const render = async (node, lang = 'ru') => act(async () => root.render(<AppProvider initialLanguage={lang}>{node}</AppProvider>))

test('links to the bot with the profession as the start argument', async () => {
  api.getTelegramBot.mockResolvedValue({ username: 'careerflow_bot' })
  await render(<TelegramFollow profession="UI/UX Designer" />)
  const link = container.querySelector('a')
  expect(link.getAttribute('href')).toBe('https://t.me/careerflow_bot?start=ui-ux-designer')
  expect(link.textContent).toBe(translations.ru.shell.telegram.button)
  expect(professionSlug('1C Developer')).toBe('1c-developer')
  // C++ and C# are different professions for the bot.
  await render(<TelegramFollow profession="C++ Developer" country="RU" />)
  expect(container.querySelector('a').getAttribute('href')).toBe('https://t.me/careerflow_bot?start=ru-cpp-developer')
  await render(<TelegramFollow profession="C# Developer" />)
  expect(container.querySelector('a').getAttribute('href')).toBe('https://t.me/careerflow_bot?start=csharp-developer')
})

test('stays hidden while the bot is not configured or cannot be reached', async () => {
  api.getTelegramBot.mockResolvedValue({ username: null })
  await render(<TelegramFollow profession="Data Analyst" />)
  expect(container.innerHTML).toBe('')
  forgetTelegramBot()
  api.getTelegramBot.mockRejectedValue(new Error('down'))
  await render(<TelegramFollow profession="QA Engineer" />)
  expect(container.innerHTML).toBe('')
})


test('a profession of the Russian market is followed there', async () => {
  api.getTelegramBot.mockResolvedValue({ username: 'careerflow_bot' })
  await render(<TelegramFollow profession="Data Analyst" country="RU" />)
  expect(container.querySelector('a').getAttribute('href')).toBe('https://t.me/careerflow_bot?start=ru-data-analyst')
  expect(container.textContent).toContain(translations.ru.shell.telegram.russiaText)
})
