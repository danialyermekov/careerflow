import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import * as auth from '../context/AuthContext'
import { translations } from '../i18n'
import CliLogin, { CliDevicesSection } from './CliLogin'
import { CLI_RETURN_KEY } from '../utils/authReturn'

vi.mock('../utils/supabase', () => ({
  getAuthHeaders: vi.fn().mockResolvedValue({ Authorization: 'Bearer test-jwt' }),
  supabase: null,
  completeOAuthCallback: vi.fn().mockResolvedValue(null),
  clearPrivateBrowserState: vi.fn(),
  getOAuthRedirectUrl: vi.fn().mockReturnValue('http://localhost/auth/callback'),
}))

let container, root, origFetch

beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  origFetch = global.fetch
  sessionStorage.clear()
  window.history.replaceState({}, '', '/cli?code=ABCD-EFGH')
  container = document.createElement('div')
  document.body.appendChild(container)
  root = createRoot(container)
})

afterEach(() => {
  act(() => root.unmount())
  container.remove()
  global.fetch = origFetch
  vi.restoreAllMocks()
})

test('signed-out /cli stores return path with code and triggers OAuth sign-in', async () => {
  const signIn = vi.fn()
  vi.spyOn(auth, 'useAuth').mockReturnValue({
    user: null,
    loading: false,
    error: false,
    configured: true,
    signIn,
  })

  await act(async () => {
    root.render(
      <AppProvider initialLanguage="ru">
        <CliLogin />
      </AppProvider>
    )
  })

  expect(JSON.parse(sessionStorage.getItem(CLI_RETURN_KEY))).toMatchObject({ target: '/cli?code=ABCD-EFGH' })
  expect(container.textContent).toContain('ABCD-EFGH')
  const googleBtn = container.querySelector('.loginGoogleBtn')
  await act(async () => googleBtn.click())
  expect(signIn).toHaveBeenCalledWith('google')
})

test('signed-in /cli verifies device code and approves sign-in', async () => {
  vi.spyOn(auth, 'useAuth').mockReturnValue({
    user: { id: 'u1', email: 'danial@example.com' },
    loading: false,
    error: false,
    configured: true,
    signIn: vi.fn(),
  })

  global.fetch = vi.fn((url, init = {}) => {
    if (url.endsWith('/cli/auth/code/ABCD-EFGH')) {
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve({
          user_code: 'ABCD-EFGH',
          device_name: 'Workstation (Windows)',
          status: 'pending',
          expires_at: '2026-12-18T12:00:00Z',
        }),
      })
    }
    if (url.endsWith('/cli/auth/approve') && init.method === 'POST') {
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve({ approved: true }),
      })
    }
    return Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) })
  })

  await act(async () => {
    root.render(
      <AppProvider initialLanguage="ru">
        <CliLogin />
      </AppProvider>
    )
  })

  expect(container.textContent).toContain('ABCD-EFGH')
  expect(container.textContent).toContain('Workstation (Windows)')

  const approveBtn = container.querySelector('.v3PrimaryBtn')
  expect(approveBtn.disabled).toBe(false)
  expect(approveBtn.textContent).toBe('Разрешить вход в CareerFlow CLI')

  await act(async () => approveBtn.click())
  expect(global.fetch).toHaveBeenCalledWith(
    '/cli/auth/approve',
    expect.objectContaining({ method: 'POST', body: JSON.stringify({ user_code: 'ABCD-EFGH' }) })
  )
  expect(container.textContent).toContain('Вход в CareerFlow CLI подтверждён')
})

test('signed-in /cli shows expired error when backend reports expired code', async () => {
  vi.spyOn(auth, 'useAuth').mockReturnValue({
    user: { id: 'u1' },
    loading: false,
    error: false,
    configured: true,
    signIn: vi.fn(),
  })

  global.fetch = vi.fn().mockResolvedValue({
    ok: true,
    status: 200,
    json: () => Promise.resolve({
      user_code: 'ABCD-EFGH',
      device_name: 'Old',
      status: 'expired',
      expires_at: '2026-12-17T12:00:00Z',
    }),
  })

  await act(async () => {
    root.render(
      <AppProvider initialLanguage="en">
        <CliLogin />
      </AppProvider>
    )
  })

  expect(container.querySelector('[role="alert"]').textContent).toContain('expired')
  expect(container.querySelector('.v3PrimaryBtn').disabled).toBe(true)
})

test('a wrong code from the link can be typed again, and a failed check can be repeated', async () => {
  vi.spyOn(auth, 'useAuth').mockReturnValue({ user: { id: 'u1' }, loading: false, error: false, configured: true, signIn: vi.fn() })
  const answer = (status, body = {}) => Promise.resolve({ ok: status === 200, status, json: async () => body })
  global.fetch = vi.fn(url => url.endsWith('ABCD-EFGH') ? answer(404) : answer(503))
  await act(async () => root.render(<AppProvider initialLanguage="en"><CliLogin /></AppProvider>))
  const input = container.querySelector('input')
  expect(input.value).toBe('ABCD-EFGH')
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, 'wxyz1234')
    input.dispatchEvent(new Event('input', { bubbles: true }))
  })
  const retry = [...container.querySelectorAll('button')].find(button => button.textContent === translations.en.product.retry)
  global.fetch = vi.fn(() => answer(200, { user_code: 'WXYZ-1234', device_name: 'Laptop', status: 'pending' }))
  await act(async () => retry.click())
  expect(global.fetch.mock.calls[0][0]).toContain('/cli/auth/code/WXYZ-1234')
  expect(container.querySelector('.v3PrimaryBtn').disabled).toBe(false)
})

test('CliDevicesSection lists connected CLI devices and disconnects one', async () => {
  vi.spyOn(auth, 'useAuth').mockReturnValue({
    user: { id: 'u1' },
    loading: false,
  })

  global.fetch = vi.fn((url, init = {}) => {
    if (url.endsWith('/cli/auth/tokens') && (!init.method || init.method === 'GET')) {
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve({
          items: [
            {
              id: 'tok-1',
              device_name: 'Danial-PC (Windows)',
              created_at: '2026-12-17T10:00:00Z',
              last_used_at: '2026-12-18T08:00:00Z',
              expires_at: '2027-03-17T10:00:00Z',
            },
          ],
        }),
      })
    }
    if (url.endsWith('/cli/auth/tokens/tok-1') && init.method === 'DELETE') {
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve({ revoked: true }),
      })
    }
    return Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) })
  })

  await act(async () => {
    root.render(
      <AppProvider initialLanguage="ru">
        <CliDevicesSection />
      </AppProvider>
    )
  })

  expect(container.textContent).toContain('Подключённые устройства CLI')
  expect(container.textContent).toContain('Danial-PC (Windows)')

  const disconnectBtn = container.querySelector('button')
  expect(disconnectBtn.textContent).toBe('Отключить')
  await act(async () => disconnectBtn.click())

  expect(global.fetch).toHaveBeenCalledWith(
    '/cli/auth/tokens/tok-1',
    expect.objectContaining({ method: 'DELETE' })
  )
  expect(container.textContent).not.toContain('Danial-PC (Windows)')
})
