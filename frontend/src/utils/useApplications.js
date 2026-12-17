import { useEffect, useSyncExternalStore } from 'react'
import { addApplication, deleteApplication, getApplications, updateApplication } from './api'

// One shared copy of the signed-in user's applications, so a vacancy card knows it was already tracked and the
// tracker page sees what a card added without loading twice.
const EMPTY = { status: 'idle', items: [], summary: null, user: null }
let state = EMPTY
const listeners = new Set()
const emit = next => { state = next; listeners.forEach(listener => listener()) }

export function loadApplications(userId, { force = false } = {}) {
  if (!userId) { if (state !== EMPTY) emit(EMPTY); return Promise.resolve() }
  if (!force && state.user === userId && state.status !== 'error') return Promise.resolve()
  emit({ ...state, status: 'loading', user: userId, items: state.user === userId ? state.items : [] })
  return Promise.resolve().then(getApplications)
    .then(data => state.user === userId && emit({ status: 'ready', items: data.items, summary: data.summary, user: userId }))
    .catch(() => state.user === userId && emit({ ...state, status: 'error' }))
}

// The summary is computed by the server; the list itself is already up to date after each change.
const refreshSummary = () => {
  const user = state.user
  return user && Promise.resolve().then(getApplications).then(data => state.user === user && emit({ ...state, summary: data.summary })).catch(() => {})
}

export async function trackApplication(entry) {
  const item = await addApplication(entry)
  emit({ ...state, items: [item, ...state.items.filter(existing => existing.id !== item.id)] })
  refreshSummary()
  return item
}

export async function changeApplication(id, changes) {
  const item = await updateApplication(id, changes)
  emit({ ...state, items: state.items.map(existing => existing.id === id ? item : existing) })
  refreshSummary()
  return item
}

export async function removeApplication(id) {
  await deleteApplication(id)
  emit({ ...state, items: state.items.filter(existing => existing.id !== id) })
  refreshSummary()
}

export function resetApplications() { emit(EMPTY) }

export function useApplications(userId) {
  const snapshot = useSyncExternalStore(listener => { listeners.add(listener); return () => listeners.delete(listener) }, () => state)
  useEffect(() => { loadApplications(userId) }, [userId])
  return snapshot.user === (userId || null) ? snapshot : { ...EMPTY, status: userId ? 'loading' : 'idle' }
}
