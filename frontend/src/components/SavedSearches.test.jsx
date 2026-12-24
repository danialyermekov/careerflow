import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import { useAuth } from '../context/AuthContext'
import { translations } from '../i18n'
import * as api from '../utils/api'
import SavedSearches, { formatSearchFilters, savedSearchHref } from './SavedSearches'
import MarketVacancyList from './MarketVacancyList'

vi.mock('../utils/api')
vi.mock('../context/AuthContext', () => ({ useAuth: vi.fn() }))

let root, container
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  window.history.replaceState({}, '', '/market')
  container = document.createElement('div')
  document.body.appendChild(container)
  root = createRoot(container)
  localStorage.clear()
  sessionStorage.clear()
  useAuth.mockReturnValue({ user: null })
  api.getMarketVacancies.mockResolvedValue({ total: 0, offset: 0, cities: [], items: [] })
  api.getApplications.mockResolvedValue({ items: [], summary: {} })
})
afterEach(() => {
  act(() => root.unmount())
  container.remove()
  vi.resetAllMocks()
  window.history.replaceState({}, '', '/')
})

const render = async (node, lang = 'ru') => act(async () => root.render(<AppProvider initialLanguage={lang}>{node}</AppProvider>))

test('Account SavedSearches shows new badge, Open link with filters, Delete and Telegram toggle gated by link status', async () => {
  const sample = {
    id: 's-1',
    name: 'Data Analyst · Алматы · Офис',
    filters: { profession: 'Data Analyst', city: 'almaty', work_format: 'office', fresh_days: 3 },
    notify_telegram: false,
    last_seen_at: '2026-12-17T08:00:00+00:00',
    open: 14,
    new: 4,
  }
  api.getSavedSearches.mockResolvedValue({ items: [sample], limit: 10 })
  api.updateSavedSearch.mockResolvedValue({ ...sample, notify_telegram: true })
  api.deleteSavedSearch.mockResolvedValue({ deleted: true })

  // Without linked Telegram: toggle is disabled and hint is shown.
  await render(<SavedSearches telegramLinked={false} telegramAvailable />, 'ru')
  const ss = translations.ru.shell.marketPage.savedSearches
  expect(container.textContent).toContain('Data Analyst · Алматы · Офис')
  expect(container.textContent).toContain(ss.openCount('14'))
  expect(container.textContent).toContain(ss.newCount('4', 4))
  expect(container.textContent).toContain(ss.telegramNeedLink)
  const tgDisabled = container.querySelector('input[type="checkbox"]')
  expect(tgDisabled.disabled).toBe(true)

  const openLink = container.querySelector('a')
  expect(openLink.textContent).toBe(ss.openBtn)
  expect(openLink.getAttribute('href')).toBe(savedSearchHref(sample, 'ru'))
  expect(openLink.getAttribute('href')).toContain('city=almaty')
  expect(openLink.getAttribute('href')).toContain('work_format=office')
  expect(openLink.getAttribute('href')).toContain('fresh=3')
  expect(openLink.getAttribute('href')).toContain('search_id=s-1')
  expect(openLink.getAttribute('href')).toContain('new_since=')

  // With linked Telegram: toggle is enabled and persists via updateSavedSearch; Delete removes the row.
  act(() => root.unmount()); root = createRoot(container)
  await render(<SavedSearches telegramLinked={true} />, 'ru')
  const tgEnabled = container.querySelector('input[type="checkbox"]')
  expect(tgEnabled.disabled).toBe(false)
  await act(async () => tgEnabled.click())
  expect(api.updateSavedSearch).toHaveBeenCalledWith('s-1', { notify_telegram: true })

  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true)
  const deleteBtn = [...container.querySelectorAll('button')].find(btn => btn.textContent === ss.deleteBtn)
  await act(async () => deleteBtn.click())
  expect(api.deleteSavedSearch).toHaveBeenCalledWith('s-1')
  expect(confirm).toHaveBeenCalledWith(ss.deleteConfirm)
  expect(container.textContent).toContain(ss.accountEmpty)
  confirm.mockRestore()
})

test('Without a Telegram bot nothing about it is shown, and searches that did not load can be asked for again', async () => {
  const ss = translations.ru.shell.marketPage.savedSearches
  api.getSavedSearches.mockRejectedValueOnce(new Error('offline'))
  await render(<SavedSearches />, 'ru')
  expect(container.querySelector('[role="alert"]').textContent).toContain(ss.loadError)
  api.getSavedSearches.mockResolvedValue({ items: [{ id: 's-1', name: 'QA', filters: {}, open: 1, new: 0 }], limit: 10 })
  await act(async () => container.querySelector('[role="alert"] button').click())
  expect(container.textContent).toContain('QA')
  expect(container.textContent).not.toContain('Telegram')
  expect(container.querySelector('input[type="checkbox"]')).toBeNull()
})

test('Save search prompts sign-in for guests and saves filters with default name for signed-in users', async () => {
  api.getMarketVacancies.mockResolvedValue({ total: 2, offset: 0, cities: [{ city: 'almaty', count: 2 }], items: [] })
  const ss = translations.ru.shell.marketPage.savedSearches

  // Guest gets sign-in prompt.
  await render(<MarketVacancyList profession="Data Analyst" place={null} level={null} />, 'ru')
  const saveBtn = [...container.querySelectorAll('button')].find(btn => btn.textContent === ss.saveBtn)
  await act(async () => saveBtn.click())
  expect(container.textContent).toContain(ss.signInPrompt)
  expect(container.querySelector('a[href$="#login"]')).not.toBeNull()

  // Signed-in user sees prefilled name and submits to createSavedSearch.
  act(() => root.unmount()); root = createRoot(container)
  useAuth.mockReturnValue({ user: { id: 'u-1', email: 'a@b.c' } })
  window.history.replaceState({}, '', '/market?city=almaty&work_format=office')
  api.createSavedSearch.mockResolvedValue({ id: 's-2', name: 'Аналитик данных · Алматы · Офис', open: 2, new: 0 })

  await render(<MarketVacancyList profession="Data Analyst" place={null} level={null} />, 'ru')
  const saveBtnAuthed = [...container.querySelectorAll('button')].find(btn => btn.textContent === ss.saveBtn)
  await act(async () => saveBtnAuthed.click())
  const input = container.querySelector(`input[aria-label="${ss.nameLabel}"]`)
  expect(input.value).toBe('Аналитик данных · Алматы · Офис')

  const form = input.closest('form')
  await act(async () => form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })))
  expect(api.createSavedSearch).toHaveBeenCalledWith({
    name: 'Аналитик данных · Алматы · Офис',
    filters: { profession: 'Data Analyst', city: 'almaty', work_format: 'office' },
  })
  expect(container.textContent).toContain(ss.savedMsg)
})

test('Opening a saved search URL restores filters, marks new items, toggles only-new and calls markSavedSearchSeen', async () => {
  useAuth.mockReturnValue({ user: { id: 'u-1', email: 'a@b.c' } })
  window.history.replaceState({}, '', '/ru/market?city=almaty&search_id=s-9&new_since=2026-12-17T08:00:00Z')
  api.markSavedSearchSeen.mockResolvedValue({ id: 's-9', new: 0 })
  api.getMarketVacancies.mockResolvedValue({
    total: 2,
    offset: 0,
    cities: [{ city: 'almaty', count: 2 }],
    items: [
      { title: 'Fresh Analyst', company: 'Kaspi.kz', url: 'https://hh.kz/1', source: 'hh', profession: 'Data Analyst', skills: ['sql'], location_country: 'KZ', location_city: 'almaty', work_format: 'office', published_at: '2026-12-18T06:00:00Z', is_new: true },
      { title: 'Older Analyst', company: 'Halyk', url: 'https://hh.kz/2', source: 'hh', profession: 'Data Analyst', skills: ['sql'], location_country: 'KZ', location_city: 'almaty', work_format: 'office', published_at: '2026-12-15T06:00:00Z', is_new: false },
    ],
  })

  await render(<MarketVacancyList profession={null} place={null} level={null} />, 'ru')
  const ss = translations.ru.shell.marketPage.savedSearches

  expect(api.getMarketVacancies).toHaveBeenCalledWith(expect.objectContaining({
    city: 'almaty',
    newSince: '2026-12-17T08:00:00Z',
  }))
  expect(api.markSavedSearchSeen).toHaveBeenCalledWith('s-9')
  expect(container.textContent).toContain(ss.newBadge)
  expect(container.textContent).toContain('Fresh Analyst')
  expect(container.textContent).toContain('Older Analyst')

  // Toggle "Только новые".
  const onlyNewCheckbox = [...container.querySelectorAll('label')].find(l => l.textContent.includes(ss.onlyNew)).querySelector('input')
  // The server narrows the whole list, not the page of it that is on the screen.
  api.getMarketVacancies.mockResolvedValue({ total: 1, offset: 0, cities: [{ city: 'almaty', count: 1 }], items: [
    { title: 'Newest Analyst', company: 'Kaspi.kz', url: 'https://hh.kz/3', source: 'hh', profession: 'Data Analyst', skills: ['sql'], published_at: '2026-12-18T06:00:00Z', is_new: true }] })
  await act(async () => onlyNewCheckbox.click())
  expect(api.getMarketVacancies).toHaveBeenLastCalledWith(expect.objectContaining({ newSince: '2026-12-17T08:00:00Z', onlyNew: true }))
  expect(container.textContent).toContain('Newest Analyst')
  expect(container.textContent).not.toContain('Older Analyst')
})


test('a search of the Russian market opens the Russian market and says so', () => {
  const filters = { country: 'RU', profession: 'Data Analyst', city: 'moscow' }
  const href = savedSearchHref({ id: 's-2', filters }, 'ru')
  expect(href).toMatch(/^\/ru\/market\?country=ru&profession=Data\+Analyst/)
  expect(formatSearchFilters(filters, { t: translations.ru, lang: 'ru' })).toContain(translations.ru.shell.marketPage.countries.RU)
})
