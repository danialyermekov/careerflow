// A guest result lives only in the server's memory and is lost on a restart. The profile and marked
// roadmap progress behind it are kept in this tab (like the guest token) so the result and checked skills
// can be restored instead of showing a dead link or losing progress.
const key = id => `careerflow-guest-profile:${id}`

export function rememberGuestProfile(sessionId, profile, demo, progress) {
  if (!sessionId) return
  try {
    const existing = readGuestProfile(sessionId)
    const nextProgress = progress !== undefined ? progress : existing?.progress
    const payload = { profile, demo: !!demo, ...(nextProgress ? { progress: nextProgress } : {}) }
    sessionStorage.setItem(key(sessionId), JSON.stringify(payload))
  } catch {}
}

export function rememberGuestProgress(sessionId, progress) {
  if (!sessionId || !progress || typeof progress !== 'object') return
  try {
    const existing = readGuestProfile(sessionId)
    if (!existing) return
    sessionStorage.setItem(key(sessionId), JSON.stringify({ ...existing, progress }))
  } catch {}
}

export function readGuestProfile(sessionId) {
  if (!sessionId) return null
  try {
    const saved = JSON.parse(sessionStorage.getItem(key(sessionId)) || 'null')
    return saved && typeof saved.profile === 'object' ? saved : null
  } catch { return null }
}

export function forgetGuestProfile(sessionId) {
  if (!sessionId) return
  try { sessionStorage.removeItem(key(sessionId)) } catch {}
}
