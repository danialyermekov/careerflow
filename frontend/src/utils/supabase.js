import { AuthClient } from '@supabase/auth-js'
import { takeReturn } from './authReturn'

const url = import.meta.env.REACT_APP_SUPABASE_URL
const key = import.meta.env.REACT_APP_SUPABASE_PUBLISHABLE_KEY
export const authStorage = {
  getItem: key => localStorage.getItem(key),
  removeItem: key => localStorage.removeItem(key),
  setItem: (key, value) => {
    let stored = value
    try {
      const session = JSON.parse(value)
      if (session && typeof session === 'object') {
        delete session.provider_token
        delete session.provider_refresh_token
        stored = JSON.stringify(session)
      }
    } catch { /* PKCE verifier values may be plain strings. */ }
    localStorage.setItem(key, stored)
  },
}
// Signing in is all the site asks of Supabase, so it loads that part of its client and not the database, storage and
// realtime ones. The storage key is the one supabase-js uses: another name would sign everyone out.
export const supabase = url && key ? {
  auth: new AuthClient({
    url: new URL('auth/v1', url.endsWith('/') ? url : `${url}/`).href,
    headers: { Authorization: `Bearer ${key}`, apikey: key },
    storageKey: `sb-${new URL(url).hostname.split('.')[0]}-auth-token`,
    flowType: 'pkce', persistSession: true, autoRefreshToken: true, detectSessionInUrl: false, storage: authStorage,
  }),
} : null

export function getTrustedOrigin(origin = (typeof window !== 'undefined' ? window.location.origin : '')) {
  if (!origin) return 'https://careerflow.live'
  try {
    const parsed = new URL(origin)
    const hostname = parsed.hostname
    if (
      (parsed.protocol === 'http:' || parsed.protocol === 'https:') &&
      (hostname === 'localhost' || hostname === '127.0.0.1')
    ) {
      return parsed.origin
    }
    if (parsed.protocol === 'https:' && (hostname === 'careerflow.live' || hostname === 'www.careerflow.live')) {
      return parsed.origin
    }
  } catch {}
  return 'https://careerflow.live'
}

export function getOAuthRedirectUrl(origin) {
  return `${getTrustedOrigin(origin)}/auth/callback`
}

let guestToken
export async function getAuthHeaders() {
  if (supabase) {
    const { data, error } = await supabase.auth.getSession()
    if (error) throw new Error('Authentication unavailable')
    if (data.session) return { Authorization: `Bearer ${data.session.access_token}` }
  }
  return getGuestHeaders()
}

export function getGuestHeaders() {
  if (!guestToken) {
    guestToken = sessionStorage.getItem('careerflow-guest-token')
    if (!guestToken) {
      guestToken = Array.from(crypto.getRandomValues(new Uint8Array(32)), n => n.toString(16).padStart(2, '0')).join('')
      sessionStorage.setItem('careerflow-guest-token', guestToken)
    }
  }
  return { 'X-Guest-Token': guestToken, ...visitorHeader() }
}

// A random code for usage counts only, so one browser counts as one visitor across tabs; renewed every 30 days.
const VISITOR_KEY = 'careerflow-visitor'
const VISITOR_DAYS = 30
function visitorHeader() {
  try {
    const now = Date.now()
    let stored = JSON.parse(localStorage.getItem(VISITOR_KEY) || 'null')
    if (!stored || typeof stored.id !== 'string' || !(now - stored.created < VISITOR_DAYS * 864e5)) {
      stored = { id: Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, '0')).join(''), created: now }
      localStorage.setItem(VISITOR_KEY, JSON.stringify(stored))
    }
    return { 'X-Visitor': stored.id }
  } catch { return {} }
}

export function clearPrivateBrowserState({ guest = true } = {}) {
  for (const storage of [localStorage, sessionStorage]) {
    for (const key of Object.keys(storage)) {
      if (key.startsWith('career-result:') || key.startsWith('career-recommendation-') || (guest && (key === 'careerflow-guest-token' || key === 'careerflow-last-result' || key === 'careerflow-profile-skills' || key === 'careerflow-market-skills' || key === 'careerflow-profile-draft' || key === VISITOR_KEY))) storage.removeItem(key)
    }
  }
  if (guest) {
    guestToken = null
    if (typeof window !== 'undefined') window.dispatchEvent(new Event('careerflow:last-result'))
  }
}

let callbackPromise
export function completeOAuthCallback() {
  const pathname = (typeof window !== 'undefined' ? window.location.pathname : '').replace(/\/+$/, '') || '/'
  if (pathname !== '/' && pathname !== '/auth/callback') {
    return Promise.resolve(null)
  }
  const params = new URLSearchParams(typeof window !== 'undefined' ? window.location.search : '')
  if (!params.has('code') && !params.has('error')) {
    if (pathname === '/auth/callback') {
      window.history.replaceState({}, '', '/#login')
    }
    return Promise.resolve(null)
  }
  if (!callbackPromise) {
    callbackPromise = (async () => {
      try {
        if (params.has('error') || !supabase) throw new Error('OAuth failed')
        const flowId = params.get('sb_flow_id')
        const { data, error } = await supabase.auth.exchangeCodeForSession(params.get('code'), flowId ? { flowId } : undefined)
        if (error) throw error
        return data.session
      } finally {
        window.history.replaceState({}, '', takeReturn())
        if (typeof window !== 'undefined') {
          window.dispatchEvent(new PopStateEvent('popstate'))
        }
      }
    })()
  }
  return callbackPromise
}
