import { useEffect, useState } from 'react'
import { getLearningPath, getMarket, getMarketCities, getMarketCity, getMarketCompanies, getMarketJuniors, getMarketProfessions, getMarketSalaries, getMarketSalariesOverview, getMarketSkill, getMarketSkills, getMarketSkillsHistory, getSkillCourses, getVacancyMatches } from './api'

// Loads data for one profession; returns { status: 'loading' | 'done' | 'error', data, retry }.
function useLoad(load, key, valid) {
  const [attempt, setAttempt] = useState(0)
  const [loaded, setState] = useState({ status: 'loading' })
  useEffect(() => {
    if (key == null) return undefined
    let active = true
    setState({ status: 'loading' })
    Promise.resolve(load())
      .then(data => {
        if (!active) return
        if (!valid(data)) throw new Error('Unexpected response')
        setState({ status: 'done', data, key })
      })
      .catch(() => active && setState({ status: 'error', key }))
    return () => { active = false }
  }, [key, attempt]) // load and valid change with key
  // An answer to another question is not shown under this one, not even until the effect above runs.
  const state = key == null ? { status: 'idle' } : loaded.key === key ? loaded : { status: 'loading' }
  return { status: state.status, data: state.data, retry: () => setAttempt(n => n + 1) }
}

// Vacancies of a profession matched against the user's skills. Pass profession null to skip loading.
export function useVacancyMatches(profession, skills, country = 'KZ') {
  const skillKey = (skills || []).join('\u0000')
  const list = skillKey ? skillKey.split('\u0000') : []
  return useLoad(() => (country === 'KZ' ? getVacancyMatches(profession, list) : getVacancyMatches(profession, list, country)),
    profession == null ? null : `${profession}\u0001${skillKey}\u0001${country}`,
    data => !!data && Array.isArray(data.ready) && Array.isArray(data.almost))
}

// Whether a plan can be made for someone without skills: too few vacancies give no steps. Pass profession null to skip loading.
export function usePlanFromZero(profession, lang, country = 'KZ') {
  return useLoad(() => getLearningPath(profession, [], lang, { country }), profession == null ? null : `${profession}\u0001${lang}\u0001${country}`,
    data => !!data && Array.isArray(data.steps))
}

// Daily history of open vacancies for a profession, or the whole market when profession is ''.
export function useMarket(profession, days = 30, { place = '', level = '', country = 'KZ' } = {}) {
  return useLoad(() => getMarket(profession || null, days, { place, level, ...(country !== 'KZ' ? { country } : {}) }),
    profession == null ? null : `${profession}\u0001${days}\u0001${place}\u0001${level}\u0001${country}`,
    data => !!data && Array.isArray(data.series))
}

// Salaries stated in a profession's open postings. Pass profession null to skip loading.
export function useMarketSalaries(profession, country = 'KZ') {
  return useLoad(() => (country === 'KZ' ? getMarketSalaries(profession) : getMarketSalaries(profession, country)), profession == null ? null : `${profession}\u0001${country}`,
    data => !!data && Array.isArray(data.groups))
}

// The entry-level view of the market (backend application/junior_market.py).
export function useJuniorMarket(experience = '', country = 'KZ') {
  return useLoad(() => (country === 'KZ' ? getMarketJuniors(experience) : getMarketJuniors(experience, country)), `juniors\u0001${experience}\u0001${country}`,
    data => !!data && Array.isArray(data.professions) && Array.isArray(data.skills) && !!data.salary)
}

// Per-profession summary for /professions (open count, median salary, junior share, top 3 skills).
// `languages` in it holds the same for the languages with enough vacancies. Pass country null to skip loading.
export function useMarketProfessions(country = 'KZ') {
  return useLoad(() => (country === 'KZ' ? getMarketProfessions() : getMarketProfessions(country)), country == null ? null : `market-professions\u0001${country}`,
    data => !!data && Array.isArray(data.items))
}

// The skills with pages and how many vacancies ask for each.
export function useMarketSkills(country = 'KZ') {
  return useLoad(() => getMarketSkills(country), `market-skills\u0001${country}`, data => !!data && Array.isArray(data.items))
}

// One skill's page. Pass skill null to skip loading.
export function useMarketSkill(skill, country = 'KZ') {
  return useLoad(() => getMarketSkill(skill, country), skill == null ? null : `market-skill\u0001${skill}\u0001${country}`,
    data => !!data && Array.isArray(data.professions) && Array.isArray(data.with) && Array.isArray(data.groups))
}

// Free courses for one skill in the reader's language: { title, platform, language, level, hours, access, url }.
export function useSkillCourses(skill, lang) {
  return useLoad(() => getSkillCourses(skill, lang), skill == null ? null : `skill-courses\u0001${skill}\u0001${lang}`, data => !!data && Array.isArray(data.items))
}

// Salaries of professions, levels, skills and cities side by side: { currency, salary, levels, professions, skills, cities }.
export function useMarketSalariesOverview(country = 'KZ') {
  return useLoad(() => getMarketSalariesOverview(country), `market-salaries\u0001${country}`, data => !!data && Array.isArray(data.professions) && !!data.levels)
}

// The cities with pages and how many of the country's vacancies are in each.
export function useMarketCities(country = 'KZ') {
  return useLoad(() => getMarketCities(country), `market-cities\u0001${country}`, data => !!data && Array.isArray(data.items))
}

// One city's page. Pass city null to skip loading.
export function useMarketCity(city) {
  return useLoad(() => getMarketCity(city), city == null ? null : `market-city\u0001${city}`,
    data => !!data && Array.isArray(data.professions) && Array.isArray(data.skills) && Array.isArray(data.groups))
}

// Top hiring companies for /market, /professions/<slug>, /skills/<slug> and /cities/<slug>.
export function useMarketCompanies(profession, { skill = '', city = '', place = '', level = '', country = 'KZ' } = {}, limit = 30) {
  return useLoad(() => getMarketCompanies({ profession: profession || undefined, ...(skill ? { skill } : {}), ...(city ? { city } : {}), place: place || undefined, level: level || undefined, limit, ...(country !== 'KZ' ? { country } : {}) }),
    `companies\u0001${profession || ''}\u0001${skill}\u0001${city}\u0001${place}\u0001${level}\u0001${limit}\u0001${country}`,
    data => !!data && Array.isArray(data.items))
}

// Daily skill shares history for sparklines and multi-skill trend chart.
export function useMarketSkillsHistory(profession, days = 30, { place = '', level = '', country = 'KZ' } = {}, limit = 15) {
  return useLoad(() => getMarketSkillsHistory({ profession: profession || undefined, days, place: place || undefined, level: level || undefined, limit, ...(country !== 'KZ' ? { country } : {}) }),
    `skills-history\u0001${profession || ''}\u0001${days}\u0001${place}\u0001${level}\u0001${limit}\u0001${country}`,
    data => !!data && Array.isArray(data.dates) && Array.isArray(data.skills))
}
