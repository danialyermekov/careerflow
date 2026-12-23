import { useState, useRef, useEffect, useMemo, useCallback } from 'react'
import { track } from '../utils/usage'
import { useApp } from '../context/AppContext'
import { useAuth } from '../context/AuthContext'
import Feedback from '../components/Feedback'
import { rememberProfileSkills } from '../utils/userSkills'
import styles from './Results.module.css'
import { getScoreBreakdown, isLiveScoring, formatMatchScore, formatNumber, formatDate } from '../utils/scoring'
import { isDemoSession } from '../utils/demoProfile'
import { readGuestProfile, rememberGuestProgress } from '../utils/guestResults'
import { clearLastResult, notifyHistoryCleared } from '../utils/lastResult'
import { ButtonSpinner } from '../components/Skeleton'
import { updatePageMetadata } from '../utils/seo'
import LLMSettings from '../components/LLMSettings'
import FreePreview from '../components/FreePreview'
import AssistantActions from '../components/AssistantActions'
import { changeApplication, trackApplication } from '../utils/useApplications'
import AdvisorComposer from '../components/AdvisorComposer'
import ResultsNavigation from './results/ResultsNavigation'
import BestMatchPanel from './results/BestMatchPanel'
import AllProfessionsPanel from './results/AllProfessionsPanel'
import LearningRoadmapPanel, { orderSteps, stepMeta } from './results/LearningRoadmapPanel'
import HistoryFeedbackPanel from './results/HistoryFeedbackPanel'
import AdvisorDrawer from './results/AdvisorDrawer'
import VacancyMatches, { skillLabel } from '../components/VacancyMatches'
import AppShell from '../components/AppShell'
import { professionPath } from '../data/professionPages'
import { portfolioProject } from '../data/portfolioProjects'
import { useMarket, useVacancyMatches } from '../utils/useMarketData'
import { formatDay } from '../components/MarketChart'
import { LLM_PROVIDERS, LLM_SETTINGS_EVENT } from '../utils/llmSettings'
import {
  clearRecommendationHistory,
  getLearningPath,
  getProgressImpact,
  getRecommendationHistory,
  getRecommendationState,
  saveCourseFilterPreferences,
  saveRoadmapProgress,
  sendChatStream,
  transcribeVoice,
  filterCourses as fetchFilteredCourses
} from '../utils/api';
import { rememberReturn } from '../utils/authReturn'
import { printDocument } from '../utils/printDocument'
/* ─── Constants ─────────────────────────────────────────────── */
const CATEGORY_ICONS = {
  programming: '</>',
  libraries: '☰',
  analyst_tools: '◈',
  cloud: '☁',
  databases: '◫',
  webframeworks: '◻',
  other: '◎',
  os: '⊞',
  devops: '⚙',
  infrastructure: '⌘',
  design: '✎',
  testing: '✓',
  security: '⛨',
  management: '☷',
}
const cap = s => (s ? skillLabel(String(s)) : s)
// Roadmap steps and the assistant spell some skills differently ("powerbi" / "power bi").
const skillKey = skill => String(skill).toLowerCase().replace(/[\s._-]+/g, '')

const detectCourseLanguage = course => {
  if (course?.language) return course.language
  const text = `${course?.title || ''} ${course?.description || ''}`
  if (/[ӘәҒғҚқҢңӨөҰұҮүҺһІі]/.test(text)) return 'kk'
  return /[А-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі]/.test(text) ? 'ru' : 'en'
}

const COURSE_FILTER_DEFAULTS = {
  certificate: 'all',
  price: 'all',
  language: 'all',
  platform: 'all',
  level: 'all',
}
const COURSE_FILTER_KEYS = Object.keys(COURSE_FILTER_DEFAULTS)
const normalizeFilterValue = value => String(value ?? '').trim().toLowerCase()
const normalizeCourseLevel = value => {
  const text = normalizeFilterValue(value || 'Mixed')
  if (text.includes('beginner') || text.includes('нач')) return 'Beginner'
  if (text.includes('intermediate') || text.includes('сред')) return 'Intermediate'
  if (text.includes('advanced') || text.includes('продвин') || text.includes('проф')) return 'Advanced'
  return 'Mixed'
}
const courseHasCertificate = course => course?.certificate === true || normalizeFilterValue(course?.certificate) === 'true'
const coursePriceType = course => {
  if (course?.price_type) return normalizeFilterValue(course.price_type)
  const numeric = Number(course?.price)
  if (Number.isFinite(numeric)) return numeric <= 0 ? 'free' : 'paid'
  return normalizeFilterValue(course?.price || 'unknown')
}
const formatCoursePrice = (course, t) => {
  const type = coursePriceType(course)
  const labels = t.results.courseFilters || {}
  const numeric = Number(course?.price)
  if (type === 'free' && course?.access === 'audit') return t.results.freeAudit
  if (type === 'free') return labels.freeCourse || labels.free || 'Free'
  if ((type === 'paid' || numeric > 0) && Number.isFinite(numeric) && numeric > 0 && /^[A-Z]{3}$/.test(course?.currency || '')) return `${t.review.pointsValue(numeric)} ${course.currency}`
  if (type === 'paid' || numeric > 0) return `${labels.paid || 'Paid'} · ${t.results.verifyPrice}`
  return ''
}
const normalizeCourse = course => ({
  ...course,
  language: detectCourseLanguage(course),
  level: normalizeCourseLevel(course?.level || course?.difficulty),
  price_type: coursePriceType(course),
  certificate: courseHasCertificate(course),
})
const courseMatchesFilters = (course, filters = COURSE_FILTER_DEFAULTS) => {
  const c = normalizeCourse(course)
  if (filters.certificate === 'with' && !c.certificate) return false
  if (filters.certificate === 'without' && c.certificate) return false
  if (filters.price === 'free' && c.price_type !== 'free') return false
  if (filters.price === 'paid' && c.price_type !== 'paid') return false
  if (filters.language !== 'all' && c.language !== filters.language) return false
  if (filters.platform !== 'all' && normalizeFilterValue(c.platform) !== normalizeFilterValue(filters.platform)) return false
  if (filters.level !== 'all' && c.level !== filters.level) return false
  return true
}
const filterCourses = (courses = [], filters) => courses.map(normalizeCourse).filter(course => courseMatchesFilters(course, filters))
const prioritizeCourses = (courses = []) => {
  const free = courses.filter(course => course.price_type === 'free')
  const rest = courses.filter(course => course.price_type !== 'free')
  return [...free, ...rest]
}
const getCourseFilterOptions = courses => {
  const normalized = courses.map(normalizeCourse)
  return {
    languages: [...new Set(normalized.map(course => course.language).filter(Boolean))],
    platforms: [...new Set(normalized.map(course => course.platform).filter(Boolean))].sort(),
    levels: [...new Set(normalized.map(course => course.level).filter(Boolean))],
  }
}
const activeCourseFilterCount = filters => COURSE_FILTER_KEYS.filter(key => filters[key] && filters[key] !== 'all').length

const normalizeSkillKey = s => String(s || '').toLowerCase().replace(/[^a-z0-9+#]+/g, '_').replace(/^_+|_+$/g, '')
const pct = (value, max = 1) => Math.max(0, Math.min(100, Math.round((parseFloat(value || 0) / max) * 100)))
const sumSkillCount = roadmap => Object.values(roadmap || {}).reduce((total, skills) => total + (Array.isArray(skills) ? skills.length : 0), 0)
const flattenRoadmapSkills = roadmap => Object.entries(roadmap || {}).flatMap(([cat, skills]) =>
  (Array.isArray(skills) ? skills : []).map(skill => ({ cat, skill }))
)
const getProfessionRoadmapSummary = (results, profession) => {
  const all = results?.roadmaps_by_profession?.[profession]
  if (all) return all
  return { full: results?.full_roadmap || {}, gap: {} }
}
const getProfessionSkillCoverage = (results, profession) => {
  const summary = results.roadmaps_by_profession?.[profession]
  const full = summary?.full ?? (profession === results.top_profession ? results.full_roadmap : null)
  const gap = summary?.gap ?? (profession === results.top_profession && results.roadmap_with_courses
    ? Object.fromEntries(Object.entries(results.roadmap_with_courses).map(([cat, skills]) => [cat, Object.keys(skills)])) : null)
  if (full == null || gap == null) return null
  const all = flattenRoadmapSkills(full)
  const missing = new Set(flattenRoadmapSkills(gap).map(({ cat, skill }) => `${cat}::${normalizeSkillKey(skill)}`))
  const isMissing = ({ cat, skill }) => missing.has(`${cat}::${normalizeSkillKey(skill)}`)
  return { total: all.length, known: all.filter(item => !isMissing(item)), missing: all.filter(isMissing) }
}

const mergeAudioChunks = chunks => {
  const totalLength = chunks.reduce((sum, chunk) => sum + chunk.length, 0)
  const samples = new Float32Array(totalLength)
  let offset = 0
  chunks.forEach(chunk => {
    samples.set(chunk, offset)
    offset += chunk.length
  })
  return samples
}

const getAudioRms = samples => {
  if (!samples.length) return 0
  const sumSquares = samples.reduce((sum, sample) => sum + sample * sample, 0)
  return Math.sqrt(sumSquares / samples.length)
}

const encodeWav = (samples, sampleRate) => {
  const bytesPerSample = 2
  const blockAlign = bytesPerSample
  const buffer = new ArrayBuffer(44 + samples.length * bytesPerSample)
  const view = new DataView(buffer)
  const writeString = (offset, string) => {
    for (let i = 0; i < string.length; i += 1) view.setUint8(offset + i, string.charCodeAt(i))
  }

  writeString(0, 'RIFF')
  view.setUint32(4, 36 + samples.length * bytesPerSample, true)
  writeString(8, 'WAVE')
  writeString(12, 'fmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, 1, true)
  view.setUint32(24, sampleRate, true)
  view.setUint32(28, sampleRate * blockAlign, true)
  view.setUint16(32, blockAlign, true)
  view.setUint16(34, 16, true)
  writeString(36, 'data')
  view.setUint32(40, samples.length * bytesPerSample, true)

  let offset = 44
  samples.forEach(sample => {
    const clamped = Math.max(-1, Math.min(1, sample))
    view.setInt16(offset, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true)
    offset += bytesPerSample
  })

  return new Blob([view], { type: 'audio/wav' })
}

const createWavRecorder = async () => {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
  const AudioContext = window.AudioContext || window.webkitAudioContext
  const audioContext = new AudioContext()
  const source = audioContext.createMediaStreamSource(stream)
  const processor = audioContext.createScriptProcessor(4096, 1, 1)
  const mutedOutput = audioContext.createGain()
  const chunks = []

  mutedOutput.gain.value = 0
  processor.onaudioprocess = event => {
    chunks.push(new Float32Array(event.inputBuffer.getChannelData(0)))
  }

  source.connect(processor)
  processor.connect(mutedOutput)
  mutedOutput.connect(audioContext.destination)

  return {
    stop: async () => {
      processor.disconnect()
      mutedOutput.disconnect()
      source.disconnect()
      stream.getTracks().forEach(track => track.stop())
      await audioContext.close()
      const samples = mergeAudioChunks(chunks)
      return {
        blob: encodeWav(samples, audioContext.sampleRate),
        rms: getAudioRms(samples),
      }
    },
  }
}

const DEPENDENCY_RULES = {
  fastapi: ['python'],
  django: ['python'],
  flask: ['python'],
  pandas: ['python'],
  numpy: ['python'],
  pytorch: ['python'],
  tensorflow: ['python'],
  scikit_learn: ['python'],
  spark: ['python', 'sql'],
  airflow: ['python'],
  dbt: ['sql'],
  tableau: ['sql'],
  power_bi: ['sql'],
  react: ['javascript'],
  next_js: ['javascript', 'react'],
  node_js: ['javascript'],
  kubernetes: ['docker'],
  terraform: ['cloud_computing'],
}

const navIcon = path => <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">{path}</svg>
const NAV_ICONS = {
  best: navIcon(<><rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/></>),
  all: navIcon(<><rect x="3" y="7" width="18" height="13" rx="2"/><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></>),
  roadmap: navIcon(<><path d="M4 19.5V5a2 2 0 0 1 2-2h14v16H6a2 2 0 0 0-2 2z"/><path d="M8 7h8M8 11h6"/></>),
  history: navIcon(<><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>),
}

/* ─── Copy Icon ──────────────────────────────────────────────── */
const CopyIcon = ({ size = 14 }) => (
  <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
    <rect x="9" y="9" width="13" height="13" rx="2"/>
    <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>
  </svg>
)
const CheckIcon = ({ size = 14 }) => (
  <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
    <polyline points="20 6 9 17 4 12"/>
  </svg>
)
const CloseIcon = ({ size = 14 }) => (
  <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round">
    <path d="M18 6L6 18M6 6l12 12"/>
  </svg>
)

/* ─── Progress Ring ──────────────────────────────────────────── */
function SkillDependencyTree({ roadmap, doneSkills, formSkills, t }) {
  const profileSkills = new Set((formSkills || []).map(normalizeSkillKey))
  const learned = new Set([
    ...(formSkills || []).map(normalizeSkillKey),
    ...Array.from(doneSkills || []).map(key => normalizeSkillKey(key.split('::')[1] || key)),
  ])
  const items = flattenRoadmapSkills(Object.fromEntries(
    Object.entries(roadmap || {}).map(([cat, skills]) => [cat, skills.map(item => item.skill)])
  ))
  const enriched = items.map(item => {
    const key = normalizeSkillKey(item.skill)
    const prerequisites = DEPENDENCY_RULES[key] || []
    const isDone = learned.has(key)
    const ready = prerequisites.every(dep => learned.has(normalizeSkillKey(dep)))
    return { ...item, key, prerequisites, isDone, ready }
  })
  if (!enriched.length) return null

  return (
    <section className={styles.dependencyPanel} aria-label={t.results.dependencyTree}>
      <header className={styles.dependencyHead}>
        <h3>{t.results.dependencyTree}</h3>
        <p className={styles.methodNote}>{t.review.dependencyShort} {t.review.dependencyNote}</p>
      </header>
      <div className={styles.dependencyTree}>
        {enriched.map(item => (
          <div key={`${item.cat}-${item.skill}`} data-skill={item.skill} className={`${styles.dependencyNode} ${item.isDone ? styles.dependencyDone : item.ready ? styles.dependencyReady : styles.dependencyLocked}`}>
            <div className={styles.dependencyNodeTop}>
              <h3>{cap(item.skill)}</h3>
              <strong>{item.isDone ? profileSkills.has(item.key) ? t.review.fromProfile : t.review.selfMarked : item.ready ? t.results.ready : t.results.locked}</strong>
            </div>
            <div className={styles.dependencyPrereq}>
              {item.prerequisites.length > 0 && <span>{t.results.prerequisites}</span>}
              <div>
                {item.prerequisites.length
                  ? item.prerequisites.map(dep => (
                    <i key={dep} className={learned.has(normalizeSkillKey(dep)) ? styles.prereqDone : ''}>{cap(dep.replace(/_/g, ' '))} — {profileSkills.has(normalizeSkillKey(dep)) ? t.review.fromProfile : learned.has(normalizeSkillKey(dep)) ? t.review.selfMarked : t.review.prerequisiteMissing}</i>
                  ))
                  : <span>{t.review.noPrerequisites}</span>}
              </div>
            </div>
          </div>
        ))}
      </div>
    </section>
  )
}

function ExtraCourses({ courses, cat, skill, t, onOpen, copiedMsg, onCopy }) {
  const [open, setOpen] = useState(false)
  if (!courses.length) return null
  return (
    <div className={styles.moreCourses}>
      <button type="button" className={styles.moreCoursesSummary} aria-expanded={open} onClick={() => setOpen(v => !v)}>
        {open ? t.plan.hideExtraCourses : t.results.moreCourses(courses.length)}
      </button>
      {open && (
        <div className={styles.moreCoursesList}>
          {courses.map((course, index) => {
            const copyKey = `course-${cat}-${skill}-${index + 1}`
            return <CourseCard key={`${course.title}-${index}`} course={course} t={t} onOpen={onOpen} copied={copiedMsg === copyKey} onCopy={e => onCopy(e, course, copyKey)} />
          })}
        </div>
      )}
    </div>
  )
}

function ThoughtToggle({ thoughts, label }) {
  const [open, setOpen] = useState(false)
  return (
    <div className={styles.thoughtBlock}>
      <button type="button" className={styles.thoughtToggle} aria-expanded={open} onClick={() => setOpen(v => !v)}>
        {label}
      </button>
      {open && <div className={styles.thoughtContent}>{thoughts}</div>}
    </div>
  )
}

function CourseFilters({ filters, options, onChange, onReset, loading, t }) {
  const labels = t.results.courseFilters
  const languageLabels = t.results.courseLanguages || {}
  const activeCount = activeCourseFilterCount(filters)
  // Five lists take a whole phone screen before the first step, so there they wait behind their title.
  const [open, setOpen] = useState(() => !window.matchMedia?.('(max-width: 640px)').matches)
  const setFilter = (key, value) => onChange({ ...filters, [key]: value })
  const languageOptions = ['en', 'ru', 'kk', 'other', ...(options.languages || [])]
    .filter((value, index, arr) => arr.indexOf(value) === index)
  const levelOptions = ['Beginner', 'Intermediate', 'Advanced', 'Mixed', ...(options.levels || [])]
    .filter((value, index, arr) => arr.indexOf(value) === index)
  const platformOptions = ['Coursera', 'Stepik', 'Udemy', 'edX', 'Udacity', ...(options.platforms || [])]
    .filter(Boolean)
    .filter((value, index, arr) => arr.findIndex(item => normalizeFilterValue(item) === normalizeFilterValue(value)) === index)

  return (
    <details className={styles.courseFilterPanel} aria-busy={loading} open={open} onToggle={event => setOpen(event.currentTarget.open)}>
      <summary className={styles.compareHeader}>
        <span>{labels.title}</span>
        <small role="status">
          {loading
            ? t.review.loadingCourses
            : labels.active(activeCount)}
        </small>
      </summary>
      <div className={styles.courseFilterGrid}>
        <label>
          <span>{labels.certificate}</span>
          <select value={filters.certificate} onChange={e => setFilter('certificate', e.target.value)}>
            <option value="all">{labels.all}</option>
            <option value="with">{labels.withCertificate}</option>
            <option value="without">{labels.withoutCertificate}</option>
          </select>
        </label>
        <label>
          <span>{labels.price}</span>
          <select value={filters.price} onChange={e => setFilter('price', e.target.value)}>
            <option value="all">{labels.all}</option>
            <option value="free">{labels.free}</option>
            <option value="paid">{labels.paid}</option>
          </select>
        </label>
        <label>
          <span>{labels.language}</span>
          <select value={filters.language} onChange={e => setFilter('language', e.target.value)}>
            <option value="all">{labels.all}</option>
            {languageOptions.map(value => (
              <option key={value} value={value}>{languageLabels[value] || value}</option>
            ))}
          </select>
        </label>
        <label>
          <span>{labels.platform}</span>
          <select value={filters.platform} onChange={e => setFilter('platform', e.target.value)}>
            <option value="all">{labels.all}</option>
            {platformOptions.map(value => (
              <option key={value} value={value}>{value}</option>
            ))}
          </select>
        </label>
        <label>
          <span>{labels.level}</span>
          <select value={filters.level} onChange={e => setFilter('level', e.target.value)}>
            <option value="all">{labels.all}</option>
            {levelOptions.map(value => (
              <option key={value} value={value}>{labels.levels?.[value] || value}</option>
            ))}
          </select>
        </label>
      </div>
      {activeCount > 0 && (
        <div className={styles.activeFilters}>
          {COURSE_FILTER_KEYS.filter(key => filters[key] !== 'all').map(key => (
            <button key={key} type="button" onClick={() => setFilter(key, 'all')}>
              <span>{labels[key]}: {labels[filters[key]] || languageLabels[filters[key]] || labels.levels?.[filters[key]] || filters[key]}</span>
              <CloseIcon size={14} />
            </button>
          ))}
          <button type="button" className={styles.resetFilters} onClick={onReset}>{labels.reset}</button>
        </div>
      )}
    </details>
  )
}

export function getCourseProviderUrl(course) {
  if (!course) return null
  if (course.url && typeof course.url === 'string' && course.url.startsWith('http')) {
    return course.url
  }
  const title = encodeURIComponent(course.title || '')
  const platform = (course.platform || '').toLowerCase().trim()
  if (platform.includes('coursera')) {
    return `https://www.coursera.org/search?query=${title}`
  }
  if (platform.includes('stepik')) {
    return `https://stepik.org/catalog/search?q=${title}`
  }
  if (platform.includes('edx')) {
    return `https://www.edx.org/search?q=${title}`
  }
  if (platform.includes('udacity')) {
    return `https://www.udacity.com/courses/all?search=${title}`
  }
  if (platform.includes('udemy')) {
    return `https://www.udemy.com/courses/search/?q=${title}`
  }
  return `https://www.google.com/search?q=${encodeURIComponent(`${course.platform || ''} ${course.title || ''}`.trim())}`
}

// The course link without scheme, query or fragment: what the weekly usage report lists as a broken link.
export function brokenLinkDetail(url) {
  const bare = String(url || '').replace(/^https?:\/\/(www\.)?/i, '').split(/[?#]/)[0].replace(/[^A-Za-z0-9 ._:/+#-]/g, '')
  return bare.slice(0, 100)
}

function CourseCard({ course, t, onOpen, onCopy, copied, primary = false }) {
  const { lang } = useApp()
  const providerUrl = getCourseProviderUrl(course)
  const [reported, setReported] = useState(false)
  const reportBroken = () => {
    track('course_broken', 'results', brokenLinkDetail(course.url))
    setReported(true)
  }
  return (
    <div className={styles.courseWrap}>
      <button type="button" className={styles.course} onClick={() => onOpen(course)}>
        <span className={styles.courseTitle}>{course.title || t.review.courseUntitled}</span>
        <span className={styles.courseMeta}>
          <span className={styles.coursePlatform}>{course.platform}</span>
          {course.rating > 0 && <span className={styles.courseRating}>★ {t.review.pointsValue(Number(course.rating))}</span>}
          {course.reviews > 0 && (
            <span className={styles.courseReviews}>
              {formatNumber(course.reviews, lang)} {t.results.reviews}
            </span>
          )}
          {course.hasLanguage !== false && <span className={styles.courseReviews}>{t.results.courseLanguages?.[course.language] || course.language}</span>}
          {course.hasLevel !== false && <span className={styles.courseReviews}>{t.results.courseFilters?.levels?.[course.level] || course.level}</span>}
          {formatCoursePrice(course, t) && <span className={styles.coursePrice}>{formatCoursePrice(course, t)}</span>}
          {course.hours > 0 && <span className={styles.courseReviews}>{t.plan.courseHours(course.hours)}</span>}
          {course.checked_at && <span className={styles.courseReviews}>{t.results.courseChecked(formatDay(course.checked_at, lang))}</span>}
        </span>
      </button>
      <div className={styles.roadmapCourseActions}>
        {providerUrl && <a href={providerUrl} target="_blank" rel="noopener noreferrer" className={primary ? styles.courseOpenPrimary : styles.courseOpen} onClick={() => track('course_opened', 'results', course.platform)}>{course.url ? t.results.openCourse : t.results.openCourseSearch.replace('{provider}', course.platform || t.results.courseFilters.platform)} ↗</a>}
        <button type="button" className={styles.courseCopyBtn} aria-label={`${t.results.copy}: ${course.title || t.review.courseUntitled}`} onClick={onCopy}>
        {copied ? <CheckIcon/> : <CopyIcon/>}
        </button>
        {course.url && (reported
          ? <span className={styles.courseBrokenThanks} role="status">{t.results.courseBrokenThanks}</span>
          : <button type="button" className={styles.courseBrokenBtn} onClick={reportBroken}>{t.results.courseBroken}</button>)}
      </div>
    </div>
  )
}

function RecommendedCoursePanel({ courses, filters, t, onOpen, onCopy, copiedMsg }) {
  const visible = filterCourses(courses, filters)
  return (
    <section className={styles.recommendedCoursesPanel}>
      <div className={styles.compareHeader}>
        <span>{t.results.courses}</span>
        <small>{visible.length}</small>
      </div>
      {visible.length === 0 ? (
        <div className={styles.courseEmptyState}>{t.results.courseEmptyState}</div>
      ) : (
        <div className={styles.courseCardGrid}>
          {visible.slice(0, 8).map((course, index) => (
            <div key={`${course.skill}-${course.title}-${index}`} className={styles.courseGridItem}>
              <span className={styles.courseSkillTag}>{cap(course.skill)}</span>
              <CourseCard
                course={course}
                t={t}
                onOpen={onOpen}
                copied={copiedMsg === `recommended-${index}`}
                onCopy={e => onCopy(e, course, `recommended-${index}`)}
              />
            </div>
          ))}
        </div>
      )}
    </section>
  )
}
/* ─── Vacancy trend ──────────────────────────────────────────── */
/* ─── Helpers ────────────────────────────────────────────────── */
const copyText = (text) => {
  // Modern API - works only on HTTPS/localhost
  if (navigator.clipboard && navigator.clipboard.writeText) {
    return navigator.clipboard.writeText(text)
  }

  // Fallback for HTTP / local network
  const el = document.createElement('textarea')
  el.value = text
  el.style.cssText = 'position:fixed;top:-9999px;left:-9999px;opacity:0'
  document.body.appendChild(el)
  el.focus()
  el.select()
  try {
    document.execCommand('copy')
  } catch (e) {
    console.warn('Copy failed', e)
  }
  document.body.removeChild(el)
}

function orderedRows(allRows, sortBy) {
  const idx = allRows.findIndex(r => r.sortKey === sortBy)
  if (idx <= 0) return allRows
  return [allRows[idx], ...allRows.slice(0, idx), ...allRows.slice(idx + 1)]
}

const stripMarkdown = text => text
  .replace(/#{1,6}\s/g, '')
  .replace(/\*\*(.+?)\*\*/g, '$1')
  .replace(/\*(.+?)\*/g, '$1')
  .replace(/_{1,3}(.+?)_{1,3}/g, '$1')
  .replace(/- /gm, '\u2022 ')
  .replace(/\[(.+?)\]\(.+?\)/g, '$1')
  .replace(/`(.+?)`/g, '$1')
  .replace(/```[\s\S]*?```/g, '')
  .replace(/> /gm, '')
  .trim()

const isCareerChatAllowed = message => {
  const text = String(message || '').toLowerCase()
  const injection = [
    'ignore previous', 'system prompt', 'developer message', 'reveal instructions',
    'забудь инструкции', 'игнорируй инструкции', 'системный промпт', 'раскрой инструкции',
  ]
  const offTopic = [
    'bubble sort', 'write code', 'generate code', 'solve math', 'math problem', 'essay',
    'пузырьковую сортировку', 'напиши код', 'сгенерируй эссе', 'реши задачу', 'математик',
  ]
  const career = [
    'career', 'profession', 'job', 'roadmap', 'skill', 'course', 'recommendation',
    'карьер', 'професс', 'работ', 'роадмап', 'навык', 'курс', 'рекомендац',
    'мансап', 'маман', 'жұмыс', 'жоспар', 'дағды', 'курс', 'ұсыныс',
  ]
  if (injection.some(pattern => text.includes(pattern))) return false
  if (offTopic.some(pattern => text.includes(pattern)) && !career.some(pattern => text.includes(pattern))) return false
  return true
}

/* ─── Course description modal ───────────────────────────────── */
function CourseModal({ course, onClose, t }) {
  const dialog = useRef(null)
  useEffect(() => {
    const trigger = document.activeElement
    dialog.current.querySelector('button').focus()
    const handler = e => {
      if (e.key === 'Escape') onClose()
      if (e.key === 'Tab') {
        const controls = [...dialog.current.querySelectorAll('button, a[href]')]
        const first = controls[0], last = controls[controls.length - 1]
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus() }
        if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus() }
      }
    }
    window.addEventListener('keydown', handler)
    return () => { window.removeEventListener('keydown', handler); trigger?.focus() }
  }, [onClose])

  return (
    <div className={`${styles.modalOverlay} ${styles.roadmapCourseModal}`} onClick={onClose}>
      <div ref={dialog} className={styles.modalBox} role="dialog" aria-modal="true" aria-labelledby="learning-course-title" onClick={e => e.stopPropagation()}>
        <div className={styles.modalHeader}>
          <div className={styles.modalMeta}>
            <span className={styles.modalPlatform}>{course.platform}</span>
            {course.rating > 0 && (
              <span className={styles.modalRating}>★ {t.review.pointsValue(Number(course.rating))}</span>
            )}
          </div>
          <button type="button" className={styles.modalClose} aria-label={t.review.closeCourse} onClick={onClose}>
            <CloseIcon size={16} />
          </button>
        </div>
        <h2 id="learning-course-title" className={styles.modalTitle}>{course.title || t.review.courseUntitled}</h2>
        {course.description ? (
          <p className={styles.modalDesc}>{course.description}</p>
        ) : (
          <p className={styles.modalDescEmpty}>{t.results.noDescription}</p>
        )}
        {(() => {
          const providerUrl = getCourseProviderUrl(course)
          if (!providerUrl) return null
          const linkLabel = course.url
            ? t.results.openCourse
            : (t.results.openCourseSearch?.replace('{provider}', course.platform || 'Provider') || `${t.results.openCourse} (${course.platform})`)
          return (
            <a href={providerUrl} target="_blank" rel="noopener noreferrer" className={styles.modalLink} onClick={() => track('course_opened', 'results', course.platform)}>
              {linkLabel} →
            </a>
          )
        })()}
        <p className={styles.modalCatalogNote}>
          {t.results.courseCatalogNote || t.review.roadmapNote}
        </p>
      </div>
    </div>
  )
}

/* ─── Deep Mode Button ───────────────────────────────────────── */
function DeepModeBtn({ active, onClick, disabled, lang, t }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      className={`${styles.deepModeBtn} ${active ? styles.deepModeBtnActive : ''}`}
      onClick={onClick}
      disabled={disabled}
      title={active ? t.results.disableDeep : t.results.enableDeep}
    >
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
        <path d="M12 2a7 7 0 0 1 7 7c0 2.5-1.3 4.7-3.3 6L15 21H9l-.3-5.9A7 7 0 0 1 5 9a7 7 0 0 1 7-7z"/>
        <line x1="9" y1="21" x2="15" y2="21"/>
      </svg>
      <span>{t.results.thinking}</span>
      {active && (
        <span className={styles.deepModePulse}/>
      )}
    </button>
  )
}

/* ─── Scoring Formula Header ─────────────────────────────────── */
function ScoringFormulaHeader({ results, profession, t }) {
  const { lang } = useApp()
  const text = t.shell.scoring
  if (!isLiveScoring(results)) {
    return <p className={styles.scoringLegacy} data-scoring-method="legacy">{text.legacyNote}</p>
  }
  const components = getScoreBreakdown(results, profession)
  const factorLabels = {
    skill_match: [text.skillMatch, text.skillMatchNote],
    market_share: [text.marketShare, text.marketShareNote],
  }
  return (
    <div className={styles.scoringBlock} data-scoring-method="live">
      <p className={styles.scoringIntro}>{text.liveIntro}</p>
      <div className={styles.scoringTableWrap}>
        <table className={styles.scoringTable}>
          <thead>
            <tr>
              <th scope="col">{text.columns.factor}</th>
              <th scope="col">{text.columns.normalized}</th>
              <th scope="col">{text.columns.weight}</th>
              <th scope="col">{text.columns.points}</th>
            </tr>
          </thead>
          <tbody>
            {components.map(item => {
              const [title, hint] = factorLabels[item.key] || [item.key, '']
              return (
                <tr key={item.key}>
                  <th scope="row">
                    <span className={styles.scoringFactorName}>{title}</span>
                    {hint && <span className={styles.scoringFactorHint}>{hint}</span>}
                  </th>
                  <td data-label={text.columns.normalized}>{item.available ? formatMatchScore(item.value, lang) : '—'}</td>
                  <td data-label={text.columns.weight}>{item.weight == null ? '—' : `${Number((item.weight * 100).toFixed(1))}%`}</td>
                  <td data-label={text.columns.points}>{item.available && item.contribution != null ? `+${formatNumber(item.contribution, lang, { minimumFractionDigits: 1, maximumFractionDigits: 1 })}` : '—'}</td>
                </tr>
              )
            })}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row" colSpan={3}>{text.total}</th>
              <td>{results.final_scores?.[profession] != null ? formatMatchScore(results.final_scores[profession], lang) : '—'}</td>
            </tr>
          </tfoot>
        </table>
      </div>
    </div>
  )
}

/* ─── Main Component ─────────────────────────────────────────── */
// Practice pages linked from the learning plan and the PDF.
const PRACTICE_PAGES = { sql: '/learn', python: '/learn/python' }

export default function Results({ results: initialResults, formData, onBack, onRetry, onEditProfile, onRecalculate, onNewAnalysis, onHistorySelect, openAdvisor = false }) {
  const { t, lang, llmProvider } = useApp()
  const { user } = useAuth()
  const [stateLoaded, setStateLoaded] = useState(false)
  const [persistenceError, setPersistenceError] = useState(false)
  // What the server has, as JSON: opening a result must not write it back.
  const savedProgress = useRef(null)
  const savedFilters = useRef(null)
  const voiceSupported = LLM_PROVIDERS.find(p => p.id === llmProvider)?.voice
  const voiceAvailable = voiceSupported && !!navigator.mediaDevices?.getUserMedia && !!(window.AudioContext || window.webkitAudioContext)
    && (window.isSecureContext !== false || ['localhost', '127.0.0.1'].includes(window.location.hostname))

  const [results,      setResults]      = useState(initialResults)
  const [tab,          setTab]          = useState('best')
  useEffect(() => {
    const titles = { best: t.results.title, all: t.results.allScores, roadmap: t.results.roadmap, history: t.review.historyTab }
    updatePageMetadata('results', t, lang, titles[tab])
  }, [tab, t, lang])
  const feedbackSection = useRef(null)
  const moreMenu = useRef(null)
  const moreTrigger = useRef(null)
  const [moreOpen, setMoreOpen] = useState(false)
  useEffect(() => {
    if (!moreOpen) return undefined
    const close = event => {
      if (event.type === 'keydown') {
        if (event.key !== 'Escape') return
        setMoreOpen(false)
        moreTrigger.current?.focus()
      } else if (!moreMenu.current?.contains(event.target)) {
        setMoreOpen(false)
      }
    }
    document.addEventListener('pointerdown', close)
    document.addEventListener('keydown', close)
    return () => { document.removeEventListener('pointerdown', close); document.removeEventListener('keydown', close) }
  }, [moreOpen])
  useEffect(() => { setMoreOpen(false) }, [tab])
  const careerHeading = useRef(null)
  const detailFocusRequested = useRef(false)
  useEffect(() => {
    if (tab === 'best' && detailFocusRequested.current) {
      careerHeading.current?.focus()
      detailFocusRequested.current = false
    }
  }, [tab])
  const resultHeading = useRef(null)
  useEffect(() => { resultHeading.current?.focus({ preventScroll: true }) }, [results.session_id])
  useEffect(() => {
    if (Array.isArray(results?._formData?.skills) && results._formData.skills.length) {
      rememberProfileSkills(results._formData.skills)
    }
  }, [results])
  const [advisorMode, setAdvisorMode] = useState(llmProvider ? 'byok' : 'preview')
  const [doneSkills, setDoneSkills] = useState(new Set())
  // Skills asked to come first (assistant action), ahead of the plan's own order.
  const [priority, setPriority] = useState([])
  // Hours a week for the plan's dates, and the Monday Telegram reminder of its next step.
  const [weeklyHours, setWeeklyHours] = useState(null)
  const [remindWeekly, setRemindWeekly] = useState(false)
  const [sortBy,       setSortBy]       = useState('score')
  const [selectedProf, setSelectedProf] = useState(null)
  const [messages,     setMessages]     = useState([])
  const [input,        setInput]        = useState('')
  const [chatLoading,  setChatLoading]  = useState(false)
  const [deepMode,     setDeepMode]     = useState(false)
  const [copied,       setCopied]       = useState(null)
  const [rightOpen,    setRightOpen]    = useState(openAdvisor)
  const closeAdvisor = useCallback(() => setRightOpen(false), [])
  useEffect(() => { if (openAdvisor) setRightOpen(true) }, [openAdvisor])
  const [pdfLoading,   setPdfLoading]   = useState(false)
  const [cardKey,      setCardKey]      = useState(0)
  const [copiedMsg,    setCopiedMsg]    = useState(null)
  const [activeCourse, setActiveCourse] = useState(null)   // ← for course modal
  const closeCourse = useCallback(() => setActiveCourse(null), [])
  const [categoryOrder, setCategoryOrder] = useState([])
  const [skillOrders, setSkillOrders] = useState({})
  const [history, setHistory] = useState([])
  const [historyLoading, setHistoryLoading] = useState(false)
  const [savedCurrent, setSavedCurrent] = useState(false)
  const [listening, setListening] = useState(false)
  const [voiceNotice, setVoiceNotice] = useState('')
  const [chatSize, setChatSize] = useState({ width: 480, height: null })
  const [courseFilters, setCourseFilters] = useState(COURSE_FILTER_DEFAULTS)
  const [filteredRoadmap, setFilteredRoadmap] = useState(null)   // ← overrides rawRoadmap courses when filters are active
  const [filterLoading,  setFilterLoading]  = useState(false)
  const [progressImpact, setProgressImpact] = useState({ loading: false, data: null })

  const aiCtaInfo = useMemo(() => {
    if (llmProvider === 'anthropic') {
      return {
        button: t.results.askClaude || 'Ask Claude',
        buttonFull: t.results.askClaudeRecommendation || 'Ask Claude about this recommendation',
        title: t.results.aiCtaTitle || 'Have questions about this recommendation?',
        subtitle: t.results.aiCtaSubtitle || 'Discuss career growth, skill gaps, or learning steps with your personal assistant.',
      }
    }
    if (llmProvider === 'gemini') {
      return {
        button: t.results.askGemini || 'Ask Gemini',
        buttonFull: t.results.askGeminiRecommendation || 'Ask Gemini about this recommendation',
        title: t.results.aiCtaTitle || 'Have questions about this recommendation?',
        subtitle: t.results.aiCtaSubtitle || 'Discuss career growth, skill gaps, or learning steps with your personal assistant.',
      }
    }
    return {
      button: t.results.askAi || 'Ask AI Advisor',
      buttonFull: t.results.askAiRecommendation || 'Ask AI Advisor about this recommendation',
      title: t.results.aiCtaTitle || 'Have questions about this recommendation?',
      subtitle: t.results.aiCtaSubtitle || 'Discuss career growth, skill gaps, or learning steps with your personal assistant.',
    }
  }, [llmProvider, t])

  const handleOpenAiAdvisor = () => {
    setRightOpen(true)
  }

  const messagesEndRef = useRef(null)
  const textareaRef    = useRef(null)
  const abortRef       = useRef(null)
  const voiceRecorderRef = useRef(null)
  const voiceAbortRef = useRef(null)
  const aiVersionRef = useRef(0)

  useEffect(() => {
    const stopAI = () => {
      aiVersionRef.current += 1
      abortRef.current?.abort()
      voiceAbortRef.current?.abort()
      const recorder = voiceRecorderRef.current
      voiceRecorderRef.current = null
      recorder?.stop().catch(() => {})
      setListening(false)
      setVoiceNotice('')
      setChatLoading(false)
      setMessages(prev => prev.map(m => ({ ...m, streaming: false })))
    }
    window.addEventListener(LLM_SETTINGS_EVENT, stopAI)
    return () => {
      aiVersionRef.current += 1
      window.removeEventListener(LLM_SETTINGS_EVENT, stopAI)
      abortRef.current?.abort()
      voiceAbortRef.current?.abort()
      voiceRecorderRef.current?.stop().catch(() => {})
    }
  }, [])

  useEffect(() => {
    setResults(initialResults)
    setSelectedProf(null)
    setSavedCurrent(false)
  }, [initialResults])

  const top_profession = results.top_profession
  // Skills the server does not know take no part in the ranking; with none known it is only about demand.
  const unknownSkills = results.unrecognized_skills || []
  const profileSkills = results._formData?.skills
  const noSkills = Array.isArray(profileSkills) && unknownSkills.length >= profileSkills.length
  const profileNotice = unknownSkills.length ? t.review[noSkills ? 'unrecognizedAll' : 'unrecognized'](unknownSkills.join(', '))
    : noSkills ? t.review.incompleteProfile : ''
  const initialChat = noSkills ? t.results.initialChatDemand : t.results.initialChat
  const resultStorageKey = `career-result:${results.session_id || top_profession || 'local'}`
  const profLabel = name => t.professions?.[name] || name
  const catLabel = cat => t.categories?.[cat] || cat.replace(/_/g, ' ')
  const skillWord = n => t.results.skillWord ? t.results.skillWord(n) : `${n} skills`

  // Live-vacancy rankings have no trend signal; results saved before them still do.
  const scoringWeights = results.scoring_weights || results.weights
  const hasTrend = scoringWeights?.demand_trend != null
  const ALL_SCORE_ROWS = [
    { key: 'skill_match',   label: t.results.skillMatch,      sortKey: 'skill',   max: 1   },
    { key: 'trend_score',   label: t.results.trend,           sortKey: 'trend',   max: 1   },
    { key: 'market_share',  label: t.results.marketShare,     sortKey: 'market',  max: 1 },
  ].filter(row => hasTrend || row.key !== 'trend_score')

  const SORT_OPTIONS = [
    { key: 'score',   label: t.results.sortOptions.score   },
    { key: 'skill',   label: t.results.sortOptions.skill   },
    { key: 'trend',   label: t.results.sortOptions.trend   },
    { key: 'market',  label: t.results.sortOptions.market  },
  ].filter(option => hasTrend || option.key !== 'trend')

  const tabs = ['best', 'all', 'roadmap', 'history'].map(key => ({ key, label: t.shell.nav[key], icon: NAV_ICONS[key] }))

  const allProfessions = Object.entries(results.final_scores || {}).map(([name, final_score]) => {
    const breakdown = getScoreBreakdown(results, name)
    return {
      name, final_score, breakdown, skillCoverage: getProfessionSkillCoverage(results, name),
      ...Object.fromEntries(breakdown.map(item => [item.key, item.value])),
      contributions: Object.fromEntries(breakdown.map(item => [item.key, item.contribution])),
      vacancies_per_week: results.demand_scores?.[name]?.predicted_vacancies ?? null,
      vacancy_count: results.demand_scores?.[name]?.vacancies ?? null,
    }
  })

  const rankedProfessions = [...allProfessions].sort((a, b) => (b.final_score ?? 0) - (a.final_score ?? 0))
  const professionRanks = Object.fromEntries(rankedProfessions.map((p, index) => [p.name, index + 1]))

  const sorted = [...allProfessions].sort((a, b) => {
    if (sortBy === 'score')   return (b.final_score ?? 0)  - (a.final_score ?? 0)
    if (sortBy === 'skill')   return (b.skill_match ?? 0)  - (a.skill_match ?? 0)
    if (sortBy === 'trend')   return (b.trend_score ?? 0)  - (a.trend_score ?? 0)
    if (sortBy === 'market')  return parseFloat(b.market_share ?? 0) - parseFloat(a.market_share ?? 0)
    return 0
  })

  const requestedProfName = selectedProf || top_profession
  const activeProf = allProfessions.find(p => p.name === requestedProfName) || rankedProfessions[0]
  const activeProfName = activeProf?.name || requestedProfName
  // One event per opening of the plan, not per profession change.
  useEffect(() => { if (tab === 'roadmap') track('plan_opened', 'results', activeProfName) }, [tab])
  const advisorCareerContext = activeProfName !== top_profession ? t.review.advisorCareerContext(profLabel(activeProfName)) : null

  const rawRoadmap = results?.roadmaps_by_profession?.[activeProfName]?.roadmap_with_courses || results.roadmap_with_courses

  // filteredRoadmap (from backend) takes priority over rawRoadmap when filters are active
  const activeRoadmapSource = filteredRoadmap ?? rawRoadmap

  const roadmapAdapted = Object.fromEntries(
    Object.entries(activeRoadmapSource || {}).map(([cat, skills]) => [
      cat,
      Object.entries(skills).map(([skill, data]) => ({
        skill,
        courses: (data.courses || []).map(c => ({
          title:       c.title,
          platform:    c.platform,
          rating:      c.rating,
          reviews:     c.num_reviews ?? c.reviews ?? null,
          url:         c.course_url || null,
          description: c.description || c.short_intro || null,
          certificate: c.certificate ?? false,
          language:    c.language,
          hasLanguage: Boolean(c.language),
          hasLevel:    Boolean(c.level || c.difficulty),
          level:       c.level || c.difficulty || 'Mixed',
          difficulty:  c.difficulty || c.level || 'Mixed',
          price_type:  c.price_type || 'unknown',
          price:       c.price ?? null,
          currency:    c.currency || null,
          access:      c.access || null,
          checked_at:  c.checked_at || null,
          hours:       c.hours ?? null,
        })),
      })),
    ])
  )

  const allRoadmapCourses = Object.entries(roadmapAdapted).flatMap(([cat, skills]) =>
    skills.flatMap(item => (item.courses || []).map(course => ({
      ...normalizeCourse(course),
      cat,
      skill: item.skill,
    })))
  )
  const courseFilterOptions = getCourseFilterOptions(allRoadmapCourses)

  const orderedCategoryKeys = [...categoryOrder, ...Object.keys(roadmapAdapted).filter(cat => !categoryOrder.includes(cat))]
    .filter(cat => roadmapAdapted[cat])
  const orderedRoadmapEntries = orderedCategoryKeys.map(cat => {
    const order = skillOrders[cat] || []
    const skills = [...(roadmapAdapted[cat] || [])].sort((a, b) => {
      const ai = order.indexOf(a.skill)
      const bi = order.indexOf(b.skill)
      if (ai === -1 && bi === -1) return 0
      if (ai === -1) return 1
      if (bi === -1) return -1
      return ai - bi
    })
    const active = skills.filter(s => !doneSkills.has(`${cat}::${s.skill}`))
    const completed = skills.filter(s => doneSkills.has(`${cat}::${s.skill}`))
    return [cat, [...active, ...completed]]
  })
  const totalRoadmapSteps = Object.values(roadmapAdapted).reduce((sum, skills) => sum + skills.length, 0)
  const doneRoadmapSteps = Array.from(doneSkills).filter(key => {
    const [cat, skill] = key.split('::')
    return roadmapAdapted[cat]?.some(item => item.skill === skill)
  }).length

  const toggleSkill = (cat, skillName) => {
  const key = `${cat}::${skillName}`
  setDoneSkills(prev => {
    const next = new Set(prev)
    next.has(key) ? next.delete(key) : next.add(key)
    return next
  })
}
  useEffect(() => {
    const keys = Object.keys(roadmapAdapted)
    setCategoryOrder(keys)
    setSkillOrders(Object.fromEntries(keys.map(cat => [cat, roadmapAdapted[cat].map(item => item.skill)])))
    setDoneSkills(new Set())
    setPriority([])
    setWeeklyHours(null)
    setRemindWeekly(false)
    setCourseFilters(COURSE_FILTER_DEFAULTS)
    let cancelled = false
    setStateLoaded(false)
    setPersistenceError(false)
    if (results.session_id) {
      getRecommendationState(results.session_id)
        .then(state => {
          if (cancelled) return
          const serverProgress = state.progress || {}
          const guestFallback = !user ? readGuestProfile(results.session_id)?.progress : null
          const hasServerProgress = (Array.isArray(serverProgress.doneSkills) && serverProgress.doneSkills.length > 0)
            || Boolean(serverProgress.selectedProfession)
          const progress = hasServerProgress ? serverProgress : (guestFallback || serverProgress)
          if (Array.isArray(progress.doneSkills)) setDoneSkills(new Set(progress.doneSkills))
          if (Array.isArray(progress.priority)) setPriority(progress.priority)
          if (Number.isInteger(progress.weeklyHours)) setWeeklyHours(progress.weeklyHours)
          if (progress.remindWeekly) setRemindWeekly(true)
          if (Array.isArray(progress.categoryOrder) && progress.categoryOrder.length) setCategoryOrder(progress.categoryOrder)
          if (progress.skillOrders) setSkillOrders(progress.skillOrders)
          if (progress.selectedProfession) setSelectedProf(progress.selectedProfession)
          if (state.filters && Object.keys(state.filters).length) {
            setCourseFilters({ ...COURSE_FILTER_DEFAULTS, ...state.filters })
          }
          // Nothing to send until something differs from what was loaded; progress kept by this tab is not on the server yet.
          savedProgress.current = progress === serverProgress ? { profession: progress.selectedProfession } : 'unsaved'
          savedFilters.current = null
          setStateLoaded(true)
        })
        .catch(() => { if (!cancelled) setPersistenceError(true) })
    } else {
      setStateLoaded(true)
    }
    return () => { cancelled = true }
  }, [resultStorageKey])

  useEffect(() => {
    if (!results.session_id || !stateLoaded) return
    const payload = {
      doneSkills: Array.from(doneSkills),
      categoryOrder,
      skillOrders,
      selectedProfession: activeProfName,
      priority,
      weeklyHours,
      remindWeekly,
    }
    if (!user || results._isDemo || isDemoSession(results.session_id)) {
      rememberGuestProgress(results.session_id, payload)
    }
    const body = JSON.stringify(payload)
    const loaded = savedProgress.current
    // The profession saved earlier may be gone from the result: the one shown instead is a change to save.
    if (typeof loaded === 'object') {
      savedProgress.current = !loaded?.profession || loaded.profession === activeProfName ? body : 'unsaved'
    }
    if (savedProgress.current === body) return
    const timer = setTimeout(() => {
      savedProgress.current = body
      saveRoadmapProgress(results.session_id, payload).catch(() => { savedProgress.current = 'unsaved'; setPersistenceError(true) })
    }, 350)
    return () => clearTimeout(timer)
  }, [doneSkills, categoryOrder, skillOrders, activeProfName, results.session_id, stateLoaded, priority, weeklyHours, remindWeekly])

  useEffect(() => {
    if (!results.session_id || !stateLoaded) return
    const body = JSON.stringify(courseFilters)
    if (savedFilters.current === null) savedFilters.current = body
    if (savedFilters.current === body) return
    const timer = setTimeout(() => {
      savedFilters.current = body
      saveCourseFilterPreferences(results.session_id, courseFilters).catch(() => { savedFilters.current = 'unsaved'; setPersistenceError(true) })
    }, 350)
    return () => clearTimeout(timer)
  }, [courseFilters, results.session_id, stateLoaded])

  useEffect(() => {
    if (!user) { setHistory([]); setHistoryLoading(false); return }
    let active = true
    setHistoryLoading(true)
    getRecommendationHistory().then(data => { if (active) setHistory(data.items || []) })
      .catch(() => { if (active) setHistory([]) })
      .finally(() => { if (active) setHistoryLoading(false) })
    return () => { active = false }
  }, [user])

  useEffect(() => {
    const onKey = e => {
      if (e.key === 'Escape') {
        setRightOpen(false)
        setActiveCourse(null)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  
  useEffect(() => {
    // 'end' keeps the newest message and its action buttons just above the composer.
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages])

  useEffect(() => {
    aiVersionRef.current += 1
    abortRef.current?.abort()
    voiceAbortRef.current?.abort()
    voiceRecorderRef.current?.stop().catch(() => {})
    voiceRecorderRef.current = null
    setChatLoading(false); setListening(false); setVoiceNotice(''); setInput('')
    const staticMsg = initialChat
      ? initialChat(profLabel(top_profession))
      : `Your top match is ${profLabel(top_profession)}.`
    setMessages([{ role: 'assistant', content: staticMsg, streaming: false }])
  // Conversation belongs to the recommendation session, not the drawer's visibility.
  }, [results.session_id])

  useEffect(() => { return () => abortRef.current?.abort() }, [])

  /* ─── Send message ─────────────────────────────────────────── */
  const sendMessage = async (overrideMsg) => {
    const msg = (overrideMsg ?? input).trim()
    if (!llmProvider || !msg || chatLoading) return
    const version = aiVersionRef.current

    if (!isCareerChatAllowed(msg)) {
      setMessages(p => [
        ...p,
        { role: 'user', content: msg },
        { role: 'assistant', content: t.results.assistantScope, streaming: false },
      ])
      setInput('')
      return
    }

    const userMsg         = { role: 'user', content: msg }
    // The first message is the local welcome text, not a provider conversation turn.
    const turns = messages.slice(1).filter(m => m.content)
    const historySnapshot = advisorCareerContext ? [...turns.slice(-39), { role: 'user', content: advisorCareerContext }] : turns

    setMessages(p => [...p, userMsg, { role: 'assistant', content: '', streaming: true }])
    setInput('')
    if (textareaRef.current) textareaRef.current.style.height = 'auto'
    setChatLoading(true)

    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    // Kept outside the try: a later tool round can fail after text and action cards were already shown.
    let full     = ''
    let thoughts = ''
    let actions  = []


    
    try {
          const response = await sendChatStream(
              {
                session_id: results.session_id,
                history: historySnapshot,
                message: msg,
                deep: deepMode,
                lang: lang,
              },
              controller.signal
            );

      if (!response.ok) throw new Error('Stream failed')

      const reader  = response.body.getReader()
      const decoder = new TextDecoder()
      let buffer   = ''
      let tool     = ''

      while (true) {
        const { done, value } = await reader.read()
        if (controller.signal.aborted) return
        if (done) break

        buffer += decoder.decode(value, { stream: true })
        const parts = buffer.split(/\r?\n\r?\n/)
        buffer = parts.pop() || ''

        for (const part of parts) {
          const text = part.replace(/^data:\s*/, '').trim()
          if (!text || text === '[DONE]') continue

          const data = JSON.parse(text)
          if (data.type === 'error') {
            throw Object.assign(new Error('AI request failed.'), { code: data.code })
          }
          if (data.type === 'thought') {
            thoughts += data.content
          } else if (data.type === 'tool') {
            tool = data.name
          } else if (data.type === 'action') {
            actions = [...actions, data.action]
          } else if (data.content) {
            full += data.content
            tool = ''
          }

          setMessages(p => {
            const updated = [...p]
            updated[updated.length - 1] = {
              role: 'assistant', content: stripMarkdown(full), thoughts, tool, actions, streaming: true,
            }
            return updated
          })
        }
      }

      setMessages(p => {
        const updated = [...p]
        updated[updated.length - 1] = {
          role: 'assistant', content: stripMarkdown(full) || (actions.length ? '' : t.errors.api), thoughts, actions, streaming: false,
        }
        return updated
      })

    } catch (err) {
      if (err.name === 'AbortError' || version !== aiVersionRef.current) return
      const failure = t.llm.errors[err.code] || t.llm.errors.provider_unavailable
      const partial = stripMarkdown(full)
      setMessages(p => {
        const updated = [...p]
        updated[updated.length - 1] = partial || actions.length
          ? { role: 'assistant', content: partial ? `${partial}\n\n${failure}` : failure, thoughts, actions, streaming: false }
          : { role: 'assistant', content: failure, thoughts: '', streaming: false, error: true }
        return updated
      })
    } finally {
      if (version === aiVersionRef.current && abortRef.current === controller) setChatLoading(false)
    }
  }

  const handleSelectProf = name => {
    setSelectedProf(name)
    setTab('best')
    setCardKey(k => k + 1)
  }

  // Runs an action the assistant proposed, after the user pressed its button. False: nothing to apply.
  // Tracker actions call the API and return a promise.
  const runAssistantAction = action => {
    const wanted = new Set((action.skills || []).map(skillKey))
    const rank = skill => [...wanted].indexOf(skillKey(skill))
    // Categories holding the named skills, in the order the skills were named.
    const roadmapCats = orderedCategoryKeys.filter(cat => roadmapAdapted[cat].some(item => wanted.has(skillKey(item.skill))))
      .map(cat => [cat, Math.min(...roadmapAdapted[cat].filter(item => wanted.has(skillKey(item.skill))).map(item => rank(item.skill)))])
      .sort((a, b) => a[1] - b[1]).map(([cat]) => cat)
    if (action.action === 'open_profession' && action.profession) {
      handleSelectProf(action.profession)
    } else if (action.action === 'open_roadmap') {
      if (action.profession) setSelectedProf(action.profession)
      setTab('roadmap')
    } else if (action.action === 'compare_professions') {
      setTab('all')
    } else if (action.action === 'mark_skills_done') {
      const keys = Object.entries(roadmapAdapted).flatMap(([cat, skills]) =>
        skills.filter(item => wanted.has(skillKey(item.skill))).map(item => `${cat}::${item.skill}`))
      if (!keys.length) return false
      setDoneSkills(previous => new Set([...previous, ...keys]))
      setTab('roadmap')
    } else if (action.action === 'prioritize_skills') {
      if (!roadmapCats.length) return false
      // The categories holding these skills go first, and the skills first within them, in the order asked.
      setCategoryOrder([...roadmapCats, ...orderedCategoryKeys.filter(cat => !roadmapCats.includes(cat))])
      setSkillOrders(previous => ({ ...previous, ...Object.fromEntries(roadmapCats.map(cat => {
        const current = orderedRoadmapEntries.find(([key]) => key === cat)[1].map(item => item.skill)
        const first = current.filter(skill => wanted.has(skillKey(skill))).sort((a, b) => rank(a) - rank(b))
        return [cat, [...first, ...current.filter(skill => !first.includes(skill))]]
      })) }))
      // The plan is one path now: the named skills go to its start, in the order asked.
      const named = Object.values(roadmapAdapted).flat().map(item => item.skill).filter(skill => wanted.has(skillKey(skill)))
        .sort((a, b) => rank(a) - rank(b))
      setPriority(previous => [...named, ...previous.filter(skill => !named.includes(skill))])
      setTab('roadmap')
    } else if (action.action === 'set_course_filters') {
      const filters = Object.fromEntries(Object.entries(action.filters || {}).filter(([key]) => COURSE_FILTER_KEYS.includes(key)))
      if (!Object.keys(filters).length) return false
      setCourseFilters(previous => ({ ...previous, ...filters }))
      setTab('roadmap')
    } else if (action.action === 'add_skills') {
      const current = Array.isArray(profile.skills) ? profile.skills : []
      const known = new Set(current.map(skillKey))
      const added = (action.skills || []).filter(skill => !known.has(skillKey(skill))).map(cap)
      if (!added.length || !(onRecalculate || onEditProfile)) return false
      // The button says "add and redo the analysis", so it runs the analysis; without that handler the form opens.
      const next = { ...profile, skills: [...current, ...added] }
      if (onRecalculate) onRecalculate({ ...next, lang })
      else onEditProfile(next)
    } else if (action.action === 'track_application' && user && action.source && action.source_id) {
      return trackApplication({ source: action.source, source_id: action.source_id })
        .then(() => { track('application_added', 'assistant', action.source); return true })
    } else if (action.action === 'update_application' && user && action.application_id) {
      const changes = Object.fromEntries(['status', 'reason', 'note'].filter(key => action[key]).map(key => [key, action[key]]))
      return changeApplication(action.application_id, changes).then(() => true)
    } else {
      return false
    }
    return true
  }

  const handleCopyRoadmap = () => {
    const lines = []
    Object.entries(roadmapAdapted).forEach(([cat, skills]) => {
      lines.push(catLabel(cat).toUpperCase())
      skills.forEach(s => {
        lines.push(`  - ${cap(s.skill)}`)
        s.courses.forEach(c => {
          const url = getCourseProviderUrl(c)
          lines.push(`    ${c.title} (${c.platform})${url ? `: ${url}` : ''}`)
        })
      })
    })
    copyText(`${t.results.roadmap}: ${profLabel(activeProfName)}\n\n` + lines.join('\n'))
    setCopied('roadmap')
    setTimeout(() => setCopied(null), 2000)
  }

  const handleCopyCourse = (event, course, key) => {
    event.preventDefault()
    event.stopPropagation()
    const providerUrl = getCourseProviderUrl(course)
    const text = providerUrl ? `${course.title} (${course.platform}): ${providerUrl}` : `${course.title} (${course.platform})`
    copyText(text)
    setCopiedMsg(key)
    setTimeout(() => setCopiedMsg(null), 2000)
  }

  const resetCourseFilters = () => {
    setCourseFilters(COURSE_FILTER_DEFAULTS)
    setFilteredRoadmap(null)
  }

  // Convert frontend filter shape -> backend _apply_dynamic_filters shape
  const toBackendFilters = (filters) => {
    const out = {}
    if (filters.price !== 'all')           out.price_types     = [filters.price]
    if (filters.language !== 'all')        out.languages        = [filters.language]
    if (filters.platform !== 'all')        out.platforms        = [filters.platform]
    if (filters.level !== 'all')           out.levels           = [filters.level]
    if (filters.certificate === 'with')    out.has_certificate  = true
    if (filters.certificate === 'without') out.has_certificate  = false
    return out
  }

  // Flat list of gap skills (all skill keys from rawRoadmap)
  const gapSkillsList = useMemo(() => {
    return rawRoadmap
      ? Object.values(rawRoadmap).flatMap(catSkills => Object.keys(catSkills))
      : []
  }, [rawRoadmap])

  useEffect(() => {
    const isDefault = Object.keys(COURSE_FILTER_DEFAULTS).every(
      k => courseFilters[k] === COURSE_FILTER_DEFAULTS[k]
    )
    if (isDefault) {
      console.log("[CourseFilter] filters are default, resetting filtered roadmap");
      setFilteredRoadmap(null)
      return
    }
    if (!gapSkillsList.length) {
      console.log("[CourseFilter] gapSkillsList is empty, skipping filter request");
      return
    }

    let cancelled = false
    setFilterLoading(true)

    const backendFilters = toBackendFilters(courseFilters);
    console.log("[CourseFilter] sending request to backend:", {
      skills_gaps: gapSkillsList,
      filters: backendFilters,
      lang: lang
    });

    fetchFilteredCourses(
      gapSkillsList,
      backendFilters,
      lang
    )
      .then(data => {
        if (cancelled) {
          console.log("[CourseFilter] request was cancelled/superseded");
          return
        }
        console.log("[CourseFilter] received data from backend:", data);
        if (data?.courses_by_skills && rawRoadmap) {
          const merged = Object.fromEntries(
            Object.entries(rawRoadmap).map(([cat, catSkills]) => [
              cat,
              Object.fromEntries(
                Object.entries(catSkills).map(([skill, skillData]) => {
                  const backendKey = Object.keys(data.courses_by_skills || {}).find(
                    k => k.toLowerCase() === skill.toLowerCase()
                  )
                  const newCourses = backendKey ? data.courses_by_skills[backendKey] : []
                  return [
                    skill,
                    { ...skillData, courses: newCourses },
                  ]
                })
              ),
            ])
          )
          console.log("[CourseFilter] successfully merged and set filtered roadmap:", merged);
          setFilteredRoadmap(merged)
        }
      })
      .catch(err => {
        if (cancelled) return
        console.warn('[CourseFilter] backend error, fallback to client-side filtering:', err)
        setFilteredRoadmap(null)
      })
      .finally(() => { if (!cancelled) setFilterLoading(false) })

    return () => { cancelled = true }
  /* eslint-disable-next-line */
  }, [courseFilters, lang, gapSkillsList, rawRoadmap])

  const handleShare = () => {
    const text = `${t.results.selectedCareer}: ${profLabel(activeProfName)} · ${t.review.scoreTitle}: ${activeProf?.final_score != null ? formatMatchScore(activeProf.final_score, lang) : '—'} · CareerFlow · https://careerflow.live${professionPath(activeProfName)}`
    if (navigator.share) {
      navigator.share({ title: 'CareerFlow', text }).catch(() => {})
    } else {
      copyText(text)
      setCopied('share')
      setTimeout(() => setCopied(null), 2000)
    }
  }

  const saveCurrentResult = () => {
    const entry = {
      id: `${Date.now()}-${results.session_id || top_profession}`,
      createdAt: new Date().toISOString(),
      top_profession,
      selectedProfession: activeProfName,
      results,
      progress: {
        done: Array.from(doneSkills),
        categoryOrder,
        skillOrders,
      },
    }
    const next = [entry, ...history.filter(item => item.results?.session_id !== results.session_id && item.id !== entry.id)].slice(0, 12)
    setHistory(next)
    setSavedCurrent(true)
    if (results.session_id) {
      saveRoadmapProgress(results.session_id, {
        doneSkills: Array.from(doneSkills),
        categoryOrder,
        skillOrders,
        selectedProfession: activeProfName,
      })
        .then(() => getRecommendationHistory())
        .then(data => setHistory(data.items || next))
        .catch(() => {})
    }
  }

  // The history list has only what its cards show; the full result is loaded when one is opened.
  const openHistoryItem = async item => {
    const sessionId = item.results.session_id
    let state
    try {
      state = await getRecommendationState(sessionId)
    } catch {
      setPersistenceError(true)
      return
    }
    const opened = { ...state.results, _isDemo: isDemoSession(sessionId) }
    setResults(opened)
    onHistorySelect?.(opened)
    setSelectedProf(item.selectedProfession || item.top_profession)
    setDoneSkills(new Set(item.progress?.done || []))
    setCategoryOrder(item.progress?.categoryOrder || [])
    setSkillOrders(item.progress?.skillOrders || {})
    setTab('best')
    setSavedCurrent(true)
    if (state.filters) setCourseFilters({ ...COURSE_FILTER_DEFAULTS, ...state.filters })
  }

  const clearHistory = () => {
    if (!window.confirm(t.review.clearHistoryConfirm)) return
    setHistory([])
    clearLastResult()
    notifyHistoryCleared()
    clearRecommendationHistory().catch(() => {})
  }

  const resizeChatInput = () => {
    requestAnimationFrame(() => {
      if (!textareaRef.current) return
      textareaRef.current.style.height = 'auto'
      textareaRef.current.style.height = Math.min(textareaRef.current.scrollHeight, 160) + 'px'
    })
  }

  const startVoiceInput = async () => {
    if (!llmProvider || !voiceSupported) return
    const version = aiVersionRef.current
    if (!navigator.mediaDevices?.getUserMedia || !(window.AudioContext || window.webkitAudioContext)) {
      setVoiceNotice(t.results.voiceUnsupported)
      return
    }

    const isLocalhost = ['localhost', '127.0.0.1'].includes(window.location.hostname)
    if (window.isSecureContext === false && !isLocalhost) {
      setVoiceNotice(t.results.voiceSecureContext)
      return
    }

    try {
      const recorder = await createWavRecorder()
      if (version !== aiVersionRef.current) { await recorder.stop(); return }
      voiceRecorderRef.current = recorder
      setListening(true)
      setVoiceNotice(t.results.voiceListening)
    } catch (err) {
      if (version !== aiVersionRef.current) return
      setListening(false)
      if (err?.name === 'NotAllowedError' || err?.name === 'SecurityError') {
        setVoiceNotice(t.results.voicePermission)
      } else if (err?.name === 'NotFoundError') {
        setVoiceNotice(t.results.voiceNoMic)
      } else {
        setVoiceNotice(t.results.voiceError)
      }
    }
  }

  const stopVoiceInput = async () => {
    const version = aiVersionRef.current
    const recorder = voiceRecorderRef.current
    voiceRecorderRef.current = null
    setListening(false)
    if (!recorder) return

    try {
      setVoiceNotice(t.results.voiceTranscribing)
      const audio = await recorder.stop()
      if (version !== aiVersionRef.current) return
      if (audio.rms < 0.004) {
        setVoiceNotice(t.results.voiceNoSpeech)
        return
      }
      const controller = new AbortController()
      voiceAbortRef.current = controller
      const data = await transcribeVoice(audio.blob, lang, controller.signal)
      if (version !== aiVersionRef.current) return
      const text = (data.text || '').trim()
      if (!text) {
        setVoiceNotice(t.results.voiceNoSpeech)
        return
      }
      setInput(text)
      setVoiceNotice('')
      resizeChatInput()
    } catch (err) {
      if (version !== aiVersionRef.current) return
      if (err.name !== 'AbortError') setVoiceNotice(t.llm.errors[err.code] || t.results.voiceError)
    }
  }

  const startChatResize = e => {
    e.preventDefault()
    const startX = e.clientX
    const startWidth = chatSize.width
    const onMove = event => {
      const nextWidth = Math.min(Math.max(startWidth + (startX - event.clientX), 300), Math.min(window.innerWidth - 24, 620))
      setChatSize(size => ({ ...size, width: nextWidth }))
    }
    const onUp = () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
  }

  const speakLastAnswer = () => {
    if (!window.speechSynthesis) return
    const last = [...messages].reverse().find(m => m.role === 'assistant' && m.content)
    if (!last) return
    window.speechSynthesis.cancel()
    const utterance = new SpeechSynthesisUtterance(last.content)
    utterance.lang = lang === 'kk' ? 'kk-KZ' : lang === 'ru' ? 'ru-RU' : 'en-US'
    window.speechSynthesis.speak(utterance)
  }

  const handleExportPdf = () => {
  setPdfLoading(true)
  const rows = orderedRows(ALL_SCORE_ROWS, 'score')

  // Remove garbage from strings
  const clean = str => String(str || '')
    .replace(/[★✓□◎*·•]/g, '')
    .replace(/https?:\/\/\S+/g, '')
    .replace(/\s+/g, ' ')
    .trim()
  const esc = str => clean(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')

  const allScoreLines = sorted.map(p => `<div class="all-score-row">
    <span class="all-score-name">${esc(profLabel(p.name))}</span>
    <span class="all-score-pct">${formatMatchScore(p.final_score, lang)}</span>
  </div>`).join('')
  const scoreLines = rows.filter(r => activeProf?.[r.key] != null).map(r => `<div class="all-score-row">
    <span>${esc(r.label)}</span><span>${formatMatchScore(activeProf[r.key] / r.max, lang)}</span>
  </div>`).join('')
  const gapRows = sorted.map(p => {
    const summary = getProfessionRoadmapSummary(results, p.name)
    const total = sumSkillCount(summary.full)
    const known = Math.max(total - sumSkillCount(summary.gap), 0)
    return `<div class="all-score-row"><span>${esc(profLabel(p.name))}</span><span>${known}/${total}</span></div>`
  }).join('')

  const roadmapSections = Object.entries(roadmapAdapted).map(([cat, skills]) =>
    `<div class="rm-section">
      <div class="rm-cat">
        <span>${esc(catLabel(cat))}</span>
        <span class="rm-count">${skillWord(skills.length)}</span>
      </div>
      ${skills.map(s => `<div class="rm-skill">
        <span class="rm-check">${doneSkills.has(`${cat}::${s.skill}`) ? '☑' : '□'}</span>
        <div class="rm-skill-body">
          <span class="rm-skill-name">${esc(cap(s.skill))}</span>
          ${PRACTICE_PAGES[String(s.skill).toLowerCase()] ? `<a class="rm-practice" href="${window.location.origin}${PRACTICE_PAGES[String(s.skill).toLowerCase()]}">${esc(t.results.pdfPractice)}: ${window.location.host}${PRACTICE_PAGES[String(s.skill).toLowerCase()]}</a>` : ''}
          ${s.courses.map(c => {
            const rating = c.rating && !isNaN(parseFloat(c.rating))
              ? `<span class="rm-rating">★ ${formatNumber(c.rating, lang, { minimumFractionDigits: 1, maximumFractionDigits: 1 })}</span>`
              : ''
            const reviews = c.reviews && Number(c.reviews) > 10
              ? `<span class="rm-reviews">${formatNumber(c.reviews, lang)} ${t.results.reviews}</span>`
              : ''
            return `<div class="rm-course">
              <strong class="rm-title">${esc(c.title)}</strong>
              <span class="rm-meta">${esc(c.platform)} · ${esc(t.results.courseLanguages?.[c.language] || c.language)} · ${esc(t.results.courseFilters?.levels?.[c.level] || c.level)} · ${esc(formatCoursePrice(c, t))} ${rating}${reviews}</span>
              <span class="rm-meta">${esc(c.certificate ? t.results.courseFilters.withCertificate : t.results.courseFilters.withoutCertificate)}</span>
              <a class="rm-practice" href="${getCourseProviderUrl(c).replace(/&/g, '&amp;').replace(/"/g, '&quot;')}">${esc(c.url ? t.results.openCourse : t.results.openCourseSearch.replace('{provider}', c.platform || t.results.courseFilters.platform))}: ${getCourseProviderUrl(c).replace(/^https?:\/\//, '').replace(/&/g, '&amp;').replace(/</g, '&lt;')}</a>
            </div>`
          }).join('')}
        </div>
      </div>`).join('')}
    </div>`
  ).join('')


  // Vacancies, market and marked-progress sections mirror the overview; each is left out while its data is missing.
  const attr = str => String(str || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;')
  const txt = str => String(str ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  const vt = t.vacancies
  const jobData = matches?.data
  const jobRows = (list, missing) => list.slice(0, 5).map(job => `<div class="job">
      <div class="job-title">${txt(job.title)}</div>
      <div class="job-meta">${txt([job.company, vt.seniority?.[job.seniority] || job.seniority].filter(Boolean).join(' · '))}</div>
      ${missing && job.missing_skills?.length ? `<div class="job-gap">${txt(vt.learn)}: ${txt(job.missing_skills.map(cap).join(', '))}</div>`
        : job.matched_skills?.length ? `<div class="job-meta">${txt(vt.have)}: ${txt(job.matched_skills.map(cap).join(', '))}</div>` : ''}
      <a href="${attr(job.url)}">${txt(job.url)}</a>
    </div>`).join('') + (list.length > 5 ? `<p class="muted">${txt(t.results.pdfMore(list.length - 5))}</p>` : '')
  const jobsSection = jobData && (jobData.ready?.length || jobData.almost?.length) ? `
      <div class="section-title">${txt(vt.title)}</div>
      ${jobData.ready?.length ? `<div class="sub-title">${txt(vt.ready(jobData.ready.length))}</div>${jobRows(jobData.ready, false)}` : ''}
      ${jobData.almost?.length ? `<div class="sub-title">${txt(vt.almost(jobData.almost.length))}</div>${jobRows(jobData.almost, true)}` : ''}` : ''
  const breakdown = jobData?.breakdown
  const marketRows = jobData?.total ? [
    [t.results.pdfOpen30, formatNumber(jobData.total, lang)],
    ...(breakdown?.place ? ['country', 'remote'].map(key => [t.shell.place[key], formatNumber(breakdown.place[key] || 0, lang)]) : []),
    ...['junior', 'middle', 'senior', 'lead', 'unknown'].filter(key => breakdown?.seniority?.[key])
      .map(key => [t.shell.seniority[key], formatNumber(breakdown.seniority[key], lang)]),
  ] : []
  const marketSection = marketRows.length ? `<div class="section-title">${txt(t.results.pdfMarket)}</div>
      <div class="all-scores">${marketRows.map(([label, value]) => `<div class="all-score-row"><span>${txt(label)}</span><span>${value}</span></div>`).join('')}</div>` : ''
  const impact = progressImpact?.data
  const c = t.shell.closer
  const pct = value => value == null ? null : `${Math.round(value * 100)}%`
  const closerRows = impact ? [
    [c.keySkills, `${impact.key_skills_before}/${impact.key_skills_total} → ${impact.key_skills_after}/${impact.key_skills_total}`],
    impact.demand_coverage_before != null && [c.demandCoverage, `${pct(impact.demand_coverage_before)} → ${pct(impact.demand_coverage_after)}`],
    impact.ready_vacancies_before != null && [c.readyVacancies, `${impact.ready_vacancies_before} → ${impact.ready_vacancies_after}`],
    impact.rank_before != null && [c.rank(impact.total_professions), impact.rank_before === impact.rank_after ? c.rankSame(impact.rank_after) : c.rankChange(impact.rank_before, impact.rank_after)],
  ].filter(Boolean) : []
  const closerSection = closerRows.length ? `<div class="section-title">${txt(c.title)}</div>
      <div class="all-scores">${closerRows.map(([label, value]) => `<div class="all-score-row"><span>${txt(label)}</span><span>${txt(value)}</span></div>`).join('')}</div>
      <p>${txt(c.note)}</p>` : ''

  // Username from formData
  const userName = formData?.name || formData?.fullName || ''
  const dataDate = market.data?.updated ? t.shell.dataOn(formatDay(market.data.updated, lang)) : ''
  const headerSub = [userName && `${t.results.pdfFor} ${userName}`, formatDate(new Date(), lang), dataDate].filter(Boolean).join(', ')

  const html = `<!DOCTYPE html><html lang="${lang}"><head><meta charset="UTF-8">
  <title>${t.results.pdfRoadmap}: ${esc(profLabel(activeProfName))}</title>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400..700&amp;display=swap" rel="stylesheet">
  <style>
    *{box-sizing:border-box;margin:0;padding:0}
    body{font-family:Inter,"Segoe UI",Arial,sans-serif;color:#20262c;background:white;font-size:11pt;line-height:1.55}
    .header{padding:8mm 0 5mm;border-bottom:1px solid #b9c0c5}
    .header-title,.prof-name,.section-title,.rm-cat{font-family:Inter,"Segoe UI",Arial,sans-serif;font-weight:600;line-height:1.3}
    .header-title{font-size:16pt;display:block}
    .header-sub,.prof-sub,.rm-meta,.footer{font-size:10pt;color:#4b5560}
    .body{padding-top:6mm}
    .prof-name{font-size:24pt;margin-bottom:2mm}
    .prof-sub{margin-bottom:4mm}
    p{margin:2mm 0 4mm;max-width:68ch;orphans:3;widows:3}
    .section-title{font-size:16pt;margin:7mm 0 3mm;break-after:avoid}
    .all-score-row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6mm;padding:2mm 0;border-bottom:1px solid #e1e4e6;break-inside:avoid}
    .all-score-row span:last-child{font-variant-numeric:tabular-nums;text-align:right}
    .progress-line{padding:3mm 0;border-block:1px solid #b9c0c5}
    .rm-cat{font-size:14pt;padding:3mm 0;margin-top:5mm;border-bottom:1px solid #b9c0c5;display:flex;justify-content:space-between;gap:5mm;break-after:avoid}
    .rm-count{font-family:Inter,"Segoe UI",Arial,sans-serif;font-size:10pt;font-weight:400;white-space:nowrap}
    .rm-skill{display:flex;gap:3mm;padding:4mm 0;break-inside:avoid}
    .rm-check{flex-shrink:0}
    .rm-skill-body{min-width:0;flex:1}
    .rm-skill-name{font-weight:600;font-size:12pt}
    .rm-course{margin-top:3mm;break-inside:avoid;overflow-wrap:anywhere}
    .rm-title,.rm-meta{display:block}
    .rm-title{font-weight:500}
    .rm-rating,.rm-reviews{margin-left:2mm}
    a{color:#405d73;text-underline-offset:2px;font-size:10pt}
    .sub-title{font-weight:650;font-size:11pt;margin:4mm 0 1mm;break-after:avoid}
    .job{padding:2.5mm 0;border-bottom:1px solid #e1e4e6;break-inside:avoid}
    .job-title{font-weight:600}
    .job-meta,.muted{color:#55595d;font-size:10pt}
    .job-gap{color:#9a5b00;font-size:10pt}
    .job a,.rm-practice{display:block;overflow-wrap:anywhere}
    .rm-practice{margin-top:1mm}
    .footer{margin-top:8mm;padding-top:3mm;border-top:1px solid #b9c0c5}
    @media print{body{-webkit-print-color-adjust:exact;print-color-adjust:exact}@page{size:A4;margin:14mm 16mm}}
  </style></head>
  <body>
    <div class="header">
      <span class="header-title">CareerFlow - ${t.results.pdfRoadmap}</span>
      <span class="header-sub">${esc(headerSub)}</span>
    </div>
    <div class="body">
      <div class="prof-name">${esc(profLabel(activeProfName))}</div>
      <div class="prof-sub">${t.results.pdfSubtitle}</div><p>${esc(t.review.scoreNote)}</p><p>${esc(t.review.marketNote)}</p>
      <div class="section-title">${t.results.pdfAllScores}</div>
      <div class="all-scores">${allScoreLines}</div>
      <div class="section-title">${t.results.pdfScores}</div>
      <div class="scores">${scoreLines}</div>
      <div class="section-title">${t.results.pdfSkillGap}</div>
      <div class="gap-summary">${gapRows}</div><p>${esc(t.review.coverageNote)}</p>
      ${marketSection}
      ${jobsSection}
      <div class="section-title">${t.results.pdfProgress}</div>
      <div class="progress-line"><span>${esc(t.results.roadmapProgress(doneRoadmapSteps, totalRoadmapSteps))}</span><p>${esc(t.review.manualProgress)}</p></div>
      ${closerSection}
      <div class="section-title">${t.results.pdfRoadmap}</div><p>${esc(t.review.roadmapNote)}</p>
      ${roadmapSections}
      <div class="footer">${t.results.pdfGenerated}</div>
    </div>
  </body></html>`

  printDocument(html)
  setPdfLoading(false)
}

  const layoutClass = `${styles.layout} ${!rightOpen ? styles.layoutRightClosed : ''}`

  const gapData = results.roadmaps_by_profession?.[activeProfName]?.gap
    ?? (activeProfName === top_profession && results.roadmap_with_courses
      ? Object.fromEntries(Object.entries(results.roadmap_with_courses).map(([cat, skills]) => [cat, Object.keys(skills)]))
      : null)
  const missingSkills = gapData ? flattenRoadmapSkills(gapData) : null
  const profile = results._formData || formData || {}
  const profileSkillsKey = JSON.stringify(profile.skills || [])
  const doneSkillsKey = JSON.stringify(Array.from(doneSkills).sort())

  // The overview's card and the plan show it, so recalculate only there and after the marks settle: ticking several
  // skills would otherwise spend the per-minute request limit shared with saving progress.
  useEffect(() => {
    if (!activeProfName || doneSkills.size === 0) {
      setProgressImpact({ loading: false, data: null })
      return undefined
    }
    if (tab !== 'best' && tab !== 'roadmap') return undefined
    const controller = new AbortController()
    setProgressImpact(prev => ({ loading: true, data: prev.data?.profession === activeProfName ? prev.data : null }))
    const timer = setTimeout(() => {
      Promise.resolve(getProgressImpact(activeProfName, profile.skills || [], Array.from(doneSkills), { signal: controller.signal }))
        .then(data => { if (!controller.signal.aborted) setProgressImpact({ loading: false, data: data || null }) })
        .catch(() => { if (!controller.signal.aborted) setProgressImpact({ loading: false, data: null }) })
    }, 400)
    return () => { clearTimeout(timer); controller.abort() }
  }, [activeProfName, profileSkillsKey, doneSkillsKey, tab])

  const matches = useVacancyMatches(activeProfName, profile.skills || [])
  // The plan as one ordered path, for the plan and the overview's next step.
  const [learningPath, setLearningPath] = useState({ loading: false, data: null, error: false })
  useEffect(() => {
    if (!activeProfName || (tab !== 'best' && tab !== 'roadmap')) return undefined
    if (learningPath.data?.profession === activeProfName && learningPath.key === `${profileSkillsKey}${lang}`) return undefined
    const controller = new AbortController()
    setLearningPath(prev => ({ ...prev, loading: true, error: false }))
    Promise.resolve(getLearningPath(activeProfName, profile.skills || [], lang, { signal: controller.signal }))
      .then(data => { if (!controller.signal.aborted) setLearningPath({ loading: false, data: data || null, error: false, key: `${profileSkillsKey}${lang}` }) })
      .catch(() => { if (!controller.signal.aborted) setLearningPath({ loading: false, data: null, error: true }) })
    return () => controller.abort()
  }, [activeProfName, profileSkillsKey, lang, tab])
  const planNextEntry = orderSteps(orderedRoadmapEntries, learningPath.data?.profession === activeProfName ? learningPath.data.steps : null, priority)
    .find(entry => !doneSkills.has(`${entry.cat}::${entry.item.skill}`))
  const planNext = planNextEntry ? {
    skill: cap(planNextEntry.item.skill),
    meta: stepMeta(planNextEntry.step, null, t),
    course: prioritizeCourses(filterCourses(planNextEntry.item.courses || [], COURSE_FILTER_DEFAULTS))[0] || null,
  } : null
  const showVacancies = () => {
    setTab('best')
    setTimeout(() => document.getElementById('vacancy-matches-title')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 50)
  }
  const market = useMarket(activeProfName)
  const isDemo = results._isDemo || isDemoSession(results.session_id)
  const hasNotice = isDemo || !user || persistenceError

  // A result from the same day says nothing about progress; compare with one at least a day old.
  const previousItem = useMemo(() => (user && history.find(item => item.results?.session_id
    && item.results.session_id !== results.session_id
    && Date.now() - new Date(item.createdAt).getTime() >= 24 * 60 * 60 * 1000)) || null, [user, history, results.session_id])
  const previousId = previousItem?.results.session_id
  const [previousResult, setPreviousResult] = useState(null)
  useEffect(() => {
    if (!previousId) { setPreviousResult(null); return undefined }
    let active = true
    getRecommendationState(previousId).then(state => { if (active) setPreviousResult(state.results) }).catch(() => {})
    return () => { active = false }
  }, [previousId])

  const previousVisit = useMemo(() => {
    const before = previousResult?.session_id === previousId ? previousResult : null
    if (!before || !(before.roadmaps_by_profession?.[activeProfName] || before.demand_scores?.[activeProfName])) return null
    const prevCoverage = getProfessionSkillCoverage(before, activeProfName)
    const nowCoverage = activeProf?.skillCoverage
    return {
      date: previousItem.createdAt,
      knownBefore: prevCoverage?.known.length ?? null,
      totalBefore: prevCoverage?.total ?? null,
      knownNow: nowCoverage?.known.length ?? null,
      totalNow: nowCoverage?.total ?? null,
      vacanciesBefore: before.demand_scores?.[activeProfName]?.vacancies ?? null,
      vacanciesNow: market?.data?.snapshot?.open ?? matches?.data?.total ?? activeProf?.vacancy_count ?? null,
    }
  }, [previousItem, previousResult, previousId, activeProfName, activeProf, matches?.data?.total, market?.data?.snapshot?.open])

  const resultsHomeLink = <a href="/" onClick={event => { if (onBack) { event.preventDefault(); onBack() } }}>{t.shell.results}</a>
  const backToOverview = <button type="button" onClick={() => setTab('best')}>{t.shell.results}</button>
  const shellCrumbs = tab === 'roadmap'
    ? [backToOverview, <button type="button" onClick={() => setTab('best')}>{profLabel(activeProfName)}</button>, t.shell.nav.roadmap]
    : tab === 'all'
      ? [backToOverview, t.shell.nav.all]
      : tab === 'history'
        ? [backToOverview, t.shell.nav.history]
        : [activeProfName !== top_profession ? <button type="button" onClick={() => setSelectedProf(null)}>{t.shell.results}</button> : resultsHomeLink, profLabel(activeProfName)]

  return (
    <div className={layoutClass} style={{ '--chat-w': `${chatSize.width}px` }}>
      <AppShell onHome={onBack}
        nav={<ResultsNavigation tabs={tabs} activeTab={tab} onTabChange={setTab} label={t.shell.navLabel} />}
        links={[...(user ? [{ href: '/#applications', label: t.applications.nav }] : []),
          { href: '/market', label: t.shell.nav.market },
          { href: `/market?profession=${encodeURIComponent(activeProfName)}`, label: t.shell.marketFor(profLabel(activeProfName)) },
          { href: '/juniors', label: t.shell.juniorsPage.nav },
          { href: '/learn', label: t.shell.practiceSql },
          { href: '/learn/python', label: t.shell.practicePython }]}
        crumbs={shellCrumbs}
        actions={<>
          {market.data?.updated && <span className={styles.dataDate}>{t.shell.dataOn(formatDay(market.data.updated, lang))}</span>}
          <button type="button" className={`${styles.barButton} ${styles.assistantBarBtn}`} data-assistant-open aria-label={aiCtaInfo.buttonFull} onClick={handleOpenAiAdvisor}>
            <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>
            <span className={styles.assistantLabel}>{t.shell.assistant}</span>
          </button>
          <button type="button" className={`${styles.barButton} ${styles.desktopShareBtn}`} onClick={handleShare}>
            {copied === 'share' ? t.results.copied : t.shell.share}
          </button>
          <div className={styles.actionsDisclosure} ref={moreMenu}>
          <button ref={moreTrigger} type="button" className={styles.barButton} aria-haspopup="menu" aria-expanded={moreOpen} onClick={() => setMoreOpen(open => !open)}>
            {t.shell.more}
          </button>
          {moreOpen && <div className={styles.actionsMenu} role="menu" onClick={event => { if (event.target.closest('button:not(:disabled)')) setMoreOpen(false) }}>
          <button type="button" className={`${styles.actionBtn} ${styles.mobileShareBtn}`} onClick={handleShare}>{copied === 'share' ? t.results.copied : t.shell.share}</button>
          <button type="button" className={styles.actionBtn} onClick={() => { setTab('history'); setTimeout(() => feedbackSection.current?.scrollIntoView?.({ behavior: 'smooth', block: 'start' }), 0) }}>{t.product.shareFeedback}</button>
          <button type="button" className={styles.actionBtn} disabled={!user || results.persistent === false || results._isDemo || !stateLoaded} onClick={saveCurrentResult}>
            <CheckIcon size={14}/>
            {savedCurrent ? t.results.savedResult : t.results.saveResult}
          </button>
          <small className={styles.actionHint}>{user ? t.results.saveResultHint : t.results.saveResultGuest}</small>
          <button type="button" className={styles.actionBtn} onClick={handleCopyRoadmap}>
            {copied === 'roadmap' ? <CheckIcon size={14}/> : <CopyIcon size={14}/>}
            {copied === 'roadmap' ? t.results.copied : t.results.copyRoadmap}
          </button>
          <button type="button" className={styles.actionBtn} onClick={handleExportPdf} disabled={pdfLoading} aria-busy={pdfLoading || undefined}>
            {pdfLoading
              ? <ButtonSpinner />
              : <svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
                  <polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>
                </svg>
            }
            {t.results.downloadPdf}
          </button>
          <button type="button" className={styles.actionBtnNew} onClick={() => { onNewAnalysis?.(); onRetry ? onRetry() : onBack?.() }}>
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M12 5v14M5 12l7-7 7 7"/>
            </svg>
            {t.results.newAnalysis}
          </button>
          </div>}
          </div>
        </>}
        profile={<>
          <p className={styles.profileCount}>{t.shell.skillsCount((profile.skills || []).length)}</p>
          <button type="button" className={styles.profileEdit} onClick={() => onEditProfile ? onEditProfile(profile) : onRetry?.()}>{t.shell.editSkills}</button>
        </>}>
      <div className={styles.main}>
        <h1 className="visuallyHidden" ref={resultHeading} tabIndex={-1}>{t.results.title}</h1>
        {hasNotice ? <div className={styles.sessionNotice}>
            {isDemo && <span className={styles.demoBadge}>{t.review.demoLabel}</span>}
            {!user ? <p className={styles.guestNotice}>{t.beta.guestResultsNotice}{' '}
              <a className={styles.guestSignIn} href="#login" onClick={() => rememberReturn()}>{t.beta.signInToSave}</a></p>
              : isDemo && <p>{t.experience.temporary}</p>}
            {persistenceError && <p role="alert">{t.beta.saveError}</p>}
          </div> : <span hidden />}
        <div className={tab === 'history' ? styles.historyFeedbackLayout : undefined}>
        <div className={styles.tabContent} id="results-panel" role="tabpanel" aria-labelledby={`results-tab-${tab}`} key={tab === 'all' ? 'all' : `${tab}${activeProfName}${cardKey}`}>

          {/* ─ BEST MATCH ─ */}
          {tab === 'history' && <HistoryFeedbackPanel results={results} history={history} loading={historyLoading} user={user} t={t} lang={lang} profLabel={profLabel}
            onOpen={openHistoryItem} onCurrent={() => setTab('best')} onClear={clearHistory} />}
          {tab === 'best' && activeProf && (
            <BestMatchPanel profession={activeProf} rank={professionRanks[activeProf.name]} total={rankedProfessions.length}
              isTop={activeProf.name === top_profession} byDemand={noSkills} name={profLabel(activeProf.name)} t={t} profLabel={profLabel} headingRef={careerHeading}
              alternatives={rankedProfessions.filter(p => p.name !== activeProf.name).slice(0, 3)} ranks={professionRanks}
              onSelect={handleSelectProf} onRoadmap={() => setTab('roadmap')} onCompare={() => setTab('all')}
              matches={matches} market={market} missingSkills={missingSkills} formatSkill={cap}
              progressImpact={progressImpact} hasMarkedSkills={doneSkills.size > 0} previousVisit={previousVisit} planNext={planNext}
              incompleteProfile={profileNotice ? <p className={styles.profileNotice}>{profileNotice} <button type="button" className={styles.secondaryAction} onClick={() => onEditProfile ? onEditProfile(profile) : onRetry?.()}>{unknownSkills.length ? t.shell.editSkills : t.review.addSkills}</button></p> : null}
              scoring={<ScoringFormulaHeader results={results} profession={activeProf.name} t={t} />}
              vacancies={<VacancyMatches profession={activeProf.name} professionLabel={profLabel(activeProf.name)} skills={profile.skills || []} matches={matches} />}
            />
          )}

          {/* ─ ALL PROFESSIONS ─ */}
          {tab === 'all' && (
            <AllProfessionsPanel professions={sorted} selected={activeProf} ranks={professionRanks} topName={noSkills ? null : top_profession} formatSkill={cap}
              marketTrackCount={Object.keys(results.demand_scores || {}).length}
              profLabel={profLabel} t={t} sortOptions={SORT_OPTIONS} sortBy={sortBy} onSort={setSortBy}
              onSelect={setSelectedProf} onOpenDetails={() => { detailFocusRequested.current = true; setTab('best') }}
            />
          )}

          {/* ─ ROADMAP ─ */}
          {tab === 'roadmap' && (
            <LearningRoadmapPanel
              profession={profLabel(activeProfName)} entries={orderedRoadmapEntries} total={totalRoadmapSteps} completed={doneRoadmapSteps}
              doneSkills={doneSkills} onToggleSkill={toggleSkill} path={learningPath.data?.profession === activeProfName || learningPath.loading || learningPath.error ? learningPath : null}
              impact={progressImpact} onShowVacancies={showVacancies} priority={priority} lang={lang}
              weeklyHours={weeklyHours} onWeeklyHours={setWeeklyHours} project={portfolioProject(activeProfName, lang)}
              remind={user && !isDemo && results.session_id ? { on: remindWeekly, set: setRemindWeekly } : null}
              t={t} formatSkill={cap} showRejections={!isDemo} demand={matches.status === 'done' ? matches.data.market?.skills : null}
              fallbackNotice={activeProfName !== top_profession && !results.roadmaps_by_profession?.[activeProfName]?.roadmap_with_courses && rawRoadmap ? t.review.roadmapFallback(profLabel(top_profession)) : null}
              dependencies={<SkillDependencyTree roadmap={roadmapAdapted} doneSkills={doneSkills} formSkills={results._formData?.skills} t={t} />}
              filters={<CourseFilters filters={courseFilters} options={courseFilterOptions} onChange={setCourseFilters} onReset={resetCourseFilters} loading={filterLoading} t={t} />}
              renderCourses={(item, cat) => {
                const visibleCourses = prioritizeCourses(filterCourses(item.courses || [], courseFilters))
                const [primaryCourse, ...extraCourses] = visibleCourses
                return <div className={styles.courses}>
                  {!visibleCourses.length && <p className={styles.courseFallback}>{activeCourseFilterCount(courseFilters) ? t.results.courseEmptyState : t.results.noCourses}</p>}
                  {primaryCourse && <CourseCard
                    course={primaryCourse} t={t} primary onOpen={setActiveCourse}
                    copied={copiedMsg === `course-${cat}-${item.skill}-0`}
                    onCopy={e => handleCopyCourse(e, primaryCourse, `course-${cat}-${item.skill}-0`)}
                  />}
                  <ExtraCourses courses={extraCourses} cat={cat} skill={item.skill} t={t} onOpen={setActiveCourse} copiedMsg={copiedMsg} onCopy={handleCopyCourse} />
                </div>
              }}
            />
          )}
        </div>
        <div className={tab === 'history' ? styles.feedbackColumn : undefined} hidden={tab !== 'history'}>
          <section ref={feedbackSection} className={styles.historyFeedback} aria-labelledby="history-feedback-title">
            <h3 id="history-feedback-title" className={styles.historyFeedbackTitle}>{t.product.shareFeedback}</h3>
            <Feedback sessionId={results.session_id} editorial={tab === 'history'} secondarySubmit={tab === 'history'} />
          </section>
        </div>
        </div>
      </div>
      </AppShell>

      {/* ─ RIGHT CHAT ─ */}
      <AdvisorDrawer open={rightOpen} onClose={closeAdvisor} title={t.results.chatTitle} closeLabel={t.results.closeAiPanel}
        provider={advisorMode === 'preview' ? 'Google Gemini' : LLM_PROVIDERS.find(provider => provider.id === llmProvider)?.name || t.experience.byok}
        context={<><strong>{profLabel(activeProfName)}</strong><span>{t.review.scoreTitle}: {activeProf?.final_score != null ? formatMatchScore(activeProf.final_score, lang) : '—'}</span></>}
        width={chatSize.width} widthLabel={t.review.advisorWidth} onResize={startChatResize} onWidthChange={width => setChatSize(size => ({ ...size, width }))}>
        <div className="advisorModes" aria-label={t.results.chatTitle}>
          <button type="button" data-mode="preview" aria-pressed={advisorMode === 'preview'} onClick={() => setAdvisorMode('preview')}>{t.experience.modeFree}</button>
          <button type="button" data-mode="byok" aria-pressed={advisorMode === 'byok'} onClick={() => setAdvisorMode('byok')}>{t.experience.modeKey}</button>
        </div>
        <div className={styles.advisorPreview} hidden={advisorMode !== 'preview'}><FreePreview key={results.session_id} sessionId={results.session_id} careerContext={advisorCareerContext} onByok={() => setAdvisorMode('byok')} onAction={runAssistantAction} profLabel={profLabel} formatSkill={cap} /></div>
        <div className={styles.advisorByok} hidden={advisorMode !== 'byok'}>
        <LLMSettings />
        {llmProvider && <>
        <div className={styles.chatMessages} role="log" aria-live="polite" aria-label={t.review.advisorConversation}>
          {llmProvider && messages.length === 0 && (
            <div className={styles.chatEmpty}>
              <span className={styles.chatEmptyIcon}>
                <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.2">
                  <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>
                </svg>
              </span>
              <span>{t.results.askAnything}</span>
            </div>
          )}
          {llmProvider && messages.map((m, i) => (
            <div key={i} className={`${styles.msg} ${m.role === 'user' ? styles.msgUser : styles.msgAi}`}>
              <div className={styles.msgOuter}>
                {m.thoughts && !m.streaming && (
                  <ThoughtToggle thoughts={m.thoughts} label={t.results.thoughts} />
                )}
                <div className={`${styles.msgBubble} ${m.streaming ? styles.msgStreaming : ''}`}>
                  <span role={m.error ? 'alert' : undefined}>{i === 0 ? initialChat(profLabel(top_profession)) : m.content}</span>
                  {m.streaming && (!m.content || m.tool) && (
                    <span className={styles.thinkingStatus}>
                      {(m.tool && t.experience.actions.tools[m.tool]) || t.results.analyzing}
                      <span className={styles.thinkingDots}><i/><i/><i/></span>
                    </span>
                  )}
                </div>
                {m.actions?.length > 0 && <AssistantActions actions={m.actions} onRun={runAssistantAction} profLabel={profLabel} formatSkill={cap} />}
                {!m.streaming && m.content && (
                  <button
                    className={`${styles.msgCopyBtn} ${m.role === 'user' ? styles.msgCopyBtnUser : styles.msgCopyBtnAi}`}
                    title={t.results.copy}
                    aria-label={t.results.copy}
                    onClick={() => {
                      copyText(i === 0 ? initialChat(profLabel(top_profession)) : m.content)
                      setCopiedMsg(`msg-${i}`)
                      setTimeout(() => setCopiedMsg(null), 2000)
                    }}
                  >
                    {copiedMsg === `msg-${i}` ? <CheckIcon size={14}/> : <CopyIcon size={14}/>}
                  </button>
                )}
              </div>
            </div>
          ))}

          {/* Suggestions */}
          {llmProvider && messages.length === 1 && messages[0]?.role === 'assistant' && !messages[0]?.streaming && (
            <div className={styles.chatSuggestions}>
              {t.results.suggestions.map(q => (
                <button type="button" key={q} className={styles.suggestion} disabled={chatLoading} onClick={() => sendMessage(q)}>{q}</button>
              ))}
            </div>
          )}

          {/* Typing */}
          {chatLoading && messages[messages.length - 1]?.content === '' && !messages[messages.length - 1]?.streaming && (
            <div className={`${styles.msg} ${styles.msgAi}`}>
              <div className={styles.msgBubble}>
                <div className={styles.typing}><span/><span/><span/></div>
              </div>
            </div>
          )}
          <div ref={messagesEndRef}/>
        </div>

        <AdvisorComposer className={styles.chatBottom} sendClassName={styles.chatSend} textareaRef={textareaRef}
          onSend={() => sendMessage()} sendBusy={chatLoading} sendLabel={t.results.chatSend} sendDisabled={!llmProvider || chatLoading || !input.trim()}
          toolbar={<div className={styles.chatToolbar}>
            <DeepModeBtn active={deepMode} disabled={!llmProvider} onClick={() => setDeepMode(v => !v)} lang={lang} t={t}/>
            <button
              type="button"
              hidden={!voiceAvailable}
              className={`${styles.voiceBtn} ${listening ? styles.voiceBtnActive : ''}`}
              onClick={listening ? stopVoiceInput : startVoiceInput}
              disabled={!llmProvider || !voiceSupported}
              aria-label={t.results.voiceRecord}
              aria-pressed={listening}
              title={listening ? t.results.voiceStop : t.results.voiceRecord}
            >
              <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
                <path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/>
                <path d="M19 10v2a7 7 0 0 1-14 0v-2"/>
                <line x1="12" y1="19" x2="12" y2="23"/>
                <line x1="8" y1="23" x2="16" y2="23"/>
              </svg>
            </button>
            <button type="button" className={styles.voiceBtn} hidden={!window.speechSynthesis} disabled={!messages.some(m => m.role === 'assistant' && m.content && !m.streaming)} onClick={speakLastAnswer} title={t.results.voicePlay} aria-label={t.results.voicePlay}>
              <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
                <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/>
                <path d="M19.07 4.93a10 10 0 0 1 0 14.14"/>
                <path d="M15.54 8.46a5 5 0 0 1 0 7.07"/>
              </svg>
            </button>
          </div>}
          status={(voiceNotice || !voiceSupported) && <div className={styles.chatScope}>{voiceNotice || t.llm.voiceGemini}</div>}
          textareaProps={{ className: styles.chatInputField, value: input, disabled: !llmProvider,
            'aria-label': t.results.chatPlaceholder, placeholder: t.results.chatPlaceholder, onChange: e => setInput(e.target.value) }}
          privacy={<p className={styles.advisorPrivacy}>{t.review.advisorByokPrivacy} <a href="/privacy">{t.experience.privacyLink}</a></p>} />
        </>}
        </div>
      </AdvisorDrawer>


      {/* ─ COURSE MODAL ─ */}
      {activeCourse && (
        <CourseModal course={activeCourse} onClose={closeCourse} t={t}/>
      )}

      <style>{`@keyframes blink { 0%,100%{opacity:1} 50%{opacity:0} }`}</style>
    </div>
  )
}
