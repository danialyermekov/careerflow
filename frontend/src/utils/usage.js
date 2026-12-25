// Anonymous usage events for the product funnel (backend/application/usage.py lists the accepted names).
// Fire and forget: analytics never delays or breaks the page.
import { sendUsageEvent } from './api'

const DETAIL = /^[A-Za-z0-9 ._:/+#-]{1,100}$/
const LOCAL_HOSTS = new Set(['localhost', '127.0.0.1', '[::1]'])

export function track(name, page, detail) {
  if (import.meta.env.MODE === 'test') return
  if (typeof window !== 'undefined' && LOCAL_HOSTS.has(window.location.hostname)) return
  const event = { name, ...(page ? { page } : {}), ...(detail && DETAIL.test(detail) ? { detail } : {}) }
  sendUsageEvent(event).catch(() => {})
}

// The page name the backend groups views by (application/usage.py PAGES).
export function pageName(page) {
  if (page === 'hero') return 'landing'
  if (page === 'learn/python') return 'learn'
  if (page.startsWith('professions')) return 'professions'
  if (page.startsWith('skills')) return 'skills'
  if (page.startsWith('cities')) return 'cities'
  if (page === 'salaries' || page === 'tools') return page
  return ['form', 'results', 'account', 'login', 'market', 'juniors', 'learn', 'feedback', 'about', 'applications'].includes(page) ? page : 'other'
}
