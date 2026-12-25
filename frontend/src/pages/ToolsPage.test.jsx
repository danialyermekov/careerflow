import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import { translations } from '../i18n'
import ToolsPage from './ToolsPage'

let container, root
beforeEach(() => { container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container) })
afterEach(() => { act(() => root.unmount()); container.remove(); localStorage.clear() })

test.each(['en', 'ru', 'kk'])('a command is copied exactly as it is shown and every command is explained in %s', async lang => {
  localStorage.setItem('lang', lang)
  const text = translations[lang].shell.toolsPage
  const writeText = vi.fn().mockResolvedValue()
  Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
  await act(async () => root.render(<AppProvider><ToolsPage /></AppProvider>))
  const button = container.querySelector('button[aria-label$="Cursor"]')
  await act(async () => button.click())
  expect(writeText).toHaveBeenCalledWith(button.parentElement.querySelector('code').textContent)
  expect(JSON.parse(writeText.mock.calls[0][0]).mcpServers.careerflow.url).toBe('https://careerflow.live/mcp')
  expect(button.textContent).toBe(text.copied)
  expect([...container.querySelectorAll('dl > div dd')].map(node => node.textContent)).toEqual(text.commands)
  expect(container.querySelectorAll('dl dt')).toHaveLength(text.commands.length)
})
