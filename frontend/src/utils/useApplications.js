import { useEffect, useSyncExternalStore } from 'react'
import { addApplication, deleteApplication, getApplications, updateApplication } from './api'

// One shared copy of the signed-in user's applications, so a vacancy card knows it was already tracked and the
// tracker page sees what a card added without loading twice.
const EMPTY = { status: 'idle', items: [], summary: null, user: null }
let state = EMPTY
const listeners = new Set()
let changes = 0 // made here; a list asked for before one of them does not know it
const emit = next => { state = next; listeners.forEach(listener => listener()) }

export function loadApplications(userId, { force = false } = {}) {
  if (!userId) { if (state !== EMPTY) emit(EMPTY); return Promise.resolve() }
  if (!force && state.user === userId && state.status !== 'error') return Promise.resolve()
  // A list already shown stays as it is while it is refreshed.
  if (state.user !== userId || !state.items.length) emit({ ...state, status: 'loading', user: userId, items: [] })
  const before = changes
  return Promise.resolve().then(getApplications)
    .then(data => state.user !== userId ? undefined : changes !== before ? loadApplications(userId, { force: true }) : emit({ status: 'ready', items: data.items, summary: data.summary, user: userId }))
    .catch(() => state.user === userId && emit({ ...state, status: 'error' }))
}

// The server sends the new summary with the answer to each change; without it the previous one stays.
const applyChange = (items, summary) => { changes += 1; emit({ ...state, items, summary: summary || state.summary }) }

export async function trackApplication(entry) {
  const { summary, ...item } = await addApplication(entry)
  applyChange([item, ...state.items.filter(existing => existing.id !== item.id)], summary)
  return item
}

export async function changeApplication(id, changes, options) {
  const { summary, ...item } = await updateApplication(id, changes, ...options ? [options] : [])
  applyChange(state.items.map(existing => existing.id === id ? item : existing), summary)
  return item
}

export async function removeApplication(id) {
  // Not found: it was deleted in another tab or on another device, which is what was asked for.
  const { summary } = await deleteApplication(id).catch(error => { if (error?.status === 404) return {}; throw error })
  applyChange(state.items.filter(existing => existing.id !== id), summary)
}

export function resetApplications() { emit(EMPTY) }

export function useApplications(userId, { refresh = false } = {}) {
  const snapshot = useSyncExternalStore(listener => { listeners.add(listener); return () => listeners.delete(listener) }, () => state, () => EMPTY)
  useEffect(() => { loadApplications(userId) }, [userId])
  // Changes made in another tab or on the phone are here when the person comes back.
  useEffect(() => {
    if (!userId || !refresh) return undefined
    const onFocus = () => { loadApplications(userId, { force: true }) }
    window.addEventListener('focus', onFocus)
    return () => window.removeEventListener('focus', onFocus)
  }, [userId, refresh])
  return snapshot.user === (userId || null) ? snapshot : { ...EMPTY, status: userId ? 'loading' : 'idle' }
}
