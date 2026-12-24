// The profile being filled in, kept in this tab: Back from a result or a refresh returns to it, not to an empty form.
const KEY = 'careerflow-profile-draft'

export function rememberDraft({ skills = [], country }) {
  try {
    if (skills.length) sessionStorage.setItem(KEY, JSON.stringify({ skills, country }))
    else sessionStorage.removeItem(KEY)
  } catch { /* without storage the form starts empty, as before */ }
}

export function readDraft() {
  try {
    const saved = JSON.parse(sessionStorage.getItem(KEY) || 'null')
    return Array.isArray(saved?.skills) ? { skills: saved.skills.filter(skill => typeof skill === 'string'), country: saved.country } : null
  } catch { return null }
}

export function forgetDraft() {
  try { sessionStorage.removeItem(KEY) } catch { /* nothing kept */ }
}
