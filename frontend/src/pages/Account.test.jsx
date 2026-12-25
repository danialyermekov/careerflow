import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import * as auth from '../context/AuthContext'
import { translations } from '../i18n'
import Account, { Login } from './Account'
import * as api from '../utils/api'
import { completeOAuthCallback, supabase } from '../utils/supabase'

vi.mock('../utils/api')

vi.mock('../utils/supabase', async () => {
  const actual = await vi.importActual('../utils/supabase')
  return {
    ...actual,
    supabase: { auth: { getSession: vi.fn(), onAuthStateChange: vi.fn(), signInWithOAuth: vi.fn(), signOut: vi.fn() } },
    completeOAuthCallback: vi.fn(),
    clearPrivateBrowserState: vi.fn(),
  }
})

let container, root
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  supabase.auth.getSession.mockResolvedValue({ data: { session: null } })
  completeOAuthCallback.mockResolvedValue(null)
  supabase.auth.onAuthStateChange.mockReturnValue({ data: { subscription: { unsubscribe: vi.fn() } } })
  supabase.auth.signInWithOAuth.mockResolvedValue({ error: null })
  api.getWeeklySummary.mockResolvedValue({ profile: false })
  api.cliAuthRequest.mockResolvedValue({ items: [] })
  container = document.createElement('div')
  document.body.appendChild(container)
  root = createRoot(container)
})

afterEach(() => {
  act(() => root.unmount())
  container.remove()
  vi.clearAllMocks()
})

test.each(['en', 'ru', 'kk'])('Login page renders single card without duplicate brand logo, title, buttons with icons, divider, and guest link in %s', async lang => {
  const t = translations[lang].beta
  await act(async () => {
    root.render(
      <AppProvider initialLanguage={lang}>
        <auth.AuthProvider>
          <Login />
        </auth.AuthProvider>
      </AppProvider>
    )
  })

  expect(container.querySelector('.loginBrand')).toBeNull()
  expect(container.querySelector('h1').textContent).toBe(t.welcome)
  expect(container.querySelector('.loginSubtitle').textContent).toBe(t.loginSubtitle)

  const googleBtn = container.querySelector('.loginGoogleBtn')
  const githubBtn = container.querySelector('.loginGithubBtn')
  expect(googleBtn).not.toBeNull()
  expect(githubBtn).not.toBeNull()
  expect(googleBtn.textContent).toContain(t.google)
  expect(githubBtn.textContent).toContain(t.github)
  expect(googleBtn.querySelector('svg')).not.toBeNull()
  expect(githubBtn.querySelector('svg')).not.toBeNull()

  const guestBtn = container.querySelector('.loginGuestBtn')
  expect(guestBtn).not.toBeNull()
  expect(guestBtn.getAttribute('href')).toBe('#profile')
  expect(guestBtn.textContent).toBe(t.guest)

  expect(container.querySelector('.loginGuestMuted').textContent).toBe(t.guestShortNote)
  expect(container.querySelector('.loginDivider').textContent).toBe(t.or)
})

test('Google and GitHub buttons trigger OAuth sign-in with correct provider', async () => {
  await act(async () => {
    root.render(
      <AppProvider initialLanguage="en">
        <auth.AuthProvider>
          <Login />
        </auth.AuthProvider>
      </AppProvider>
    )
  })

  const googleBtn = container.querySelector('.loginGoogleBtn')
  const githubBtn = container.querySelector('.loginGithubBtn')

  await act(async () => googleBtn.click())
  expect(supabase.auth.signInWithOAuth).toHaveBeenCalledWith(
    expect.objectContaining({ provider: 'google' })
  )

  await act(async () => githubBtn.click())
  expect(supabase.auth.signInWithOAuth).toHaveBeenCalledWith(
    expect.objectContaining({ provider: 'github' })
  )
})

test('unconfigured authentication explains why sign-in buttons are disabled', async () => {
  const mock = vi.spyOn(auth, 'useAuth').mockReturnValue({ configured: false, loading: false, error: null, signIn: vi.fn() })
  try {
    await act(async () => root.render(<AppProvider initialLanguage="en"><Login /></AppProvider>))
    expect(container.querySelector('.loginGoogleBtn').disabled).toBe(true)
    expect(container.querySelector('.loginGithubBtn').disabled).toBe(true)
    expect(container.querySelector('.loginAlert').textContent).toContain(translations.en.beta.authUnavailable)
    expect(container.querySelector('.loginAlert').textContent).not.toContain(translations.en.beta.authError)
  } finally {
    mock.mockRestore()
  }
})

test('Account shows aria-busy skeleton while loading, renders details, time, skills count, and single-item delete', async () => {
  const mock = vi.spyOn(auth, 'useAuth').mockReturnValue({
    user: { id: 'u1', email: 'danial@example.com', app_metadata: { provider: 'google' }, user_metadata: { full_name: 'Danial' } },
    signOut: vi.fn(),
  })
  const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
  let resolveHistory
  api.getRecommendationHistory.mockReturnValue(new Promise(resolve => { resolveHistory = resolve }))
  api.getTelegramLink.mockResolvedValue({ linked: false, available: true })
  api.deleteRecommendationSession.mockResolvedValue({ deleted: true })
  try {
    await act(async () => root.render(<AppProvider initialLanguage="ru"><Account /></AppProvider>))
    expect(container.querySelector('[aria-busy="true"]')).not.toBeNull()
    expect(container.querySelector('[aria-hidden="true"]')).not.toBeNull()

    await act(async () => resolveHistory({
      items: [{
        id: 'h1',
        createdAt: '2026-10-15T12:34:00Z',
        selectedProfession: 'Data Engineer',
        skillsCount: 5,
        results: { session_id: 'saved-de-1', final_scores: { 'Data Engineer': 0.84 } },
        progress: { done: ['programming::sql'] },
      }],
    }))
    const link = container.querySelector('.accountHistoryList a[href="/#results/saved-de-1"]')
    expect(link).not.toBeNull()
    expect(link.textContent).toBe(translations.ru.professions['Data Engineer'])
    expect(container.querySelector('.accountHistoryMain time').textContent).toMatch(/:\d\d/)
    expect(container.querySelector('.accountHistoryMeta').textContent).toContain('5 навыков')
    expect(container.querySelector('.accountHistoryMeta').textContent).toContain('84,0 / 100')
    expect(container.querySelectorAll('.v3PrimaryBtn')).toHaveLength(1)

    const details = container.querySelector('.accountDetails')
    expect(details.textContent).toContain('Google')
    expect(details.textContent).toContain(translations.ru.beta.telegramNotLinked)
    expect(details.textContent).toContain(translations.ru.beta.telegramConnect)

    // Linked in Telegram meanwhile: the page knows when the person is back.
    api.startTelegramLink.mockResolvedValue({ url: 'https://t.me/bot?start=x', expires_in: 900 })
    const opened = vi.spyOn(window, 'open').mockReturnValue({ location: {}, close: vi.fn() })
    await act(async () => [...details.querySelectorAll('button')].find(button => button.textContent === translations.ru.beta.telegramConnect).click())
    api.getTelegramLink.mockResolvedValue({ linked: true, available: true })
    await act(async () => window.dispatchEvent(new Event('focus')))
    expect(details.textContent).toContain(translations.ru.beta.telegramLinked)
    opened.mockRestore()

    const delBtn = container.querySelector('.accountHistoryDelete')
    await act(async () => delBtn.click())
    expect(api.deleteRecommendationSession).not.toHaveBeenCalled()
    await act(async () => delBtn.click())
    expect(api.deleteRecommendationSession).toHaveBeenCalledWith('h1')
    expect(container.querySelector('.accountHistoryRow')).toBeNull()
  } finally {
    confirmSpy.mockRestore()
    mock.mockRestore()
  }
})

test('Account shows Email sign-in fallback and Linked Telegram status', async () => {
  const mock = vi.spyOn(auth, 'useAuth').mockReturnValue({
    user: { id: 'u2', email: 'person@example.com', app_metadata: { provider: 'email' }, user_metadata: {} },
    signOut: vi.fn(),
  })
  api.getRecommendationHistory.mockResolvedValue({ items: [] })
  api.getTelegramLink.mockResolvedValue({ linked: true, available: true })
  try {
    await act(async () => root.render(<AppProvider initialLanguage="en"><Account /></AppProvider>))
    const details = container.querySelector('.accountDetails')
    expect(details.textContent).toContain('Email')
    expect(details.textContent).toContain(translations.en.beta.telegramLinked)
    expect(details.querySelector('a[href="/#applications"]')).not.toBeNull()
  } finally {
    mock.mockRestore()
  }
})

test('Account without a Telegram bot does not offer it, and says when its state is unknown', async () => {
  const mock = vi.spyOn(auth, 'useAuth').mockReturnValue({ user: { id: 'u2', email: 'person@example.com', app_metadata: {}, user_metadata: {} }, signOut: vi.fn() })
  api.getRecommendationHistory.mockResolvedValue({ items: [] })
  api.getTelegramLink.mockResolvedValue({ linked: false, available: false })
  try {
    await act(async () => root.render(<AppProvider initialLanguage="en"><Account /></AppProvider>))
    expect(container.querySelector('.accountDetails').textContent).not.toContain('Telegram')
    act(() => root.unmount()); root = createRoot(container)
    api.getTelegramLink.mockRejectedValue(new Error('offline'))
    await act(async () => root.render(<AppProvider initialLanguage="en"><Account /></AppProvider>))
    expect(container.querySelector('.accountDetails').textContent).toContain(translations.en.beta.telegramUnknown)
    expect(container.querySelector('.accountDetails').textContent).not.toContain(translations.en.beta.telegramNotLinked)
  } finally { mock.mockRestore() }
})

const signedIn = () => vi.spyOn(auth, 'useAuth').mockReturnValue({
  user: { id: 'u3', email: 'week@example.com', app_metadata: { provider: 'email' }, user_metadata: {} }, signOut: vi.fn(),
})

test.each(['en', 'ru', 'kk'])('Account shows the week\'s new fitting vacancies and the skill that unlocks most of them in %s', async lang => {
  const mock = signedIn()
  api.getRecommendationHistory.mockResolvedValue({ items: [{ id: 's1', top_profession: 'Data Engineer', createdAt: '2026-12-17T10:00:00Z',
    results: { session_id: 'abc-123', top_profession: 'Data Engineer', final_scores: {} }, progress: { done: [] } }] })
  api.getTelegramLink.mockResolvedValue({ linked: false, available: false })
  api.getWeeklySummary.mockResolvedValue({ profile: true, profession: 'Data Engineer', days: 7, since: '2026-12-11', new: 9,
    ready: 2, almost: 1, in_country: 2, remote: 1, learn: { skill: 'airflow', unlocks: 1 },
    vacancies: [{ title: 'Junior Data Engineer', company: 'Kaspi', url: 'https://hh.kz/vacancy/1' }] })
  try {
    await act(async () => root.render(<AppProvider initialLanguage={lang}><Account /></AppProvider>))
    const card = container.querySelector('.weeklySummary')
    expect(card.querySelector('h2').textContent).toBe({ en: 'Your week', ru: 'Ваша неделя', kk: 'Сіздің аптаңыз' }[lang])
    expect(card.querySelector('.weeklyHeadline').textContent).toContain('3')
    expect(card.querySelector('.weeklyHeadline').textContent).toContain(translations[lang].professions['Data Engineer'])
    expect(card.querySelector('a[href="https://hh.kz/vacancy/1"]').rel).toBe('noopener noreferrer')
    expect(card.textContent).toContain('Airflow')
    expect(card.querySelector('a[href="/#results/abc-123"]')).not.toBeNull()
  } finally { mock.mockRestore() }
})

test('Account asks for skills when there is no result, and shows an error with retry when the week cannot load', async () => {
  const mock = signedIn()
  api.getRecommendationHistory.mockResolvedValue({ items: [] })
  api.getTelegramLink.mockResolvedValue({ linked: false, available: false })
  try {
    await act(async () => root.render(<AppProvider initialLanguage="en"><Account /></AppProvider>))
    expect(container.querySelector('.weeklySummary a[href="/#profile"]')).not.toBeNull()
    act(() => root.unmount())
    root = createRoot(container)
    api.getWeeklySummary.mockRejectedValueOnce(new Error('API error: 503'))
    await act(async () => root.render(<AppProvider initialLanguage="en"><Account /></AppProvider>))
    expect(container.querySelector('.weeklySummary').textContent).toContain('Could not load this week')
    const retry = [...container.querySelectorAll('.weeklySummary button')].find(el => el.textContent === translations.en.product.retry)
    await act(async () => retry.click())
    expect(container.querySelector('.weeklySummary a[href="/#profile"]')).not.toBeNull()
  } finally { mock.mockRestore() }
})

test('Account says when no new vacancy fits this week', async () => {
  const mock = signedIn()
  api.getRecommendationHistory.mockResolvedValue({ items: [] })
  api.getTelegramLink.mockResolvedValue({ linked: false, available: false })
  api.getWeeklySummary.mockResolvedValue({ profile: true, profession: 'Data Engineer', new: 4, ready: 0, almost: 0, in_country: 0, remote: 0, vacancies: [], learn: null })
  try {
    await act(async () => root.render(<AppProvider initialLanguage="en"><Account /></AppProvider>))
    expect(container.querySelector('.weeklySummary').textContent).toContain('No new Data Engineer vacancies fit your skills this week')
    expect(container.querySelector('.weeklySummary ul')).toBeNull()
  } finally { mock.mockRestore() }
})
