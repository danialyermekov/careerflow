// The profession chosen in the form as the aim of a result, kept in this tab: the server ranks by skills only and does
// not store it. The result says where the target stands, or why it is not there.
const key = id => `careerflow-target:${id}`

export function rememberTarget(sessionId, target) {
  if (!sessionId || !target) return
  try { sessionStorage.setItem(key(sessionId), target) } catch { /* the result then says nothing about the target */ }
}

export function readTarget(sessionId) {
  try { return (sessionId && sessionStorage.getItem(key(sessionId))) || '' } catch { return '' }
}
