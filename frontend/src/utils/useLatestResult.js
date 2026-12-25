import { useEffect, useState } from 'react'
import { useAuth } from '../context/AuthContext'
import { getRecommendationHistory } from './api'
import { HISTORY_CLEARED_EVENT, LAST_RESULT_EVENT, readLastResult } from './lastResult'

// The bar and the sidebar ask at the same time: one request serves both.
const asked = new Map()
const newestSaved = userId => {
  if (!asked.has(userId)) {
    asked.set(userId, Promise.resolve(getRecommendationHistory())
      .then(data => data?.items?.[0]?.results?.session_id || null)
      .finally(() => asked.delete(userId)))
  }
  return asked.get(userId)
}

// The result "My results" leads to: the one of this tab, else the newest one of the account.
export function useLatestResult(openResultId = null) {
  const { user, loading } = useAuth()
  const [sessionResultId, setSessionResultId] = useState(() => readLastResult())
  const [historyResultId, setHistoryResultId] = useState(null)

  useEffect(() => {
    const sync = () => setSessionResultId(readLastResult())
    sync()
    const events = [LAST_RESULT_EVENT, 'hashchange', 'popstate']
    events.forEach(name => window.addEventListener(name, sync))
    return () => events.forEach(name => window.removeEventListener(name, sync))
  }, [])

  useEffect(() => {
    if (!user?.id || loading) {
      setHistoryResultId(null)
      return undefined
    }
    let active = true
    const clear = () => { active = false; setHistoryResultId(null) }
    window.addEventListener(HISTORY_CLEARED_EVENT, clear)
    newestSaved(user.id)
      .then(latest => { if (active) setHistoryResultId(latest) })
      .catch(() => { if (active) setHistoryResultId(null) })
    return () => {
      active = false
      window.removeEventListener(HISTORY_CLEARED_EVENT, clear)
    }
  }, [user?.id, loading])

  return openResultId || sessionResultId || (user ? historyResultId : null)
}
