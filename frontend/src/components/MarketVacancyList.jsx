import { useEffect, useMemo, useRef, useState } from 'react'
import { useApp } from '../context/AppContext'
import { useAuth } from '../context/AuthContext'
import { getMarketVacancies, matchMarketVacancies } from '../utils/api'
import { CANONICAL_SKILLS } from '../data/skills'
import {
  clearMarketSkillsOverride,
  loadProfileSkills,
  readMarketSkillsOverride,
  writeMarketSkillsOverride,
} from '../utils/userSkills'
import { track } from '../utils/usage'
import { formatCount, formatDay } from './MarketChart'
import { salaryText, skillLabel } from './VacancyMatches'
import { SkeletonLines } from './Skeleton'
import ApplyButton from './ApplyButton'
import styles from '../pages/MarketPage.module.css'
import { cityName } from '../data/cities'
import { formatNumber } from '../utils/scoring'

const PAGE = 20
const SOURCE_NAMES = { hh: 'hh.kz', freehire: 'freehire.me', himalayas: 'Himalayas', remoteok: 'Remote OK' }
const SOURCES = ['hh', 'freehire', 'himalayas', 'remoteok']
const BUCKETS = ['all', 'matched', 'exact', 'one', 'almost']
const SKILL_SUGGESTIONS = CANONICAL_SKILLS.map(skillLabel)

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

function buildLocationTag(job, lang, text) {
  const cityText = job.location_city ? cityName(job.location_city, lang) : ''
  const formatText = job.work_format && job.work_format !== 'remote' ? text.formats[job.work_format] : ''
  if (cityText && formatText) return `${cityText} · ${formatText}`
  if (cityText) return cityText
  if (job.location_country === 'KZ') return text.places.country
  return text.places.remote
}

// The open postings behind the market page's numbers, newest first, with server-side search, filters, skill matching and pagination.
export default function MarketVacancyList({ profession, place, level }) {
  const { t, lang } = useApp()
  const { user } = useAuth()
  const text = t.shell.marketPage
  const sm = text.skillMatch
  const vacText = t.vacancies

  const [searchInput, setSearchInput] = useState('')
  const [q, setQ] = useState('')
  const [hasSalary, setHasSalary] = useState(false)
  const [source, setSource] = useState('')
  const [chosenCity, setCity] = useState('')
  // Remote vacancies have no city: a city chosen before switching to remote does not apply.
  const city = place === 'remote' ? '' : chosenCity
  const [workFormat, setWorkFormat] = useState('')
  const [mobileFiltersOpen, setMobileFiltersOpen] = useState(false)

  const [profileSkills, setProfileSkills] = useState([])
  const [skills, setSkills] = useState(() => readMarketSkillsOverride() || [])
  const [skillsSource, setSkillsSource] = useState(() => (readMarketSkillsOverride() !== null ? 'custom' : 'auto'))
  const [skillInput, setSkillInput] = useState('')
  const [acOpen, setAcOpen] = useState(false)
  const [bucket, setBucket] = useState('all')
  const [state, setState] = useState({ status: 'loading', items: [], total: 0, counts: null, cities: [] })
  const acRef = useRef(null)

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
    const timer = setTimeout(() => setQ(trimmed), 250)
    return () => clearTimeout(timer)
  }, [searchInput])

  const suggestions = useMemo(() => {
    const term = skillInput.trim().toLowerCase()
    if (!term) return []
    const existing = new Set(skills.map(s => s.toLowerCase()))
    return SKILL_SUGGESTIONS.filter(s => s.toLowerCase().includes(term) && !existing.has(s.toLowerCase())).slice(0, 6)
  }, [skillInput, skills])

  const updateSkills = (next, sourceKind = 'custom') => {
    setSkills(next)
    setSkillsSource(sourceKind)
    if (sourceKind === 'profile') clearMarketSkillsOverride()
    else writeMarketSkillsOverride(next)
    if (!next.length) setBucket('all')
  }

  const addSkill = raw => {
    const value = String(raw || '').trim()
    if (!value) return
    if (!skills.some(s => s.toLowerCase() === value.toLowerCase())) {
      updateSkills([...skills, value], 'custom')
    }
    setSkillInput('')
    setAcOpen(false)
  }

  const removeSkill = target => {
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
  const filterKey = `${profession || ''}\u0001${place || ''}\u0001${level || ''}\u0001${q}\u0001${hasSalary ? '1' : '0'}\u0001${source}\u0001${city}\u0001${workFormat}\u0001${skillsKey}\u0001${activeBucket}`
  const [paging, setPaging] = useState({ key: filterKey, offset: 0 })
  const offset = paging.key === filterKey ? paging.offset : 0

  useEffect(() => {
    let active = true
    setState(previous => ({ ...previous, status: 'loading', items: offset ? previous.items : [] }))
    const params = {
      profession, place, level, offset, limit: PAGE,
      ...(q ? { q } : {}),
      ...(hasSalary ? { hasSalary: true } : {}),
      ...(source ? { source } : {}),
      ...(city ? { city } : {}),
      ...(workFormat ? { workFormat } : {}),
    }
    const request = useSkillMatching
      ? matchMarketVacancies({ ...params, skills, bucket: activeBucket })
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
  }, [profession, place, level, q, hasSalary, source, city, workFormat, skillsKey, activeBucket, offset, useSkillMatching])

  const name = value => t.professions[value] || value
  const { items, total, counts, status } = state
  if (status === 'error' && !items.length && !q && !hasSalary && !source && !city && !workFormat && !useSkillMatching) return null
  // The chosen city stays an option even when the other filters leave it without vacancies.
  const cityOptions = city && !state.cities.some(item => item.city === city) ? [{ city, count: 0 }, ...state.cities] : state.cities

  const canPullProfile = profileSkills.length > 0 && !sameSkillSet(skills, profileSkills)

  const activeChips = []
  if (q) activeChips.push({ key: 'q', label: `«${q}»`, remove: () => { setSearchInput(''); setQ('') } })
  if (city) activeChips.push({ key: 'city', label: cityName(city, lang), remove: () => setCity('') })
  if (workFormat) activeChips.push({ key: 'workFormat', label: text.formats[workFormat] || workFormat, remove: () => setWorkFormat('') })
  if (source) activeChips.push({ key: 'source', label: SOURCE_NAMES[source] || source, remove: () => setSource('') })
  if (hasSalary) activeChips.push({ key: 'hasSalary', label: text.withSalary, remove: () => setHasSalary(false) })

  const activeControlCount = [city, workFormat, source, hasSalary].filter(Boolean).length
  const resetAllFilters = () => {
    setSearchInput('')
    setQ('')
    setCity('')
    setWorkFormat('')
    setSource('')
    setHasSalary(false)
  }

  return <section className={styles.card} aria-labelledby="market-vacancies">
    <header className={styles.cardHead}>
      <h2 id="market-vacancies">{text.vacanciesTitle}</h2>
      {status !== 'loading' || items.length ? <span className={styles.muted}>{text.vacanciesCount(formatCount(total, lang))}</span> : null}
    </header>

    <div className={styles.skillBar} aria-label={sm.title}>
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
            placeholder={sm.placeholder}
            value={skillInput}
            onFocus={() => setAcOpen(true)}
            onChange={event => { setSkillInput(event.target.value); setAcOpen(true) }}
            onKeyDown={event => {
              if (event.key === 'Enter' || event.key === ',') {
                event.preventDefault()
                addSkill(suggestions[0] && skillInput.trim() && suggestions[0].toLowerCase().startsWith(skillInput.trim().toLowerCase()) ? suggestions[0] : skillInput)
              } else if (event.key === 'Escape') {
                setAcOpen(false)
              }
            }}
          />
          {acOpen && suggestions.length > 0 && <ul className={styles.skillSuggestions} role="listbox">
            {suggestions.map(item => <li key={item}>
              <button type="button" onMouseDown={event => { event.preventDefault(); addSkill(item) }}>{item}</button>
            </li>)}
          </ul>}
        </div>
        <button type="button" className={styles.skillAddBtn} disabled={!skillInput.trim()} onClick={() => addSkill(skillInput)}>{sm.add}</button>
      </div>

      {skills.length > 0 ? <>
        <ul className={styles.skillChips} aria-label={sm.title}>
          {skills.map(skill => <li key={skill} className={styles.skillChip}>
            <span>{skillLabel(skill)}</span>
            <button type="button" aria-label={`Remove ${skill}`} onClick={() => removeSkill(skill)}>×</button>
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
        {(cityOptions.length > 0 || city) && place !== 'remote' && (
          <select className={styles.jobSelect} aria-label={text.cityLabel} value={city} onChange={event => setCity(event.target.value)}>
            <option value="">{text.allCities}</option>
            {cityOptions.map(item => <option key={item.city} value={item.city}>{cityName(item.city, lang)} ({formatNumber(item.count, lang)})</option>)}
          </select>
        )}
        <select className={styles.jobSelect} aria-label={text.formatLabel} value={workFormat} onChange={event => setWorkFormat(event.target.value)}>
          <option value="">{text.anyFormat}</option>
          {['office', 'hybrid', 'remote'].map(key => <option key={key} value={key}>{text.formats[key]}</option>)}
        </select>
        <select className={styles.jobSelect} aria-label={text.sourceLabel} value={source} onChange={event => setSource(event.target.value)}>
          <option value="">{text.allSources}</option>
          {SOURCES.map(key => <option key={key} value={key}>{SOURCE_NAMES[key]}</option>)}
        </select>
        <label className={styles.jobCheck}>
          <input type="checkbox" checked={hasSalary} onChange={event => setHasSalary(event.target.checked)} />
          <span>{text.withSalary}</span>
        </label>
      </div>
      {activeChips.length > 0 && <div className={styles.activeChips} aria-label={text.filtersBtn(activeChips.length)}>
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
    {!!items.length && <ul className={styles.jobs}>{items.map(job => {
      const salary = salaryText(job, lang, vacText)
      const matchedSkills = Array.isArray(job.matched_skills) ? job.matched_skills : []
      const missingSkills = Array.isArray(job.missing_skills) ? job.missing_skills : []
      const dateText = formatVacancyDate(job.published_at, lang, text)
      const locationTag = buildLocationTag(job, lang, text)
      const eligibilityTag = job.eligibility && job.eligibility !== 'kz' ? text.eligibility[job.eligibility] : ''
      return <li key={job.url}>
        <div className={styles.jobBody}>
          <div className={styles.jobRowTop}>
            <a className={styles.jobTitle} href={job.url} target="_blank" rel="noopener noreferrer"
              onClick={() => track('vacancy_opened', 'market', job.source)}>{job.title}</a>
          </div>
          {(job.company || (!profession && job.profession) || dateText) && <div className={styles.jobCompanyRow}>
            <span className={styles.jobCompanyMeta}>
              {job.company && <span className={styles.jobCompany}>{job.company}</span>}
              {!profession && job.profession && <span className={styles.jobProfession}>{name(job.profession)}</span>}
            </span>
            {dateText && <span className={styles.jobDate}>{dateText}</span>}
          </div>}
          <div className={styles.jobTags}>
            <span className={styles.jobTag}>{locationTag}</span>
            {eligibilityTag && <span className={styles.jobTagMuted}>{eligibilityTag}</span>}
            {salary && <span className={styles.jobSalaryTag}>{salary}</span>}
          </div>
          {useSkillMatching ? <div className={styles.jobMatchMeta}>
            {matchedSkills.length > 0 && <p className={styles.jobHave}>{vacText.have}: {matchedSkills.map(skillLabel).join(', ')}</p>}
            {job.matchable && missingSkills.length === 0
              ? <span className={styles.jobExact}>{vacText.nothingToLearn}</span>
              : missingSkills.length > 0 && <div className={styles.jobMissingRow}>
                  <span className={styles.jobMissingLabel}>{vacText.learn}:</span>
                  {missingSkills.slice(0, 6).map(skill => <span key={skill} className={styles.jobMissingBadge}>{skillLabel(skill)}</span>)}
                  {missingSkills.length > 6 && <span className={styles.jobMissingMore}>+{missingSkills.length - 6}</span>}
                </div>}
          </div> : (!!job.skills.length && <p className={styles.jobSkills}>{job.skills.map(skillLabel).join(', ')}</p>)}
        </div>
        <div className={styles.jobSide}>
          <span className={styles.jobSource}>{SOURCE_NAMES[job.source] || job.source}</span>
          <ApplyButton job={job} place={profession ? 'professions' : 'market'} />
        </div>
      </li>
    })}</ul>}
    {status === 'done' && !total && <p className={styles.muted}>{text.emptyFiltered}</p>}
    {items.length < total && <button type="button" className={styles.more} disabled={status === 'loading'}
      onClick={() => setPaging({ key: filterKey, offset: items.length })}>{status === 'loading' ? t.shell.loading : text.showMore(formatCount(Math.min(PAGE, total - items.length), lang))}</button>}
  </section>
}
