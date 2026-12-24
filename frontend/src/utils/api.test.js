import * as api from './api'
import { clearLLMSettings, getLLMSettings, saveLLMSettings } from './llmSettings'
import * as authUtils from './supabase'
import { rememberDemoSession } from './demoProfile'

beforeEach(() => {
  clearLLMSettings()
  sessionStorage.clear()
  saveLLMSettings('anthropic', 'test-only-secret')
  global.fetch = vi.fn().mockResolvedValue({ ok: true, json: async () => ({}) })
})
afterEach(() => { delete global.fetch })

test('free preview uses cookies and bounded history, without BYOK or server key headers', async () => {
  await api.sendTrialMessage('session', Array.from({ length: 8 }, () => ({ role: 'user', content: 'x'.repeat(1200) })), 'Career question', 'en')
  const [url, options] = fetch.mock.calls[0]
  expect(url).toContain('/ai/preview')
  expect(options.credentials).toBe('include')
  expect(options.headers['X-LLM-API-Key']).toBeUndefined()
  expect(options.headers['X-LLM-Provider']).toBeUndefined()
  const body = JSON.parse(options.body)
  expect(body.history).toHaveLength(4)
  expect(body.history[0].content).toHaveLength(1000)
  expect(body.consent).toBe(true)
  expect(options.body).not.toContain('test-only-secret')
})

test('demo calls stay guest-owned while the preview quota follows verified auth', async () => {
  const auth = vi.spyOn(authUtils, 'getAuthHeaders').mockResolvedValue({ Authorization: 'Bearer verified-test-user' })
  try {
    await api.getRecommendation({}, { demo: true })
    expect(fetch.mock.calls[0][1].headers.Authorization).toBeUndefined()
    expect(fetch.mock.calls[0][1].headers['X-Guest-Token']).toBeTruthy()
    rememberDemoSession('demo-session')
    await api.saveRoadmapProgress('demo-session', {})
    expect(fetch.mock.calls[1][1].headers.Authorization).toBeUndefined()
    await api.sendTrialMessage('demo-session', [], 'Career advice', 'en')
    expect(fetch.mock.calls[2][1].headers.Authorization).toBe('Bearer verified-test-user')
    expect(fetch.mock.calls[2][1].headers['X-Demo-Session']).toBe('true')
    expect(fetch.mock.calls[2][1].headers['X-Guest-Token']).toBeTruthy()
  } finally { auth.mockRestore() }
})

test.each([
  () => api.sendChat('session', [], 'Career question'),
  () => api.sendChatStream({ session_id: 'session', history: [], message: 'Career question' }),
  () => api.transcribeVoice(new Blob(['audio'], { type: 'audio/wav' }), 'en'),
])('AI calls send credentials only in headers', async call => {
  await call()
  const [url, options] = fetch.mock.calls[0]
  expect(options.headers['X-LLM-Provider']).toBe('anthropic')
  expect(options.headers['X-LLM-API-Key']).toBe('test-only-secret')
  expect(url).not.toContain('test-only-secret')
  expect(String(options.body)).not.toContain('test-only-secret')
})

test.each([
  () => api.getRecommendation({ skills: ['python'] }),
  () => api.parseResume({ name: 'resume.txt', type: 'text/plain', arrayBuffer: async () => new ArrayBuffer(0) }),
  () => api.getRecommendationHistory(),
  () => api.clearRecommendationHistory(),
  () => api.getRecommendationState('session'),
  () => api.saveRoadmapProgress('session', { doneSkills: [] }),
  () => api.saveCourseFilterPreferences('session', {}),
  () => api.filterCourses(['sql'], {}),
])('unrelated calls never send LLM credentials', async call => {
  await call()
  expect(JSON.stringify(fetch.mock.calls)).not.toContain('test-only-secret')
  expect(fetch.mock.calls[0][1]?.headers?.['X-LLM-Provider']).toBeUndefined()
})

test('missing credentials prevent an AI request but do not block recommendations', async () => {
  clearLLMSettings()
  await expect(api.sendChat('session', [], 'Question')).rejects.toMatchObject({ code: 'key_missing' })
  expect(fetch).not.toHaveBeenCalled()
  await api.getRecommendation({})
  expect(fetch).toHaveBeenCalledTimes(1)
})

test('provider errors keep the in-memory key and hide arbitrary response text', async () => {
  fetch.mockResolvedValue({ ok: false, json: async () => ({ detail: { code: 'key_rejected', message: 'test-only-secret' } }) })
  await expect(api.sendChat('session', [], 'Question')).rejects.toMatchObject({ code: 'key_rejected', message: 'AI request failed.' })
  expect(getLLMSettings().apiKey).toBe('test-only-secret')
})

test('stream payload serializes only conversation fields', async () => {
  await api.sendChatStream({ session_id: 'session', history: [{ role: 'user', content: 'Question', apiKey: 'test-only-secret' }], message: 'Question', apiKey: 'test-only-secret' })
  const body = JSON.parse(fetch.mock.calls[0][1].body)
  expect(body).toEqual({ session_id: 'session', history: [{ role: 'user', content: 'Question' }], message: 'Question' })
})

test('production uses the same origin on custom ports and preserves an explicit API URL', async () => {
  const location = window.location
  Object.defineProperty(window, 'location', { configurable: true, value: { hostname: '127.0.0.1', port: '18000' } })
  try {
    for (const [mode, configured, expected] of [
      ['production', '', '/recommend'], ['development', '', 'http://localhost:8000/recommend'],
      ['production', 'https://api.example.test', 'https://api.example.test/recommend'],
    ]) {
      vi.stubEnv('DEV', mode === 'development')
      vi.stubEnv('REACT_APP_API_URL', configured)
      vi.resetModules()
      const client = await import('./api')
      await client.getRecommendation({})
      expect(fetch.mock.calls.at(-1)[0]).toBe(expected)
    }
  } finally {
    Object.defineProperty(window, 'location', { configurable: true, value: location })
    vi.unstubAllEnvs()
  }
})

test('a refused session is renewed once and the request repeated; a session that is over is not tried again', async () => {
  const headers = vi.spyOn(authUtils, 'getAuthHeaders').mockResolvedValue({ Authorization: 'Bearer old' })
  const refresh = vi.spyOn(authUtils, 'refreshAuthHeaders').mockResolvedValue({ Authorization: 'Bearer new' })
  try {
    fetch.mockResolvedValueOnce({ ok: false, status: 401 }).mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ items: [] }) })
    await expect(api.getApplications()).resolves.toEqual({ items: [] })
    expect(fetch.mock.calls.map(call => call[1].headers.Authorization)).toEqual(['Bearer old', 'Bearer new'])
    refresh.mockResolvedValue(null); fetch.mockClear(); fetch.mockResolvedValue({ ok: false, status: 401 })
    await expect(api.getApplications()).rejects.toMatchObject({ status: 401 })
    expect(fetch).toHaveBeenCalledTimes(1)
    // A rejected provider key is a 401 too: the question is not asked twice.
    refresh.mockClear(); fetch.mockClear()
    await expect(api.sendChat('s', [], 'Hello')).rejects.toBeTruthy()
    expect(fetch).toHaveBeenCalledTimes(1); expect(refresh).not.toHaveBeenCalled()
  } finally { headers.mockRestore(); refresh.mockRestore() }
})
