import React, { act } from 'react'
import { createRoot } from 'react-dom/client'
import { Simulate } from 'react-dom/test-utils'
import { AppProvider } from '../context/AppContext'
import { translations } from '../i18n'
import * as api from '../utils/api'
import { clearLastResult, notifyHistoryCleared, readLastResult, rememberLastResult } from '../utils/lastResult'
import { clearPrivateBrowserState } from '../utils/supabase'
import { useAuth } from '../context/AuthContext'
import Navbar from './Navbar'

jest.mock('../context/AuthContext', () => ({ useAuth: jest.fn() }))
jest.mock('../utils/api')

let container, root
beforeEach(async () => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  localStorage.clear()
  sessionStorage.clear()
  useAuth.mockReturnValue({ user: null, loading: false })
  api.getRecommendationHistory.mockResolvedValue({ items: [] })
  container = document.createElement('div')
  document.body.appendChild(container)
  root = createRoot(container)
  await act(async () => root.render(<AppProvider><Navbar /></AppProvider>))
})
afterEach(() => { act(() => root.unmount()); container.remove(); jest.clearAllMocks() })

test('settings disclosure keeps sign-in outside and Escape closes it and restores focus', async () => {
  const trigger = container.querySelector('button[aria-expanded]')
  const panel = document.getElementById(trigger.getAttribute('aria-controls'))
  expect(panel.contains(container.querySelector('a[href="/#login"]'))).toBe(false)
  expect(trigger.getAttribute('aria-expanded')).toBe('false')
  await act(async () => trigger.click())
  expect(panel.dataset.open).toBe('true')
  const language = [...panel.querySelectorAll('button')].find(el => el.textContent === 'RU')
  language.focus()
  await act(async () => Simulate.keyDown(language, { key: 'Escape' }))
  expect(trigger.getAttribute('aria-expanded')).toBe('false')
  expect(panel.dataset.open).toBe('false')
  expect(document.activeElement).toBe(trigger)
})

test('language and theme changes keep the disclosure usable; leaving navigation closes it', async () => {
  const trigger = container.querySelector('button[aria-expanded]')
  await act(async () => trigger.click())
  await act(async () => [...container.querySelectorAll('button')].find(el => el.textContent === 'RU').click())
  expect(trigger.getAttribute('aria-label')).toBe('Настройки интерфейса')
  expect(trigger.getAttribute('aria-expanded')).toBe('true')
  await act(async () => container.querySelector('button[title]').click())
  expect(document.documentElement.dataset.theme).toBe('light')
  expect(trigger.getAttribute('aria-expanded')).toBe('true')
  await act(async () => Simulate.blur(trigger, { relatedTarget: document.body }))
  expect(trigger.getAttribute('aria-expanded')).toBe('false')
  expect(localStorage.getItem('lang')).toBe('ru')
  expect(localStorage.getItem('theme')).toBe('light')
})

test.each(['en', 'ru', 'kk'])('shows My results link from sessionStorage or signed-in history in %s', async lang => {
  await act(async () => root.render(<AppProvider key={lang} initialLanguage={lang}><Navbar /></AppProvider>))
  expect(container.querySelector('a[href^="/#results/"]')).toBeNull()

  await act(async () => rememberLastResult('session-abc'))
  clearPrivateBrowserState({ guest: false })
  expect(readLastResult()).toBe('session-abc')
  const link = container.querySelector('a[href="/#results/session-abc"]')
  expect(link).not.toBeNull()
  expect(link.textContent).toBe(translations[lang].shell.myResults)

  await act(async () => clearPrivateBrowserState({ guest: true }))
  expect(readLastResult()).toBeNull()
  expect(container.querySelector('a[href^="/#results/"]')).toBeNull()

  await act(async () => rememberLastResult('session-def'))
  await act(async () => clearLastResult())
  expect(container.querySelector('a[href^="/#results/"]')).toBeNull()

  useAuth.mockReturnValue({ user: { id: 'u1' }, loading: false })
  api.getRecommendationHistory.mockResolvedValue({ items: [{ id: '1', results: { session_id: 'saved-99' } }] })
  await act(async () => root.render(<AppProvider key={`${lang}-auth`} initialLanguage={lang}><Navbar /></AppProvider>))
  const savedLink = container.querySelector('a[href="/#results/saved-99"]')
  expect(savedLink).not.toBeNull()
  expect(savedLink.textContent).toBe(translations[lang].shell.myResults)

  await act(async () => notifyHistoryCleared())
  expect(container.querySelector('a[href^="/#results/"]')).toBeNull()
})

test('renders an aria-busy skeleton pill while authentication is loading', async () => {
  useAuth.mockReturnValue({ user: null, loading: true })
  await act(async () => root.render(<AppProvider initialLanguage="en"><Navbar /></AppProvider>))
  const account = container.querySelector('a[href="/#login"]')
  expect(account.getAttribute('aria-busy')).toBe('true')
  expect(account.querySelector('[aria-hidden="true"]')).not.toBeNull()
})
