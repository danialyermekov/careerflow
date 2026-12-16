import React, { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import { AuthProvider } from '../context/AuthContext'
import AppShell from './AppShell'

let root, container
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  localStorage.clear()
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
})
afterEach(() => { act(() => root.unmount()); container.remove() })

test('the shell shows crumbs, one marked language and a theme switch', async () => {
  await act(async () => root.render(<AppProvider initialLanguage="ru"><AuthProvider>
    <AppShell nav={<p>nav</p>} crumbs={['Результаты', 'Data Analyst']} actions={<button type="button">act</button>}>
      <p>content</p>
    </AppShell></AuthProvider></AppProvider>))
  const crumbs = [...container.querySelectorAll('header li')]
  expect(crumbs.map(item => item.textContent)).toEqual(['Результаты', 'Data Analyst'])
  expect(crumbs[1].getAttribute('aria-current')).toBe('page')
  const languages = [...container.querySelectorAll('[role="group"] button')]
  expect(languages.filter(button => button.getAttribute('aria-pressed') === 'true').map(button => button.textContent)).toEqual(['RU'])
  await act(async () => languages.find(button => button.textContent === 'EN').click())
  expect(document.documentElement.lang).toBe('en')
  const theme = container.querySelector('button[aria-label^="Theme"]')
  expect(document.documentElement.dataset.theme).toBe('dark')
  await act(async () => theme.click())
  expect(document.documentElement.dataset.theme).toBe('light')
  expect(container.textContent).toContain('content')
})
