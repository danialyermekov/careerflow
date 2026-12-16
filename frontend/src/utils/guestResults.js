// A guest result lives only in the server's memory and is lost on a restart. The profile behind it is kept in
// this tab (like the guest token) so the result can be calculated again instead of showing a dead link.
const key = id => `careerflow-guest-profile:${id}`

export function rememberGuestProfile(sessionId, profile, demo) {
  try { sessionStorage.setItem(key(sessionId), JSON.stringify({ profile, demo: !!demo })) } catch {}
}

export function readGuestProfile(sessionId) {
  try {
    const saved = JSON.parse(sessionStorage.getItem(key(sessionId)) || 'null')
    return saved && typeof saved.profile === 'object' ? saved : null
  } catch { return null }
}

export function forgetGuestProfile(sessionId) {
  try { sessionStorage.removeItem(key(sessionId)) } catch {}
}
