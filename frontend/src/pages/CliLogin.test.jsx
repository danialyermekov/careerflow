import React, { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import * as auth from '../context/AuthContext'
import CliLogin, { CliDevicesSection } from './CliLogin'
import { CLI_RETURN_KEY } from '../utils/authReturn'

jest.mock('../utils/supabase', () => ({
  getAuthHeaders: jest.fn().mockResolvedValue({ Authorization: 'Bearer test-jwt' }),
  supabase: null,
  completeOAuthCallback: jest.fn().mockResolvedValue(null),
  clearPrivateBrowserState: jest.fn(),
  getOAuthRedirectUrl: jest.fn().mockReturnValue('http://localhost/auth/callback'),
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
  jest.restoreAllMocks()
})

test('signed-out /cli stores return path with code and triggers OAuth sign-in', async () => {
  const signIn = jest.fn()
  jest.spyOn(auth, 'useAuth').mockReturnValue({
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

  expect(sessionStorage.getItem(CLI_RETURN_KEY)).toBe('/cli?code=ABCD-EFGH')
  expect(container.textContent).toContain('ABCD-EFGH')
  const googleBtn = container.querySelector('.loginGoogleBtn')
  await act(async () => googleBtn.click())
  expect(signIn).toHaveBeenCalledWith('google')
})

test('signed-in /cli verifies device code and approves sign-in', async () => {
  jest.spyOn(auth, 'useAuth').mockReturnValue({
    user: { id: 'u1', email: 'danial@example.com' },
    loading: false,
    error: false,
    configured: true,
    signIn: jest.fn(),
  })

  global.fetch = jest.fn((url, init = {}) => {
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
  jest.spyOn(auth, 'useAuth').mockReturnValue({
    user: { id: 'u1' },
    loading: false,
    error: false,
    configured: true,
    signIn: jest.fn(),
  })

  global.fetch = jest.fn().mockResolvedValue({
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

test('CliDevicesSection lists connected CLI devices and disconnects one', async () => {
  jest.spyOn(auth, 'useAuth').mockReturnValue({
    user: { id: 'u1' },
    loading: false,
  })

  global.fetch = jest.fn((url, init = {}) => {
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
