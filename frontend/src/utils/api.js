import { getLLMHeaders } from './llmSettings'
import { getAuthHeaders, getGuestHeaders, refreshAuthHeaders } from './supabase'
import { isDemoSession } from './demoProfile'

const PUBLIC_TIMEOUT = 45000 // the server may be waking up; after this the page offers to try again

// A server that never answers becomes an error, not a skeleton for ever. The caller's own signal still works.
async function publicFetch(url, options = {}) {
  const controller = new AbortController()
  const stop = () => controller.abort()
  const timer = setTimeout(stop, PUBLIC_TIMEOUT)
  options.signal?.addEventListener('abort', stop)
  if (options.signal?.aborted) stop()
  try { return await fetch(url, { ...options, signal: controller.signal }) } finally {
    clearTimeout(timer)
    options.signal?.removeEventListener('abort', stop)
  }
}

// `timeout: false` for what may rightly take long: an assistant's answer or an upload.
async function authorizedFetch(url, options = {}) {
  const { demo = false, timeout = true, ...init } = options
  const send = headers => (timeout ? publicFetch : fetch)(url, { ...init, headers: { ...init.headers, ...headers } })
  const headers = demo ? getGuestHeaders() : await getAuthHeaders()
  const res = await send(headers)
  // A 401 of an assistant request can be about the provider's key, and repeating it could be paid for twice.
  if (res.status !== 401 || !headers.Authorization || !timeout) return res
  const renewed = await refreshAuthHeaders()
  return renewed ? send(renewed) : res
}

async function checkAIResponse(res) {
  if (res.ok) return
  let code = 'provider_unavailable'
  try { code = (await res.json()).detail?.code || code } catch {}
  // Show localized, known errors in the UI, never arbitrary response bodies.
  throw Object.assign(new Error('AI request failed.'), { code })
}

function getBaseUrl() {
  if (import.meta.env.REACT_APP_API_URL) {
    return import.meta.env.REACT_APP_API_URL
  }

  if (import.meta.env.DEV && typeof window !== 'undefined' && ['localhost', '127.0.0.1'].includes(window.location.hostname)) {
    if (window.location.port !== '8000' && window.location.port !== '') {
      return 'http://localhost:8000'
    }
  }

  return ''
}

const BASE = getBaseUrl()

export async function getRecommendation(profile, { demo = false } = {}) {
  const res = await authorizedFetch(`${BASE}/recommend`, {
    method: 'POST',
    demo,
    headers: { 'Content-Type': 'application/json', ...demo ? { 'X-Demo-Session': 'true' } : {} },
    body: JSON.stringify(profile),
  })
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

export async function sendChat(sessionId, history, message) {
  const res = await authorizedFetch(`${BASE}/chat`, {
    method: 'POST',
    timeout: false,
    demo: isDemoSession(sessionId),
    headers: { 'Content-Type': 'application/json', ...getLLMHeaders() },
    body: JSON.stringify({
      session_id: sessionId,
      message,
      history: history.map(m => ({ role: m.role, content: m.content })),
    }),
  })
  await checkAIResponse(res)
  return res.json()
}

export async function sendChatStream(payload, signal) {
  const res = await authorizedFetch(`${BASE}/chat/stream`, {
    method: 'POST',
    timeout: false,
    demo: isDemoSession(payload.session_id),
    headers: { 'Content-Type': 'application/json', ...getLLMHeaders() },
    body: JSON.stringify({
      session_id: payload.session_id, message: payload.message, deep: payload.deep, lang: payload.lang,
      history: payload.history.map(m => ({ role: m.role, content: m.content })),
    }),
    signal,
  });

  await checkAIResponse(res)

  return res;
}

export async function transcribeVoice(audioBlob, lang, signal) {
  const res = await authorizedFetch(`${BASE}/voice/transcribe?lang=${encodeURIComponent(lang || 'en')}`, {
    method: 'POST',
    timeout: false,
    headers: { 'Content-Type': audioBlob.type || 'audio/wav', ...getLLMHeaders() },
    body: audioBlob,
    signal,
  })

  await checkAIResponse(res)

  return res.json()
}

export async function parseResume(file) {
  const res = await authorizedFetch(`${BASE}/parse-resume`, {
    method: 'POST',
    timeout: false,
    headers: {
      'Content-Type': file.type || 'application/octet-stream',
      'X-Filename': encodeURIComponent(file.name || 'resume'),
    },
    body: await file.arrayBuffer(),
  })
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

export async function getRecommendationHistory() {
  const res = await authorizedFetch(`${BASE}/recommendation/history`)
  if (!res.ok) throw new Error(`API error: ${res.status}`)
  return res.json()
}

// New vacancies of the week that fit the signed-in user's latest result.
export async function getWeeklySummary() {
  const res = await authorizedFetch(`${BASE}/account/weekly`)
  if (!res.ok) throw new Error(`API error: ${res.status}`)
  return res.json()
}

export async function clearRecommendationHistory() {
  const res = await authorizedFetch(`${BASE}/recommendation/history`, { method: 'DELETE' })
  if (!res.ok) throw new Error(`API error: ${res.status}`)
  return res.json()
}

export async function deleteRecommendationSession(sessionId) {
  const res = await authorizedFetch(`${BASE}/recommendation/history/${encodeURIComponent(sessionId)}`, { method: 'DELETE' })
  if (!res.ok) throw new Error(`API error: ${res.status}`)
  return res.json()
}

export async function getRecommendationState(sessionId) {
  const res = await authorizedFetch(`${BASE}/recommendation/${encodeURIComponent(sessionId)}/state`, { demo: isDemoSession(sessionId) })
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

// Moves a result calculated as a guest, with its progress and filters, into the account signed in since.
export async function claimGuestResult(sessionId) {
  const res = await publicFetch(`${BASE}/recommendation/${encodeURIComponent(sessionId)}/claim`, {
    method: 'POST',
    headers: { ...getGuestHeaders(), ...await getAuthHeaders() },
  })
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

export async function saveRoadmapProgress(sessionId, progress, { keepalive = false } = {}) {
  const res = await authorizedFetch(`${BASE}/recommendation/${encodeURIComponent(sessionId)}/progress`, {
    method: 'PUT',
    demo: isDemoSession(sessionId),
    keepalive, // the page may be closing
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(progress),
  })
  if (!res.ok) throw new Error(`API error: ${res.status}`)
  return res.json()
}

// The plan's missing skills as one path ordered by vacancies opened per hour of study.
export async function getLearningPath(profession, skills, lang = 'en', { country = 'KZ', signal } = {}) {
  const res = await publicFetch(`${BASE}/recommendation/learning-path`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ profession, skills, lang, country }),
    signal,
  })
  if (!res.ok) throw new Error(`API error: ${res.status}`)
  return res.json()
}

export async function getProgressImpact(profession, skills, doneSkills, { country = 'KZ', signal } = {}) {
  const res = await publicFetch(`${BASE}/recommendation/progress-impact`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ profession, skills, done_skills: doneSkills, country }),
    signal,
  })
  if (!res.ok) throw new Error(`API error: ${res.status}`)
  return res.json()
}

export async function saveCourseFilterPreferences(sessionId, filters, { keepalive = false } = {}) {
  const res = await authorizedFetch(`${BASE}/recommendation/${encodeURIComponent(sessionId)}/course-filters`, {
    method: 'PUT',
    demo: isDemoSession(sessionId),
    keepalive,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ filters }),
  })
  if (!res.ok) throw new Error(`API error: ${res.status}`)
  return res.json()
}

export async function filterCourses(skillsGaps, filters, lang = 'en') {
  const res = await authorizedFetch(`${BASE}/courses/filter`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      skills_gaps: skillsGaps,
      filters: filters,
      lang: lang,
    }),
  })
  if (!res.ok) {
    const text = await res.text()
    throw new Error(text || `API error: ${res.status}`)
  }
  return res.json()
}

export async function submitFeedback(payload) {
  const res = await authorizedFetch(`${BASE}/feedback`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
  })
  if (!res.ok) throw new Error('Feedback failed')
  return res.json()
}

export async function getPublicFeedback(type, offset = 0) {
  const res = await authorizedFetch(`${BASE}/api/feedback?type=${encodeURIComponent(type)}&offset=${offset}`)
  if (!res.ok) throw new Error('Feedback unavailable')
  return res.json()
}

export async function voteFeedback(id, voted) {
  const res = await authorizedFetch(`${BASE}/api/feedback/${encodeURIComponent(id)}/vote`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ voted }),
  })
  if (!res.ok) throw new Error('Vote unavailable')
  return res.json()
}

export async function getPublicRoadmap() {
  const res = await publicFetch(`${BASE}/api/roadmap`)
  if (!res.ok) throw new Error('Roadmap unavailable')
  return res.json()
}

export async function deleteAccount() {
  const res = await authorizedFetch(`${BASE}/account`, { method: 'DELETE' })
  if (!res.ok) throw new Error('Account deletion failed')
  return res.json()
}

export async function getTrialStatus() {
  const response = await authorizedFetch(`${BASE}/ai/preview`, { credentials: 'include' })
  await checkAIResponse(response)
  return response.json()
}

export async function sendTrialMessage(sessionId, history, message, lang) {
  const response = await authorizedFetch(`${BASE}/ai/preview`, {
    method: 'POST', timeout: false, credentials: 'include',
    headers: { 'Content-Type': 'application/json', ...(isDemoSession(sessionId) ? { ...getGuestHeaders(), 'X-Demo-Session': 'true' } : {}) },
    body: JSON.stringify({ session_id: sessionId, history: history.slice(-4).map(({ role, content }) => ({ role, content: content.slice(0, 1000) })), message, lang, consent: true }),
  })
  await checkAIResponse(response)
  return response.json()
}

export async function getVacancyMatches(profession, skills, country = 'KZ') {
  const res = await publicFetch(`${BASE}/vacancies/matches`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ profession, skills, ...(country !== 'KZ' ? { country } : {}) }),
  })
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

// Daily open vacancies for the whole market or one profession; days is 7 to 30.
// place 'country' or 'remote' and level 'junior' narrow it; leave them out for all vacancies.
export async function getMarket(profession, days = 30, { place, level, country } = {}) {
  const query = new URLSearchParams({ days: String(days) })
  if (country && country !== 'KZ') query.set('country', country)
  if (profession) query.set('profession', profession)
  if (place) query.set('place', place)
  if (level) query.set('level', level)
  const res = await publicFetch(`${BASE}/market/history?${query}`)
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

// The Telegram bot for the weekly digest: { username } or { username: null } while it is not configured.
export async function getTelegramBot() {
  const res = await publicFetch(`${BASE}/telegram/bot`)
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

// Monthly salaries stated in a profession's open postings: { open, with_salary, period, groups: [{ currency, count, median, p25, p75 }] }.
export async function getMarketJuniors(experience = '', country = 'KZ') {
  const params = new URLSearchParams(experience ? { experience } : {})
  if (country && country !== 'KZ') params.set('country', country)
  const query = params.toString() ? `?${params}` : ''
  const res = await publicFetch(`${BASE}/market/juniors${query}`)
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

export async function getMarketSalaries(profession, country = 'KZ') {
  const res = await publicFetch(`${BASE}/market/salaries?${new URLSearchParams({ profession, ...(country !== 'KZ' ? { country } : {}) })}`)
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

// Open postings counted on the market page, newest first: { total, offset, items }.
export async function getMarketVacancies({
  profession, skill, place, level, q, hasSalary, source, city, workFormat,
  eligibility, freshDays, exclude, minSalary, sort, newSince, onlyNew, country,
  offset = 0, limit = 20,
} = {}) {
  const query = new URLSearchParams({ offset: String(offset), limit: String(limit) })
  if (country && country !== 'KZ') query.set('country', country)
  if (profession) query.set('profession', profession)
  if (skill) query.set('skill', skill)
  if (place) query.set('place', place)
  if (level) query.set('level', level)
  if (q && q.trim()) query.set('q', q.trim())
  if (hasSalary) query.set('has_salary', 'true')
  if (source) query.set('source', source)
  if (city) query.set('city', city)
  if (workFormat) query.set('work_format', workFormat)
  if (eligibility) query.set('eligibility', eligibility)
  if (freshDays) query.set('fresh_days', String(freshDays))
  if (exclude && exclude.trim()) query.set('exclude', exclude.trim())
  if (minSalary) query.set('min_salary', String(minSalary))
  if (sort && sort !== 'newest') query.set('sort', sort)
  if (newSince) query.set('new_since', newSince)
  if (newSince && onlyNew) query.set('only_new', 'true')
  const res = await publicFetch(`${BASE}/market/vacancies?${query}`)
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

// Open market postings matched against a user's skills, with exact/one/almost bucket counts and filters.
export async function matchMarketVacancies({
  skills = [], profession, skill, place, level, q, hasSalary, source, city, workFormat,
  eligibility, freshDays, exclude, minSalary, sort, missingMax, newSince, onlyNew, country,
  bucket = 'all', offset = 0, limit = 20,
} = {}) {
  const body = {
    ...(country && country !== 'KZ' ? { country } : {}),
    skills,
    bucket,
    offset,
    limit,
    ...(profession ? { profession } : {}),
    ...(skill ? { skill } : {}),
    ...(place ? { place } : {}),
    ...(level ? { level } : {}),
    ...(q && q.trim() ? { q: q.trim() } : {}),
    ...(hasSalary ? { has_salary: true } : {}),
    ...(source ? { source } : {}),
    ...(city ? { city } : {}),
    ...(workFormat ? { work_format: workFormat } : {}),
    ...(eligibility ? { eligibility } : {}),
    ...(freshDays ? { fresh_days: Number(freshDays) } : {}),
    ...(exclude && exclude.trim() ? { exclude: exclude.trim() } : {}),
    ...(minSalary ? { min_salary: Number(minSalary) } : {}),
    ...(sort && sort !== 'newest' ? { sort } : {}),
    ...(missingMax !== null && missingMax !== undefined && missingMax !== '' ? { missing_max: Number(missingMax) } : {}),
    ...(newSince ? { new_since: newSince } : {}),
    ...(newSince && onlyNew ? { only_new: true } : {}),
  }
  const res = await publicFetch(`${BASE}/market/vacancies/match`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

export async function getMarketProfessions(country = 'KZ') {
  const res = await publicFetch(`${BASE}/market/professions${country && country !== 'KZ' ? `?country=${country}` : ''}`)
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

// One skill on the market: { open, share, professions, with, groups, levels, history }.
export async function getMarketSkill(skill, country = 'KZ') {
  const res = await publicFetch(`${BASE}/market/skill?${new URLSearchParams({ skill, ...(country !== 'KZ' ? { country } : {}) })}`)
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

export async function getSkillCourses(skill, lang) {
  const res = await publicFetch(`${BASE}/market/skill/courses?${new URLSearchParams({ skill, lang })}`)
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

export async function getMarketSkills(country = 'KZ') {
  const res = await publicFetch(`${BASE}/market/skills${country !== 'KZ' ? `?country=${country}` : ''}`)
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

export async function getMarketSalariesOverview(country = 'KZ') {
  const res = await publicFetch(`${BASE}/market/salaries/overview${country !== 'KZ' ? `?country=${country}` : ''}`)
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

export async function getMarketCities(country = 'KZ') {
  const res = await publicFetch(`${BASE}/market/cities${country !== 'KZ' ? `?country=${country}` : ''}`)
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

// One city: { open, share, formats, professions, skills, country_salary, groups, levels, history }. Its market follows from it.
export async function getMarketCity(city) {
  const res = await publicFetch(`${BASE}/market/city?${new URLSearchParams({ city })}`)
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

export async function getMarketCompanies({ profession, skill, place, level, city, workFormat, source, eligibility, country, limit = 30 } = {}) {
  const query = new URLSearchParams({ limit: String(limit) })
  if (skill) query.set('skill', skill)
  if (country && country !== 'KZ') query.set('country', country)
  if (profession) query.set('profession', profession)
  if (place) query.set('place', place)
  if (level) query.set('level', level)
  if (city) query.set('city', city)
  if (workFormat) query.set('work_format', workFormat)
  if (source) query.set('source', source)
  if (eligibility) query.set('eligibility', eligibility)
  const res = await publicFetch(`${BASE}/market/companies?${query}`)
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

export async function getMarketSkillsHistory({ profession, days = 30, place, level, skills, country, limit = 15 } = {}) {
  const query = new URLSearchParams({ days: String(days), limit: String(limit) })
  if (country && country !== 'KZ') query.set('country', country)
  if (profession) query.set('profession', profession)
  if (place) query.set('place', place)
  if (level) query.set('level', level)
  if (skills && skills.length) query.set('skills', skills.join(','))
  const res = await publicFetch(`${BASE}/market/skills/history?${query}`)
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

// A learning plan: topics, free materials and practice tasks with their expected results (never the solutions).
export async function getLearningPlan(skill, lang) {
  const res = await publicFetch(`${BASE}/learning-plans/${encodeURIComponent(skill)}?lang=${lang}`)
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

// Reference solution for one practice task, fetched only when the learner asks after an attempt.
export async function getLearningTaskSolution(skill, taskId) {
  const res = await publicFetch(`${BASE}/learning-plans/${encodeURIComponent(skill)}/tasks/${encodeURIComponent(taskId)}/solution`)
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

// One anonymous usage event; see utils/usage.js.
export async function sendUsageEvent(event) {
  await fetch(`${BASE}/events`, {
    method: 'POST', keepalive: true,
    headers: { 'Content-Type': 'application/json', ...await getAuthHeaders() },
    body: JSON.stringify(event),
  })
}

// Sign-in of the CareerFlow CLI on another device, and the devices signed in that way.
export async function cliAuthRequest(path, options = {}) {
  const res = await authorizedFetch(`${BASE}/cli/auth${path}`, {
    ...options,
    headers: { ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...options.headers },
  })
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

// Application tracker (signed-in users only).
async function applicationsRequest(path = '', options = {}) {
  const res = await authorizedFetch(`${BASE}/applications${path}`, {
    ...options,
    headers: { ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...options.headers },
  })
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.json()
}

export const getApplications = () => applicationsRequest()
export const addApplication = entry => applicationsRequest('', { method: 'POST', body: JSON.stringify(entry) })
export const updateApplication = (id, changes, { keepalive = false } = {}) => applicationsRequest(`/${encodeURIComponent(id)}`, { method: 'PATCH', keepalive, body: JSON.stringify(changes) })
export const importVacancy = url => applicationsRequest('/import', { method: 'POST', body: JSON.stringify({ url }) })
export const deleteApplication = id => applicationsRequest(`/${encodeURIComponent(id)}`, { method: 'DELETE' })

// A Telegram chat linked to the account, for reminders about applications.
async function telegramLinkRequest(method = 'GET') {
  const res = await authorizedFetch(`${BASE}/telegram/link`, { method })
  if (!res.ok) throw Object.assign(new Error(`API error: ${res.status}`), { status: res.status })
  return res.status === 204 ? null : res.json()
}
export const getTelegramLink = () => telegramLinkRequest()
export const startTelegramLink = () => telegramLinkRequest('POST')
export const deleteTelegramLink = () => telegramLinkRequest('DELETE')

// Saved market vacancy searches (signed-in users only).
async function savedSearchesRequest(path = '', options = {}) {
  const res = await authorizedFetch(`${BASE}/account/searches${path}`, {
    ...options,
    headers: { ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...options.headers },
  })
  if (!res.ok) {
    let detail = ''
    try { detail = (await res.json()).detail || '' } catch {}
    throw Object.assign(new Error(detail || `API error: ${res.status}`), { status: res.status, detail })
  }
  return res.json()
}

export const getSavedSearches = () => savedSearchesRequest()
export const createSavedSearch = payload => savedSearchesRequest('', { method: 'POST', body: JSON.stringify(payload) })
export const updateSavedSearch = (id, changes) => savedSearchesRequest(`/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(changes) })
export const deleteSavedSearch = id => savedSearchesRequest(`/${encodeURIComponent(id)}`, { method: 'DELETE' })
export const markSavedSearchSeen = id => savedSearchesRequest(`/${encodeURIComponent(id)}/seen`, { method: 'POST' })
