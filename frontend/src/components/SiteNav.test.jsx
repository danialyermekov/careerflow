import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import { useAuth } from '../context/AuthContext'
import { PAGES } from '../pages'
import { translations } from '../i18n'
import * as api from '../utils/api'
import { rememberLastResult } from '../utils/lastResult'
import SiteFrame from './SiteFrame'

vi.mock('../context/AuthContext', () => ({ useAuth: vi.fn() }))
vi.mock('../utils/api')

let container, root
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  localStorage.clear()
  sessionStorage.clear()
  window.history.replaceState({}, '', '/')
  useAuth.mockReturnValue({ user: null, loading: false })
  api.getRecommendationHistory.mockResolvedValue({ items: [] })
  container = document.createElement('div')
  document.body.appendChild(container)
  root = createRoot(container)
})
afterEach(() => { act(() => root.unmount()); container.remove(); vi.clearAllMocks() })
const show = (page, lang = 'en') => act(async () => root.render(<AppProvider key={page + lang} initialLanguage={lang}><SiteFrame page={page}><main /></SiteFrame></AppProvider>))
const links = () => [...container.querySelectorAll('aside a')].map(link => link.getAttribute('href'))

test('every page but the home page and signing in has the same sidebar, and says where it is', async () => {
  let first = null
  const pages = [...Object.keys(PAGES).filter(page => page !== 'results'), 'professions/data-analyst', 'professions/compare', 'skills/sql', 'cities/almaty', 'notFound', 'resultWaiting', 'resultUnavailable']
  for (const lang of ['en', 'ru', 'kk']) for (const page of pages) {
    await show(page, lang)
    const sidebar = container.querySelector('aside')
    if (['hero', 'login', 'cli'].includes(page)) { expect(sidebar).toBeNull(); continue }
    if (lang === 'en') { first ||= links(); expect(links()).toEqual(first) }
    const crumbs = [...container.querySelectorAll('header li')].map(item => item.textContent)
    expect(crumbs.length, page).toBeGreaterThan(0)
    for (const crumb of crumbs) expect(crumb, `${lang} ${page}`).toBeTruthy()
    expect(sidebar.querySelectorAll('[aria-current]').length, page).toBeLessThan(2)
  }
})

test('the open part of the market is marked, on a page inside it too', async () => {
  await show('professions/data-analyst')
  const current = container.querySelector('aside [aria-current]')
  expect(current.getAttribute('href')).toBe('/professions')
  expect(current.getAttribute('aria-current')).toBe('true')
  expect([...container.querySelectorAll('header li')].map(item => item.textContent)).toEqual(['Market', 'Professions', translations.en.professions['Data Analyst']])
  await show('learn/python')
  expect([...container.querySelectorAll('aside [aria-current]')].map(link => link.getAttribute('href'))).toEqual(['/learn/python'])
})

test('without a result the sidebar offers a profile, with one its four tabs', async () => {
  await show('market')
  expect(links()[1]).toBe('/#profile') // after the logo
  await act(async () => rememberLastResult('session-abc'))
  expect(links().slice(1, 5)).toEqual(['/#results/session-abc', '/#results/session-abc/all', '/#results/session-abc/roadmap', '/#results/session-abc/history'])
})

test('the newest saved result is asked for once for the bar and the sidebar', async () => {
  useAuth.mockReturnValue({ user: { id: 'u1' }, loading: false })
  api.getRecommendationHistory.mockResolvedValue({ items: [{ results: { session_id: 'saved-99' } }] })
  await show('market')
  expect(links()).toContain('/#results/saved-99/roadmap')
  expect(api.getRecommendationHistory).toHaveBeenCalledTimes(1)
})

test('the links keep the market: of the address, or of the city', async () => {
  window.history.replaceState({}, '', '/market?country=ru')
  await show('market')
  expect(links()).toContain('/salaries?country=ru')
  window.history.replaceState({}, '', '/cities/moscow')
  await show('cities/moscow')
  expect(links()).toContain('/salaries?country=ru')
  expect(container.querySelector('header li a').getAttribute('href')).toBe('/market?country=ru')
})
