// Where to come back to after signing in: the page the visitor left for the login form, with its filters.
const KEY = 'careerflow-auth-return'
const FALLBACK = '/#account'

// The page as it is now, or nothing on the login and account pages, which are not a place to come back to.
export function rememberReturn(destination) {
  const { pathname, search, hash } = window.location
  if (!destination && ['#login', '#account'].includes(hash)) return
  const here = pathname === '/' && hash ? hash : `${pathname}${search}${hash}`
  try { sessionStorage.setItem(KEY, destination || here) } catch { /* the account page opens instead */ }
}

export function ensureReturn() {
  try {
    if (sessionStorage.getItem(KEY)) return
    const { hash } = window.location
    if (['#login', '#account'].includes(hash)) sessionStorage.setItem(KEY, '#account')
    else rememberReturn()
  } catch { /* storage unavailable */ }
}

// A page of this site only: an address that names another host, in any spelling, becomes the account page.
export function safeReturn(intended) {
  const value = String(intended || '')
  if (value.startsWith('#')) return /^#(profile|account|applications|results\/[a-zA-Z0-9-]+)$/.test(value) ? `/${value}` : FALLBACK
  if (!/^\/(?![/\\])/.test(value)) return FALLBACK
  let url
  try { url = new URL(value, window.location.origin) } catch { return FALLBACK }
  if (url.origin !== window.location.origin || url.pathname.startsWith('//') || url.pathname.startsWith('/auth/')) return FALLBACK
  const hash = url.hash === '#login' ? '' : url.hash
  // From the home page people sign in to see their account, not the home page again.
  if (/^\/(?:ru|kk)?\/?$/.test(url.pathname) && !hash) return FALLBACK
  return `${url.pathname}${url.search}${hash}`
}

export function takeReturn() {
  let intended = null
  try {
    intended = sessionStorage.getItem(KEY)
    sessionStorage.removeItem(KEY)
  } catch { /* storage unavailable */ }
  return safeReturn(intended || '#account')
}

// The CLI's sign-in page waits for the visitor to log in (pages/CliLogin.jsx).
export const CLI_RETURN_KEY = 'careerflow-cli-return'
export const CLI_RETURN_TTL_MS = 10 * 60 * 1000
const CLI_RETURN_PATTERN = /^\/cli(\?code=[A-Za-z0-9-]+)?$/

export function rememberCliReturn(target) {
  if (!CLI_RETURN_PATTERN.test(String(target || ''))) return
  try {
    sessionStorage.setItem(CLI_RETURN_KEY, JSON.stringify({ target, at: Date.now() }))
  } catch { /* storage unavailable */ }
}

export function takeCliReturn(now = Date.now()) {
  try {
    const raw = sessionStorage.getItem(CLI_RETURN_KEY)
    if (!raw) return null
    sessionStorage.removeItem(CLI_RETURN_KEY)
    if (raw.startsWith('{')) {
      const parsed = JSON.parse(raw)
      if (!parsed || typeof parsed.target !== 'string' || typeof parsed.at !== 'number') return null
      if (now - parsed.at > CLI_RETURN_TTL_MS || now < parsed.at) return null
      return CLI_RETURN_PATTERN.test(parsed.target) ? parsed.target : null
    }
    return null
  } catch { return null }
}
