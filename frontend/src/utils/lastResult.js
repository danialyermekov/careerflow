export const LAST_RESULT_KEY = 'careerflow-last-result'
export const LAST_RESULT_EVENT = 'careerflow:last-result'
export const HISTORY_CLEARED_EVENT = 'careerflow:history-cleared'

const SESSION_PATTERN = /^[a-zA-Z0-9-]+$/

export function readLastResult() {
  if (typeof window === 'undefined') return null
  try {
    const value = sessionStorage.getItem(LAST_RESULT_KEY)
    return value && SESSION_PATTERN.test(value) ? value : null
  } catch {
    return null
  }
}

export function rememberLastResult(sessionId) {
  if (typeof window === 'undefined' || !sessionId || !SESSION_PATTERN.test(sessionId)) return
  try {
    sessionStorage.setItem(LAST_RESULT_KEY, sessionId)
    window.dispatchEvent(new Event(LAST_RESULT_EVENT))
  } catch {}
}

export function clearLastResult() {
  if (typeof window === 'undefined') return
  try {
    sessionStorage.removeItem(LAST_RESULT_KEY)
    window.dispatchEvent(new Event(LAST_RESULT_EVENT))
  } catch {}
}

export function notifyHistoryCleared() {
  if (typeof window === 'undefined') return
  try {
    window.dispatchEvent(new Event(HISTORY_CLEARED_EVENT))
  } catch {}
}
