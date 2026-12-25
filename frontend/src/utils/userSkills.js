import { getRecommendationHistory, getRecommendationState } from './api'
import { readGuestProfile } from './guestResults'
import { readLastResult } from './lastResult'
import { isDemoSession } from './demoProfile'

const MARKET_SKILLS_KEY = 'careerflow-market-skills'
const PROFILE_SKILLS_KEY = 'careerflow-profile-skills'

function normalizeList(list) {
  if (!Array.isArray(list)) return []
  const seen = new Set()
  const out = []
  for (const raw of list) {
    const value = String(raw || '').trim()
    if (!value) continue
    const key = value.toLowerCase()
    if (seen.has(key)) continue
    seen.add(key)
    out.push(value)
  }
  return out
}

export function rememberProfileSkills(skills) {
  if (typeof window === 'undefined') return
  const clean = normalizeList(skills)
  try {
    if (clean.length) sessionStorage.setItem(PROFILE_SKILLS_KEY, JSON.stringify(clean))
    else sessionStorage.removeItem(PROFILE_SKILLS_KEY)
  } catch {}
}

export function readProfileSkillsCache() {
  if (typeof window === 'undefined') return []
  try {
    return normalizeList(JSON.parse(sessionStorage.getItem(PROFILE_SKILLS_KEY) || '[]'))
  } catch { return [] }
}

// Saved custom skills for /market filtering (null means the user has not set or cleared a manual override).
export function readMarketSkillsOverride() {
  if (typeof window === 'undefined') return null
  try {
    const raw = localStorage.getItem(MARKET_SKILLS_KEY)
    if (raw == null) return null
    return normalizeList(JSON.parse(raw))
  } catch { return null }
}

export function writeMarketSkillsOverride(skills) {
  if (typeof window === 'undefined') return
  try {
    localStorage.setItem(MARKET_SKILLS_KEY, JSON.stringify(normalizeList(skills)))
  } catch {}
}

export function clearMarketSkillsOverride() {
  if (typeof window === 'undefined') return
  try { localStorage.removeItem(MARKET_SKILLS_KEY) } catch {}
}

// Resolves the user's profile skills from session cache, guest result, or signed-in history.
export async function loadProfileSkills(user) {
  const cached = readProfileSkillsCache()
  if (cached.length) return cached

  const lastResult = readLastResult()
  const lastId = lastResult && !isDemoSession(lastResult) ? lastResult : null
  if (lastId) {
    const guest = readGuestProfile(lastId)
    const guestSkills = normalizeList(guest?.profile?.skills)
    if (guestSkills.length) {
      rememberProfileSkills(guestSkills)
      return guestSkills
    }
  }

  if (user?.id && typeof getRecommendationHistory === 'function') {
    try {
      const data = await getRecommendationHistory()
      const latest = data?.items?.[0]?.results?._formData?.skills
      const skills = normalizeList(latest)
      if (skills.length) {
        rememberProfileSkills(skills)
        return skills
      }
    } catch {}
  }

  if (lastId && typeof getRecommendationState === 'function') {
    try {
      const state = await getRecommendationState(lastId)
      const skills = normalizeList(state?.results?._formData?.skills)
      if (skills.length) {
        rememberProfileSkills(skills)
        return skills
      }
    } catch {}
  }

  return []
}
