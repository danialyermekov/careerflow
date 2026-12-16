// Anonymous usage events for the product funnel (backend/application/usage.py lists the accepted names).
// Fire and forget: analytics never delays or breaks the page.
import { sendUsageEvent } from './api'

const DETAIL = /^[A-Za-z0-9 ._:/+#-]{1,100}$/

export function track(name, page, detail) {
  if (process.env.NODE_ENV === 'test') return
  const event = { name, ...(page ? { page } : {}), ...(detail && DETAIL.test(detail) ? { detail } : {}) }
  sendUsageEvent(event).catch(() => {})
}

// The page name the backend groups views by (application/usage.py PAGES).
export function pageName(page) {
  if (page === 'hero') return 'landing'
  return ['form', 'results', 'account', 'login', 'market', 'learn', 'feedback', 'about'].includes(page) ? page : 'other'
}
