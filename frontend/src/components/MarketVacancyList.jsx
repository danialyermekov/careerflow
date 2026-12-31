import { useEffect, useMemo, useRef, useState } from 'react'
import { SOURCE_NAMES, VACANCIES_ID, countryParam, marketText, sourceName, sourceSite } from '../data/marketText'
import { useApp } from '../context/AppContext'
import { useAuth } from '../context/AuthContext'
import { createSavedSearch, getMarketVacancies, markSavedSearchSeen, matchMarketVacancies } from '../utils/api'
import { rememberReturn } from '../utils/authReturn'
import { useApplications } from '../utils/useApplications'
import { CANONICAL_SKILLS } from '../data/skills'
import {
  clearMarketSkillsOverride,
  loadProfileSkills,
  readMarketSkillsOverride,
  writeMarketSkillsOverride,
} from '../utils/userSkills'
import { track } from '../utils/usage'
import { isPhone } from '../utils/isPhone'
import { formatCount, formatDay } from './MarketChart'
import { salaryText } from '../utils/salaryText'
import { ownSkill, skillLabel } from '../data/skillLabels'
import { SkeletonLines } from './Skeleton'
import { ErrorState } from './DataState'
import ApplyButton from './ApplyButton'
import styles from '../pages/MarketPage.module.css'
import { cityName, cityTag } from '../data/cities'
import { formatNumber } from '../utils/scoring'
import {
  exportFilename,
  fetchVacanciesForExport,
  serializeVacanciesCsv,
  serializeVacanciesMarkdown,
  triggerFileDownload,
} from '../utils/vacancyExport'

const PAGE = 20
// A row takes a third of a phone screen: the rest of the loaded page waits for "show more".
const PHONE_ROWS = 8
// Both markets list the same sources: Himalayas and Remote OK postings open worldwide count in Russia too.
const SOURCES = ['hh', 'freehire', 'himalayas', 'remoteok']
// The server refuses longer ones (backend/api/schemas/requests.py).
const SEARCH_LENGTH = 100
const EXCLUDE_LENGTH = 200
const WORK_FORMATS = ['office', 'hybrid', 'remote']
const ELIGIBILITIES = ['kz', 'worldwide', 'kz_listed', 'ru', 'ru_listed']
const eligibilityOptions = country => (country === 'RU' ? ['ru', 'worldwide', 'ru_listed'] : ['kz', 'worldwide', 'kz_listed'])
const FRESH_OPTIONS = ['1', '3', '7']
const MISSING_OPTIONS = ['0', '1', '2', '3']
const BUCKETS = ['all', 'matched', 'exact', 'one', 'almost']
const SKILL_SUGGESTIONS = CANONICAL_SKILLS.map(skill => skillLabel(skill))

function parseExcludeWords(raw) {
  if (!raw) return []
  const seen = new Set()
  const out = []
  for (const part of String(raw).replace(/;/g, ',').split(',')) {
    const clean = part.trim()
    const key = clean.toLowerCase()
    if (clean && !seen.has(key)) {
      seen.add(key)
      out.push(clean)
    }
  }
  return out.slice(0, 10)
}

function parseThousandsToKzt(raw) {
  const cleaned = String(raw || '').replace(/[^\d]/g, '')
  if (!cleaned) return null
  const num = Number.parseInt(cleaned, 10)
  return Number.isFinite(num) && num > 0 ? (num >= 10000 ? num : num * 1000) : null
}

function readInitialUrlFilters() {
  const empty = {
    q: '', skill: '', city: '', workFormat: '', source: '', hasSalary: false,
    freshDays: '', eligibility: '', minSalaryInput: '', minSalaryKzt: null,
    exclude: '', sort: 'newest', missingMax: '', hideApplied: false,
    newSince: '', searchId: '',
  }
  if (typeof window === 'undefined') return empty
  const params = new URLSearchParams(window.location.search)
  const q = (params.get('q') || '').trim().slice(0, SEARCH_LENGTH)
  const rawSkill = (params.get('skill') || '').trim().toLowerCase()
  const skill = CANONICAL_SKILLS.find(name => name === rawSkill || skillLabel(name).toLowerCase() === rawSkill) || ''
  const city = (params.get('city') || '').trim().toLowerCase()
  const rawFormat = (params.get('work_format') || params.get('format') || '').trim().toLowerCase()
  const workFormat = WORK_FORMATS.includes(rawFormat) ? rawFormat : ''
  const rawSource = (params.get('source') || '').trim().toLowerCase()
  const source = SOURCES.includes(rawSource) ? rawSource : ''
  const hasSalary = ['1', 'true'].includes((params.get('has_salary') || '').toLowerCase())
  const rawFresh = Number.parseInt(params.get('fresh') || params.get('fresh_days') || '', 10)
  const freshDays = Number.isFinite(rawFresh) && rawFresh >= 1 && rawFresh <= 30 ? String(rawFresh) : ''
  const rawElig = (params.get('eligibility') || '').trim().toLowerCase()
  const eligibility = ELIGIBILITIES.includes(rawElig) ? rawElig : ''
  const rawMinSal = Number.parseInt(params.get('min_salary') || '', 10)
  const minSalaryKzt = Number.isFinite(rawMinSal) && rawMinSal > 0 ? rawMinSal : null
  const minSalaryInput = minSalaryKzt ? String(Math.max(1, Math.round(minSalaryKzt / 1000))) : ''
  const exclude = parseExcludeWords((params.get('exclude') || '').slice(0, EXCLUDE_LENGTH)).join(',')
  const rawSort = (params.get('sort') || '').trim().toLowerCase()
  const sort = ['newest', 'salary', 'fit'].includes(rawSort) ? rawSort : 'newest'
  const rawMissing = (params.get('missing_max') || '').trim()
  const missingMax = MISSING_OPTIONS.includes(rawMissing) ? rawMissing : ''
  const hideApplied = ['1', 'true'].includes((params.get('hide_applied') || '').toLowerCase())
  const newSince = (params.get('new_since') || '').trim()
  const searchId = (params.get('search_id') || '').trim()
  return {
    q, skill, city, workFormat, source, hasSalary,
    freshDays, eligibility, minSalaryInput, minSalaryKzt,
    exclude, sort, missingMax, hideApplied, newSince, searchId,
  }
}

function sameSkillSet(a, b) {
  if (a.length !== b.length) return false
  const setA = new Set(a.map(s => s.toLowerCase()))
  return b.every(s => setA.has(s.toLowerCase()))
}

function formatVacancyDate(publishedAt, lang, text) {
  if (!publishedAt) return ''
  const dayStr = publishedAt.slice(0, 10)
  const parsed = new Date(`${dayStr}T00:00:00Z`)
  if (!Number.isNaN(parsed.getTime())) {
    const now = new Date()
    const todayUtc = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate())
    const diffDays = Math.floor((todayUtc - parsed.getTime()) / 86400000)
    if (diffDays === 0) return text.today
    if (diffDays >= 1 && diffDays <= 3) return text.daysAgo(diffDays)
  }
  return formatDay(dayStr, lang, { day: 'numeric', month: 'short' })
}

function buildLocationTag(job, lang, text, country = 'KZ') {
  const inCity = cityTag(job, lang, text.formats)
  if (inCity) return inCity
  if (job.location_country && job.location_country === country) return text.places.country
  return text.places.remote
}

// The open postings behind the market page's numbers, newest first, with server-side search, filters, skill matching and pagination.
export default function MarketVacancyList({ profession, place, level, skill: pageSkill = '', city: pageCity = '', country = 'KZ', externalSearch = null }) {
  const { t, lang, link } = useApp()
  const { user } = useAuth()
  const applications = useApplications(user?.id)
  const text = marketText(t.shell.marketPage, country)
  const ef = text.extraFilters
  const eligibilities = eligibilityOptions(country)
  const sm = text.skillMatch
  const vacText = t.vacancies

  const initial = useMemo(() => readInitialUrlFilters(), [])
  const [searchInput, setSearchInput] = useState(initial.q)
  const [q, setQ] = useState(initial.q)
  // The one skill every vacancy of the list asks for: the page's own, or the one a link to the market names.
  const [chosenSkill, setChosenSkill] = useState(initial.skill)
  const skill = pageSkill || chosenSkill
  const [hasSalary, setHasSalary] = useState(initial.hasSalary)
  const [source, setSource] = useState(initial.source)
  const [chosenCity, setCity] = useState(initial.city)
  // Remote vacancies have no city: a city chosen before switching to remote does not apply.
  const city = pageCity || (place === 'remote' ? '' : chosenCity)
  const [workFormat, setWorkFormat] = useState(initial.workFormat)
  const [freshDays, setFreshDays] = useState(initial.freshDays)
  const [eligibility, setEligibility] = useState(eligibilities.includes(initial.eligibility) ? initial.eligibility : '')
  const [minSalaryInput, setMinSalaryInput] = useState(initial.minSalaryInput)
  const [minSalary, setMinSalary] = useState(initial.minSalaryKzt)
  const [excludeInput, setExcludeInput] = useState(initial.exclude)
  const [exclude, setExclude] = useState(initial.exclude)
  const [sort, setSort] = useState(initial.sort)
  const [missingMax, setMissingMax] = useState(initial.missingMax)
  const [hideApplied, setHideApplied] = useState(initial.hideApplied)
  const [onlyNew, setOnlyNew] = useState(false)
  const newSince = initial.newSince
  const searchId = initial.searchId
  const [mobileFiltersOpen, setMobileFiltersOpen] = useState(false)
  const [moreFiltersOpen, setMoreFiltersOpen] = useState(false)
  const [saveOpen, setSaveOpen] = useState(false)
  const [saveName, setSaveName] = useState('')
  const [saveState, setSaveState] = useState({ status: 'idle', message: '' })
  const [exportOpen, setExportOpen] = useState(false)
  const [exportState, setExportState] = useState({ status: 'idle', error: '' })
  const [attempt, setAttempt] = useState(0)
  const markedSeenRef = useRef('')

  const [profileSkills, setProfileSkills] = useState([])
  const [skills, setSkills] = useState(() => readMarketSkillsOverride() || [])
  const [skillsSource, setSkillsSource] = useState(() => (readMarketSkillsOverride() !== null ? 'custom' : 'auto'))
  const [skillInput, setSkillInput] = useState('')
  const [acOpen, setAcOpen] = useState(false)
  const [acIndex, setAcIndex] = useState(-1)
  const [bucket, setBucket] = useState('all')
  const [state, setState] = useState({ status: 'loading', items: [], total: 0, counts: null, cities: [] })
  const acRef = useRef(null)
  const sectionRef = useRef(null)
  const didMountUrlSync = useRef(false)

  useEffect(() => {
    if (!externalSearch?.nonce) return
    const next = String(externalSearch.value || '').trim()
    setSearchInput(next)
    setQ(next)
    if (sectionRef.current && typeof sectionRef.current.scrollIntoView === 'function') {
      sectionRef.current.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
  }, [externalSearch?.nonce])

  useEffect(() => {
    let active = true
    loadProfileSkills(user).then(loaded => {
      if (!active) return
      setProfileSkills(loaded)
      const override = readMarketSkillsOverride()
      if (override === null && loaded.length) {
        setSkills(loaded)
        setSkillsSource('profile')
      }
    })
    return () => { active = false }
  }, [user?.id])

  useEffect(() => {
    const close = event => {
      if (acRef.current && !acRef.current.contains(event.target)) setAcOpen(false)
    }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [])

  useEffect(() => {
    const trimmed = searchInput.trim()
    if (!trimmed) {
      setQ('')
      return undefined
    }
    if (trimmed === q) return undefined
    const timer = setTimeout(() => setQ(trimmed), 250)
    return () => clearTimeout(timer)
  }, [searchInput, q])

  useEffect(() => {
    const parsed = parseThousandsToKzt(minSalaryInput)
    if (parsed === minSalary) return undefined
    if (parsed === null) {
      setMinSalary(null)
      return undefined
    }
    const timer = setTimeout(() => setMinSalary(parsed), 250)
    return () => clearTimeout(timer)
  }, [minSalaryInput, minSalary])

  useEffect(() => {
    const normalized = parseExcludeWords(excludeInput).join(',')
    if (normalized === exclude) return undefined
    if (!normalized) {
      setExclude('')
      return undefined
    }
    const timer = setTimeout(() => setExclude(normalized), 250)
    return () => clearTimeout(timer)
  }, [excludeInput, exclude])

  const suggestions = useMemo(() => {
    const term = skillInput.trim().toLowerCase()
    if (!term) return []
    const existing = new Set(skills.map(s => s.toLowerCase()))
    return SKILL_SUGGESTIONS.filter(s => (s.toLowerCase().includes(term) || ownSkill(s, lang).toLowerCase().includes(term)) && !existing.has(s.toLowerCase())).slice(0, 6)
  }, [skillInput, skills, lang])

  const acShown = acOpen && suggestions.length > 0

  const updateSkills = (next, sourceKind = 'custom') => {
    setSkills(next)
    setSkillsSource(sourceKind)
    if (sourceKind === 'profile') clearMarketSkillsOverride()
    else writeMarketSkillsOverride(next)
    if (!next.length) {
      setBucket('all')
      setMissingMax('')
      if (sort === 'fit') setSort('newest')
    }
  }

  const addSkill = raw => {
    const value = String(raw || '').trim()
    if (!value) return
    if (!skills.some(s => s.toLowerCase() === value.toLowerCase())) {
      updateSkills([...skills, value], 'custom')
    }
    setSkillInput('')
    setAcOpen(false)
    setAcIndex(-1)
  }

  const skillField = useRef(null)
  const exportButton = useRef(null)
  const removeSkill = target => {
    skillField.current?.focus() // the button goes away with its skill
    updateSkills(skills.filter(s => s.toLowerCase() !== target.toLowerCase()), 'custom')
  }

  const applyProfileSkills = () => {
    if (!profileSkills.length) return
    updateSkills(profileSkills, 'profile')
    if (bucket === 'all') setBucket('matched')
  }

  const clearSkills = () => {
    updateSkills([], 'custom')
    setBucket('all')
  }

  const skillsKey = skills.map(s => s.toLowerCase()).join('\u0000')
  const useSkillMatching = skills.length > 0
  const activeBucket = useSkillMatching ? bucket : 'all'
  const effectiveSort = !useSkillMatching && sort === 'fit' ? 'newest' : sort
  const effectiveMissingMax = useSkillMatching ? missingMax : ''

  // Persist active vacancy filters in the URL query while preserving page-level params (profession, place, level, etc.).
  useEffect(() => {
    if (typeof window === 'undefined') return
    if (!didMountUrlSync.current) {
      didMountUrlSync.current = true
      return
    }
    const query = new URLSearchParams(window.location.search)
    const sync = (key, val) => {
      if (val) query.set(key, String(val))
      else query.delete(key)
    }
    sync('q', q)
    sync('skill', pageSkill ? '' : chosenSkill)
    sync('city', pageCity ? '' : city)
    sync('work_format', workFormat)
    query.delete('format')
    sync('source', source)
    sync('has_salary', hasSalary ? '1' : '')
    sync('fresh', freshDays)
    query.delete('fresh_days')
    sync('eligibility', eligibility)
    sync('min_salary', minSalary ? String(minSalary) : '')
    sync('exclude', exclude)
    sync('sort', effectiveSort !== 'newest' ? effectiveSort : '')
    sync('missing_max', effectiveMissingMax !== '' ? effectiveMissingMax : '')
    sync('hide_applied', user && hideApplied ? '1' : '')
    const nextSearch = query.toString() ? `?${query.toString()}` : ''
    if (nextSearch !== window.location.search) {
      window.history.replaceState(window.history.state, '', `${window.location.pathname}${nextSearch}${window.location.hash}`)
    }
  }, [q, chosenSkill, city, workFormat, source, hasSalary, freshDays, eligibility, minSalary, exclude, effectiveSort, effectiveMissingMax, hideApplied, user])

  const filterKey = [
    profession || '', skill, place || '', level || '', q, hasSalary ? '1' : '0', source, city, workFormat,
    freshDays, eligibility, minSalary || '', exclude, effectiveSort, effectiveMissingMax, skillsKey, activeBucket,
    onlyNew ? '1' : '0',
  ].join('\u0001')
  const [paging, setPaging] = useState({ key: filterKey, offset: 0 })
  const offset = paging.key === filterKey ? paging.offset : 0
  const [phone] = useState(isPhone)
  const [unfolded, setUnfolded] = useState('')

  useEffect(() => {
    if (!user || !searchId || markedSeenRef.current === searchId) return
    markedSeenRef.current = searchId
    if (typeof markSavedSearchSeen === 'function') {
      Promise.resolve(markSavedSearchSeen(searchId)).catch(() => {})
    }
  }, [user, searchId])

  useEffect(() => {
    let active = true
    setState(previous => ({ ...previous, status: 'loading', items: offset ? previous.items : [] }))
    const params = {
      profession, place, level, offset, limit: PAGE, ...countryParam(country),
      ...(q ? { q } : {}),
      ...(skill ? { skill } : {}),
      ...(hasSalary ? { hasSalary: true } : {}),
      ...(source ? { source } : {}),
      ...(city ? { city } : {}),
      ...(workFormat ? { workFormat } : {}),
      ...(eligibility ? { eligibility } : {}),
      ...(freshDays ? { freshDays: Number(freshDays) } : {}),
      ...(exclude ? { exclude } : {}),
      ...(minSalary ? { minSalary } : {}),
      ...(effectiveSort !== 'newest' ? { sort: effectiveSort } : {}),
      ...(newSince ? { newSince, onlyNew } : {}),
    }
    const request = useSkillMatching
      ? matchMarketVacancies({
          ...params,
          skills,
          bucket: activeBucket,
          ...(effectiveMissingMax !== '' ? { missingMax: Number(effectiveMissingMax) } : {}),
        })
      : getMarketVacancies(params)
    request
      .then(data => active && setState(previous => ({
        status: 'done',
        total: data.total,
        counts: data.counts || null,
        cities: data.cities || [],
        items: offset ? [...previous.items, ...data.items] : data.items,
      })))
      .catch(() => active && setState(previous => ({ ...previous, status: 'error' })))
    return () => { active = false }
  }, [
    profession, skill, place, level, q, hasSalary, source, city, workFormat,
    eligibility, freshDays, exclude, minSalary, effectiveSort, effectiveMissingMax,
    skillsKey, activeBucket, offset, useSkillMatching, attempt, onlyNew,
  ])

  const appliedKeys = useMemo(() => {
    if (!user || !hideApplied) return null
    const set = new Set()
    for (const item of applications.items || []) {
      if (item.source && item.source_id) set.add(`${item.source}:${item.source_id}`)
      if (item.url) set.add(`url:${item.url}`)
    }
    return set
  }, [user, hideApplied, applications.items])

  const name = value => t.professions[value] || value
  const { items, total, counts, status } = state
  const visibleItems = useMemo(() => {
    let list = items
    if (appliedKeys && appliedKeys.size > 0) {
      list = list.filter(job => {
        if (job.source && job.source_id && appliedKeys.has(`${job.source}:${job.source_id}`)) return false
        if (job.url && appliedKeys.has(`url:${job.url}`)) return false
        return true
      })
    }
    return list
  }, [items, appliedKeys])
  const shownItems = phone && unfolded !== filterKey ? visibleItems.slice(0, PHONE_ROWS) : visibleItems
  const foldedCount = visibleItems.length - shownItems.length
  const hiddenAppliedCount = appliedKeys && appliedKeys.size > 0
    ? items.filter(job => (
        (job.source && job.source_id && appliedKeys.has(`${job.source}:${job.source_id}`)) ||
        (job.url && appliedKeys.has(`url:${job.url}`))
      )).length
    : 0

  // The chosen city stays an option even when the other filters leave it without vacancies.
  const cityOptions = city && !state.cities.some(item => item.city === city) ? [{ city, count: 0 }, ...state.cities] : state.cities

  const canPullProfile = profileSkills.length > 0 && !sameSkillSet(skills, profileSkills)

  const excludeWords = parseExcludeWords(exclude)
  const removeExcludeWord = target => {
    const next = excludeWords.filter(w => w.toLowerCase() !== target.toLowerCase()).join(',')
    setExcludeInput(next)
    setExclude(next)
  }

  const activeChips = []
  if (q) activeChips.push({ key: 'q', label: `«${q}»`, remove: () => { setSearchInput(''); setQ('') } })
  if (chosenSkill && !pageSkill) activeChips.push({ key: 'skill', label: skillLabel(chosenSkill, lang), remove: () => setChosenSkill('') })
  if (city && !pageCity) activeChips.push({ key: 'city', label: cityName(city, lang), remove: () => setCity('') })
  if (workFormat) activeChips.push({ key: 'workFormat', label: text.formats[workFormat] || workFormat, remove: () => setWorkFormat('') })
  if (source) activeChips.push({ key: 'source', label: sourceName(source, country), remove: () => setSource('') })
  if (hasSalary) activeChips.push({ key: 'hasSalary', label: text.withSalary, remove: () => setHasSalary(false) })
  if (freshDays) activeChips.push({ key: 'freshDays', label: ef.freshDays(Number(freshDays)), remove: () => setFreshDays('') })
  if (eligibility) activeChips.push({ key: 'eligibility', label: ef.eligibilityOptions[eligibility] || eligibility, remove: () => setEligibility('') })
  if (minSalary) activeChips.push({ key: 'minSalary', label: ef.minSalaryChip(formatCount(minSalary, lang)), remove: () => { setMinSalaryInput(''); setMinSalary(null) } })
  for (const word of excludeWords) {
    activeChips.push({ key: `exclude:${word.toLowerCase()}`, label: ef.excludeChip(word), remove: () => removeExcludeWord(word) })
  }
  if (effectiveSort !== 'newest') activeChips.push({ key: 'sort', label: ef.sortOptions[effectiveSort], remove: () => setSort('newest') })
  if (effectiveMissingMax !== '') activeChips.push({ key: 'missingMax', label: ef.missingMaxOption(Number(effectiveMissingMax)), remove: () => setMissingMax('') })
  if (user && hideApplied) activeChips.push({ key: 'hideApplied', label: ef.hideApplied, remove: () => setHideApplied(false) })

  const extraFilterCount = [
    freshDays,
    eligibility,
    minSalary,
    excludeWords.length > 0,
    effectiveSort !== 'newest',
    effectiveMissingMax !== '',
    Boolean(user && hideApplied),
  ].filter(Boolean).length

  const activeControlCount = [!pageCity && city, workFormat, source, hasSalary].filter(Boolean).length + extraFilterCount

  const resetAllFilters = () => {
    setSearchInput('')
    setQ('')
    setChosenSkill('')
    setCity('')
    setWorkFormat('')
    setSource('')
    setHasSalary(false)
    setFreshDays('')
    setEligibility('')
    setMinSalaryInput('')
    setMinSalary(null)
    setExcludeInput('')
    setExclude('')
    setSort('newest')
    setMissingMax('')
    setHideApplied(false)
  }

  const ss = text.savedSearches
  const buildDefaultSearchName = () => {
    const parts = []
    if (profession) parts.push(name(profession))
    if (skill) parts.push(skillLabel(skill, lang))
    if (city) parts.push(cityName(city, lang))
    else if (place && text.places[place]) parts.push(text.places[place])
    if (workFormat && text.formats[workFormat]) parts.push(text.formats[workFormat])
    if (level && text.levels[level]) parts.push(text.levels[level])
    if (q) parts.push(q)
    if (!parts.length && source) parts.push(sourceName(source, country))
    return (parts.join(' · ') || ss.defaultNameAll).slice(0, 80)
  }

  const openSaveBox = () => {
    if (!saveOpen) {
      setSaveName(buildDefaultSearchName())
      setSaveState({ status: 'idle', message: '' })
    }
    setSaveOpen(open => !open)
  }

  const submitSavedSearch = async event => {
    event.preventDefault()
    const cleanName = saveName.trim()
    if (!cleanName) return
    setSaveState({ status: 'saving', message: '' })
    const filters = {
      ...countryParam(country),
      ...(profession ? { profession } : {}),
      ...(skill ? { skill } : {}),
      ...(place ? { place } : {}),
      ...(level ? { level } : {}),
      ...(city ? { city } : {}),
      ...(workFormat ? { work_format: workFormat } : {}),
      ...(eligibility ? { eligibility } : {}),
      ...(freshDays ? { fresh_days: Number(freshDays) } : {}),
      ...(q ? { q } : {}),
      ...(exclude ? { exclude } : {}),
      ...(hasSalary ? { has_salary: true } : {}),
      ...(minSalary ? { min_salary: minSalary } : {}),
      ...(source ? { source } : {}),
      ...(effectiveSort !== 'newest' ? { sort: effectiveSort } : {}),
    }
    try {
      await createSavedSearch({ name: cleanName, filters })
      setSaveState({ status: 'saved', message: ss.savedMsg })
      track('search_saved', pageCity ? 'cities' : pageSkill ? 'skills' : profession ? 'professions' : 'market')
    } catch (err) {
      const detail = String(err?.detail || '').toLowerCase()
      const msg = err?.status === 409
        ? (detail.includes('up to') ? ss.errorLimit : ss.errorDuplicate)
        : ss.errorGeneric
      setSaveState({ status: 'error', message: msg })
    }
  }

  const exp = text.export
  const runExport = async format => {
    setExportOpen(false)
    setExportState({ status: 'loading', error: '' })
    try {
      const baseParams = {
        profession, place, level, ...countryParam(country),
        ...(q ? { q } : {}),
        ...(skill ? { skill } : {}),
        ...(hasSalary ? { hasSalary: true } : {}),
        ...(source ? { source } : {}),
        ...(city ? { city } : {}),
        ...(workFormat ? { workFormat } : {}),
        ...(eligibility ? { eligibility } : {}),
        ...(freshDays ? { freshDays: Number(freshDays) } : {}),
        ...(exclude ? { exclude } : {}),
        ...(minSalary ? { minSalary } : {}),
        ...(effectiveSort !== 'newest' ? { sort: effectiveSort } : {}),
        ...(newSince ? { newSince, onlyNew } : {}),
      }
      const fetchPage = (pageOffset, pageLimit) => (
        useSkillMatching
          ? matchMarketVacancies({
              ...baseParams,
              skills,
              bucket: activeBucket,
              ...(effectiveMissingMax !== '' ? { missingMax: Number(effectiveMissingMax) } : {}),
              offset: pageOffset,
              limit: pageLimit,
            })
          : getMarketVacancies({ ...baseParams, offset: pageOffset, limit: pageLimit })
      )
      const filterItem = appliedKeys && appliedKeys.size > 0
        ? job => !(
            (job.source && job.source_id && appliedKeys.has(`${job.source}:${job.source_id}`)) ||
            (job.url && appliedKeys.has(`url:${job.url}`))
          )
        : null
      const rows = await fetchVacanciesForExport(fetchPage, { filterItem })
      const options = {
        lang,
        marketText: text,
        professionsMap: t.professions,
        labels: exp.columns,
        skillMatch: useSkillMatching,
      }
      const content = format === 'md'
        ? serializeVacanciesMarkdown(rows, options)
        : serializeVacanciesCsv(rows, options)
      const mime = format === 'md' ? 'text/markdown;charset=utf-8' : 'text/csv;charset=utf-8'
      triggerFileDownload(content, exportFilename(format), mime)
      track('vacancies_exported', pageCity ? 'cities' : pageSkill ? 'skills' : profession ? 'professions' : 'market', format)
      setExportState({ status: 'idle', error: '' })
    } catch {
      setExportState({ status: 'error', error: exp.error })
    }
  }
  const wasExporting = useRef(false)
  useEffect(() => {
    const finished = wasExporting.current && exportState.status !== 'loading'
    wasExporting.current = exportState.status === 'loading'
    // The menu item pressed is gone, and the button could not take the focus while it was disabled.
    if (finished && document.activeElement === document.body) exportButton.current?.focus()
  }, [exportState.status])

  return <section ref={sectionRef} className={styles.card} aria-labelledby="market-vacancies">
    <header className={styles.cardHead}>
      <h2 id={VACANCIES_ID}>{text.vacanciesTitle}</h2>
      <div className={styles.cardHeadRight}>
        {/* Always here, so that a screen reader hears how many are left after a filter. */}
        <span className={styles.muted} role="status">{status === 'done' || items.length ? <>
          {text.vacanciesCount(formatCount(total, lang), effectiveSort === 'newest')}
          {hiddenAppliedCount > 0 ? ` · ${ef.hiddenApplied(hiddenAppliedCount)}` : ''}
        </> : null}</span>
        <button type="button" className={styles.saveSearchBtn} aria-expanded={saveOpen} onClick={openSaveBox}>
          {ss.saveBtn}
        </button>
      </div>
    </header>

    {saveOpen && <div className={styles.saveSearchBox}>
      {user ? (
        saveState.status === 'saved' ? (
          <div className={styles.saveSearchFeedback}>
            <span>{saveState.message}</span>
            <a href={link('/#account')}>{ss.viewInAccount} →</a>
          </div>
        ) : (
          <form className={styles.saveSearchForm} onSubmit={submitSavedSearch}>
            <input
              type="text"
              maxLength={80}
              className={styles.jobInput}
              aria-label={ss.nameLabel}
              value={saveName}
              onChange={event => setSaveName(event.target.value)}
            />
            <div className={styles.saveSearchActions}>
              <button type="submit" className={styles.skillBarBtn} disabled={!saveName.trim() || saveState.status === 'saving'}>
                {ss.saveSubmit}
              </button>
              <button type="button" className={styles.skillBarClear} onClick={() => setSaveOpen(false)}>{ss.cancel}</button>
            </div>
            {(bucket !== 'all' || missingMax !== '' || hideApplied) && <p className={`${styles.muted} ${styles.saveSearchNote}`}>{ss.matchNote}</p>}
            {saveState.status === 'error' && <p className={styles.error} role="alert">{saveState.message}</p>}
          </form>
        )
      ) : (
        <div className={styles.saveSearchFeedback}>
          <span>{ss.signInPrompt}</span>
          <a href={link('/#login')} className={styles.skillBarBtn} onClick={() => rememberReturn()}>{ss.signInAction}</a>
        </div>
      )}
    </div>}

    <div role="group" className={styles.skillBar} aria-label={sm.title}>
      <div className={styles.skillBarTop}>
        <span className={styles.skillBarTitle}>{sm.title}</span>
        {skillsSource === 'profile' && skills.length > 0 && <span className={styles.skillBarBadge}>{sm.fromProfile}</span>}
        <div className={styles.skillBarActions}>
          {canPullProfile && <button type="button" className={styles.skillBarBtn} onClick={applyProfileSkills}>{sm.useProfile}</button>}
          {skills.length > 0 && <button type="button" className={styles.skillBarClear} onClick={clearSkills}>{sm.clear}</button>}
        </div>
      </div>

      <div className={styles.skillInputRow} ref={acRef}>
        <div className={styles.skillInputWrap}>
          <input
            type="text"
            className={styles.skillInput}
            aria-label={sm.placeholder}
            placeholder={sm.placeholder} ref={skillField}
            value={skillInput}
            role="combobox" autoComplete="off" aria-autocomplete="list" aria-controls="market-skill-options"
            aria-expanded={acShown} aria-activedescendant={acShown && acIndex >= 0 ? `market-skill-option-${acIndex}` : undefined}
            onFocus={() => setAcOpen(true)}
            onChange={event => { setSkillInput(event.target.value); setAcOpen(true); setAcIndex(-1) }}
            onKeyDown={event => {
              if (acShown && (event.key === 'ArrowDown' || event.key === 'ArrowUp')) {
                event.preventDefault()
                setAcIndex(index => event.key === 'ArrowDown' ? Math.min(index + 1, suggestions.length - 1) : Math.max(index - 1, -1))
              } else if (event.key === 'Enter' && acShown && suggestions[acIndex]) {
                event.preventDefault()
                addSkill(suggestions[acIndex])
              } else if (event.key === 'Enter' || event.key === ',') {
                event.preventDefault()
                const typed = skillInput.trim().toLowerCase()
                const first = suggestions[0]
                addSkill(first && typed && [first, ownSkill(first, lang)].some(name => name.toLowerCase().startsWith(typed)) ? first : skillInput)
              } else if (event.key === 'Escape') {
                setAcOpen(false)
              }
            }}
          />
          {acShown && <div id="market-skill-options" className={styles.skillSuggestions} role="listbox" aria-label={sm.title}>
            {suggestions.map((item, index) => <button key={item} type="button" id={`market-skill-option-${index}`} role="option"
              aria-selected={index === acIndex} tabIndex={-1} onMouseEnter={() => setAcIndex(index)}
              onMouseDown={event => { event.preventDefault(); addSkill(item) }}>{ownSkill(item, lang)}</button>)}
          </div>}
        </div>
        <button type="button" className={styles.skillAddBtn} disabled={!skillInput.trim()} onClick={() => addSkill(skillInput)}>{sm.add}</button>
      </div>

      {skills.length > 0 ? <>
        <ul className={styles.skillChips} aria-label={sm.title}>
          {skills.map(skill => <li key={skill} className={styles.skillChip}>
            <span>{skillLabel(skill, lang)}</span>
            <button type="button" aria-label={`${t.review.removeSkill}: ${skillLabel(skill, lang)}`} onClick={() => removeSkill(skill)}>×</button>
          </li>)}
        </ul>
        {counts && <div className={styles.bucketToggle} role="group" aria-label={sm.title}>
          {BUCKETS.map(key => <button key={key} type="button" aria-pressed={activeBucket === key}
            onClick={() => setBucket(key)}>{sm.buckets[key](formatCount(counts[key] || 0, lang))}</button>)}
        </div>}
      </> : <p className={styles.skillBarHint}>{sm.emptyHint}</p>}
    </div>

    <div className={styles.jobFiltersWrap}>
      <div className={styles.jobFiltersSearchRow}>
        <input
          type="search"
          className={styles.jobSearch}
          aria-label={text.searchLabel}
          placeholder={text.searchPlaceholder}
          maxLength={SEARCH_LENGTH}
          value={searchInput}
          onChange={event => setSearchInput(event.target.value)}
          onKeyDown={event => { if (event.key === 'Enter') setQ(searchInput.trim()) }}
        />
        <button
          type="button"
          className={styles.mobileFiltersBtn}
          aria-expanded={mobileFiltersOpen}
          onClick={() => setMobileFiltersOpen(open => !open)}
        >
          {text.filtersBtn(activeControlCount)}
        </button>
      </div>
      <div className={styles.jobFiltersRow} data-mobile-open={mobileFiltersOpen || undefined}>
        {!pageCity && (cityOptions.length > 0 || city) && place !== 'remote' && (
          <select className={styles.jobSelect} aria-label={text.cityLabel} value={city} onChange={event => setCity(event.target.value)}>
            <option value="">{text.allCities}</option>
            {cityOptions.map(item => <option key={item.city} value={item.city}>{cityName(item.city, lang)} ({formatNumber(item.count, lang)})</option>)}
          </select>
        )}
        <select className={styles.jobSelect} aria-label={text.formatLabel} value={workFormat} onChange={event => setWorkFormat(event.target.value)}>
          <option value="">{text.anyFormat}</option>
          {WORK_FORMATS.map(key => <option key={key} value={key}>{text.formats[key]}</option>)}
        </select>
        <select className={styles.jobSelect} aria-label={text.sourceLabel} value={source} onChange={event => setSource(event.target.value)}>
          <option value="">{text.allSources}</option>
          {SOURCES.map(key => <option key={key} value={key}>{sourceName(key, country)}</option>)}
        </select>
        <label className={styles.jobCheck}>
          <input type="checkbox" checked={hasSalary} onChange={event => setHasSalary(event.target.checked)} />
          <span>{text.withSalary}</span>
        </label>
        {newSince && <label className={styles.jobCheck}>
          <input type="checkbox" checked={onlyNew} onChange={event => setOnlyNew(event.target.checked)} />
          <span>{ss.onlyNew}</span>
        </label>}
        <button
          type="button"
          className={styles.moreFiltersBtn}
          aria-expanded={moreFiltersOpen}
          onClick={() => setMoreFiltersOpen(open => !open)}
        >
          {text.moreFiltersBtn(extraFilterCount)}
        </button>
      </div>

      {moreFiltersOpen && <div className={styles.extraFiltersPanel} data-mobile-open={mobileFiltersOpen || undefined}>
        <label className={styles.extraField}>
          <span>{ef.freshLabel}</span>
          <select className={styles.jobSelect} aria-label={ef.freshLabel} value={freshDays} onChange={event => setFreshDays(event.target.value)}>
            <option value="">{ef.anyFresh}</option>
            {FRESH_OPTIONS.map(days => <option key={days} value={days}>{ef.freshDays(Number(days))}</option>)}
            {freshDays && !FRESH_OPTIONS.includes(freshDays) && <option value={freshDays}>{ef.freshDays(Number(freshDays))}</option>}
          </select>
        </label>

        <label className={styles.extraField}>
          <span>{ef.eligibilityLabel}</span>
          <select className={styles.jobSelect} aria-label={ef.eligibilityLabel} value={eligibility} onChange={event => setEligibility(event.target.value)}>
            <option value="">{ef.anyEligibility}</option>
            {eligibilities.map(key => <option key={key} value={key}>{ef.eligibilityOptions[key]}</option>)}
          </select>
        </label>

        <label className={styles.extraField}>
          <span>{ef.minSalaryLabel}</span>
          <input
            type="number"
            min="0"
            step="50"
            className={styles.jobInput}
            aria-label={ef.minSalaryLabel}
            placeholder={ef.minSalaryPlaceholder}
            value={minSalaryInput}
            onChange={event => setMinSalaryInput(event.target.value)}
            onKeyDown={event => { if (event.key === 'Enter') setMinSalary(parseThousandsToKzt(minSalaryInput)) }}
          />
          <small className={styles.extraHint}>{ef.minSalaryHint}</small>
        </label>

        <label className={styles.extraField}>
          <span>{ef.excludeLabel}</span>
          <input
            type="text"
            className={styles.jobInput}
            aria-label={ef.excludeLabel}
            placeholder={ef.excludePlaceholder}
            maxLength={EXCLUDE_LENGTH}
            value={excludeInput}
            onChange={event => setExcludeInput(event.target.value)}
            onKeyDown={event => { if (event.key === 'Enter') setExclude(parseExcludeWords(excludeInput).join(',')) }}
          />
        </label>

        <label className={styles.extraField}>
          <span>{ef.sortLabel}</span>
          <select className={styles.jobSelect} aria-label={ef.sortLabel} value={effectiveSort} onChange={event => setSort(event.target.value)}>
            <option value="newest">{ef.sortOptions.newest}</option>
            <option value="salary">{ef.sortOptions.salary}</option>
            {useSkillMatching && <option value="fit">{ef.sortOptions.fit}</option>}
          </select>
        </label>

        {useSkillMatching && <label className={styles.extraField}>
          <span>{ef.missingMaxLabel}</span>
          <select className={styles.jobSelect} aria-label={ef.missingMaxLabel} value={effectiveMissingMax} onChange={event => setMissingMax(event.target.value)}>
            <option value="">{ef.anyMissing}</option>
            {MISSING_OPTIONS.map(n => <option key={n} value={n}>{ef.missingMaxOption(Number(n))}</option>)}
          </select>
        </label>}

        {user && <label className={`${styles.jobCheck} ${styles.extraCheck}`}>
          <input type="checkbox" checked={hideApplied} onChange={event => setHideApplied(event.target.checked)} />
          <span>
            {ef.hideApplied}
            {hideApplied && hiddenAppliedCount > 0 ? ` (${ef.hiddenApplied(hiddenAppliedCount)})` : ''}
          </span>
        </label>}
      </div>}

      {activeChips.length > 0 && <div role="group" className={styles.activeChips} aria-label={text.filtersBtn(activeChips.length)}>
        {activeChips.map(chip => (
          <button key={chip.key} type="button" className={styles.filterChip} onClick={chip.remove}>
            <span>{chip.label}</span>
            <span aria-hidden="true">×</span>
          </button>
        ))}
        <button type="button" className={styles.filterResetBtn} onClick={resetAllFilters}>{text.resetFilters}</button>
      </div>}
    </div>

    {!items.length && status === 'loading' && <SkeletonLines lines={4} label={t.shell.loading} />}
    {!user && !!visibleItems.length && <p className={styles.signIn}><a href={link('/#login')} onClick={() => rememberReturn()}>{t.applications.signInTitle}</a></p>}
    {!!visibleItems.length && <ul className={styles.jobs}>{shownItems.map(job => {
      const salary = salaryText(job, lang, vacText)
      const matchedSkills = Array.isArray(job.matched_skills) ? job.matched_skills : []
      const missingSkills = Array.isArray(job.missing_skills) ? job.missing_skills : []
      const dateText = formatVacancyDate(job.published_at, lang, text)
      const locationTag = buildLocationTag(job, lang, text, country)
      const eligibilityTag = job.eligibility && job.eligibility !== 'kz' ? text.eligibility[job.eligibility] : ''
      const seniorityTag = job.seniority && job.seniority !== 'unknown' ? (vacText.seniority?.[job.seniority] || t.shell.seniority?.[job.seniority] || job.seniority) : ''
      return <li key={job.url}>
        <div className={styles.jobBody}>
          <div className={styles.jobRowTop}>
            <a className={styles.jobTitle} href={job.url} target="_blank" rel="noopener noreferrer"
              onClick={() => track('vacancy_opened', 'market', job.source)}>{job.title}</a>
            {job.is_new && <span className={styles.jobNewBadge}>{ss.newBadge}</span>}
          </div>
          {(job.company || (!profession && job.profession)) && <p className={styles.jobCompanyRow}>
            {job.company && <span className={styles.jobCompany}>{job.company}</span>}
            {!profession && job.profession && <span className={styles.jobProfession}>{name(job.profession)}</span>}
          </p>}
          <div className={styles.jobTags}>
            {/* "Remote · any country" already says remote: a bare "Remote" chip beside it would repeat it. */}
            {!(eligibilityTag && locationTag === text.places.remote) && <span className={styles.jobTag}>{locationTag}</span>}
            {eligibilityTag && <span className={styles.jobTag}>{eligibilityTag}</span>}
            {seniorityTag && <span className={styles.jobTag}>{seniorityTag}</span>}
          </div>
          {useSkillMatching ? <div className={styles.jobMatchMeta}>
            {matchedSkills.length > 0 && <p className={styles.jobHave}>{vacText.have}: {matchedSkills.map(skill => skillLabel(skill, lang)).join(', ')}</p>}
            {job.matchable && missingSkills.length === 0
              ? <span className={styles.jobExact}>{vacText.nothingToLearn}</span>
              : missingSkills.length > 0 && <div className={styles.jobMissingRow}>
                  <span className={styles.jobMissingLabel}>{vacText.learn}:</span>
                  {missingSkills.slice(0, 6).map(skill => <span key={skill} className={styles.jobMissingBadge}>{skillLabel(skill, lang)}</span>)}
                  {missingSkills.length > 6 && <span className={styles.jobMissingMore}>+{missingSkills.length - 6}</span>}
                </div>}
          </div> : (!!job.skills.length && <p className={styles.jobSkills}>{job.skills.map(skill => skillLabel(skill, lang)).join(', ')}</p>)}
        </div>
        <div className={styles.jobSide}>
          {salary && <span className={styles.jobSalary}>{salary}</span>}
          <span className={styles.jobMeta}>{[dateText, sourceSite(job, SOURCE_NAMES)].filter(Boolean).join(' · ')}</span>
          <ApplyButton job={job} place={profession ? 'professions' : 'market'} />
        </div>
      </li>
    })}</ul>}
    {status === 'error' && <ErrorState message={text.error} retryLabel={t.product.retry} onRetry={() => setAttempt(count => count + 1)} />}
    {status === 'done' && (!total || (items.length > 0 && visibleItems.length === 0)) && <p className={styles.muted}>{text.emptyFiltered}</p>}
    <div className={styles.listFooter}>
      {foldedCount > 0 && <button type="button" className={styles.more} onClick={() => setUnfolded(filterKey)}>{text.showMore(formatCount(foldedCount, lang))}</button>}
      {!foldedCount && status !== 'error' && items.length < total && <button type="button" className={styles.more} disabled={status === 'loading'}
        onClick={() => setPaging({ key: filterKey, offset: items.length })}>{status === 'loading' ? t.shell.loading : text.showMore(formatCount(Math.min(PAGE, total - items.length), lang))}</button>}
      {total > 0 && <div className={styles.exportWrap} onKeyDown={event => { if (event.key === 'Escape' && exportOpen) { setExportOpen(false); exportButton.current?.focus() } }}>
        <button
          ref={exportButton}
          type="button"
          className={styles.exportBtn}
          aria-expanded={exportOpen}
          disabled={exportState.status === 'loading'}
          onClick={() => setExportOpen(open => !open)}
        >
          {exportState.status === 'loading' ? exp.loading : exp.button}
        </button>
        {exportOpen && <div className={styles.exportMenu}>
          <button type="button" onClick={() => runExport('csv')}>{exp.csv}</button>
          <button type="button" onClick={() => runExport('md')}>{exp.md}</button>
          <span className={styles.exportNote}>{exp.limitNote}</span>
        </div>}
      </div>}
    </div>
    {exportState.status === 'error' && <p className={styles.error} role="alert">{exportState.error}</p>}
  </section>
}
