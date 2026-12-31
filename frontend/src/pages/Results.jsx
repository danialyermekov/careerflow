import { useState, useRef, useEffect, useMemo, useCallback } from 'react'
import { track } from '../utils/usage'
import { useApp } from '../context/AppContext'
import { useAuth } from '../context/AuthContext'
import Feedback from '../components/Feedback'
import { rememberProfileSkills } from '../utils/userSkills'
import styles from './Results.module.css'
import { getScoreBreakdown, isLiveScoring, formatMatchScore, formatNumber } from '../utils/scoring'
import { isDemoSession } from '../utils/demoProfile'
import { readGuestProfile, rememberGuestProgress } from '../utils/guestResults'
import { clearLastResult, notifyHistoryCleared } from '../utils/lastResult'
import { ButtonSpinner } from '../components/Skeleton'
import { updatePageMetadata } from '../utils/seo'
import LLMSettings from '../components/LLMSettings'
import FreePreview from '../components/FreePreview'
import { changeApplication, trackApplication } from '../utils/useApplications'
import { NAV_ICONS } from '../components/navIcons'
import SiteNav from '../components/SiteNav'
import ResultsNavigation from './results/ResultsNavigation'
import BestMatchPanel from './results/BestMatchPanel'
import AllProfessionsPanel from './results/AllProfessionsPanel'
import LearningRoadmapPanel, { orderSteps, stepMeta } from './results/LearningRoadmapPanel'
import HistoryFeedbackPanel from './results/HistoryFeedbackPanel'
import AdvisorDrawer from './results/AdvisorDrawer'
import AdvisorChat, { useAdvisorChat } from './results/AdvisorChat'
import { CourseCard, CourseFilters, CourseModal, ExtraCourses } from './results/Courses'
import { planDocument } from './results/planDocument'
import VacancyMatches from '../components/VacancyMatches'
import AppShell from '../components/AppShell'
import { PREREQUISITES } from '../data/prerequisites'
import { professionPath } from '../data/professionPages'
import { countryParam } from '../data/marketText'
import { portfolioProject } from '../data/portfolioProjects'
import { useMarket, useVacancyMatches } from '../utils/useMarketData'
import { formatDay } from '../components/MarketChart'
import { LLM_PROVIDERS } from '../utils/llmSettings'
import {
  clearRecommendationHistory,
  getLearningPath,
  getProgressImpact,
  getRecommendationHistory,
  getRecommendationState,
  saveCourseFilterPreferences,
  saveRoadmapProgress,
  filterCourses as fetchFilteredCourses
} from '../utils/api';
import { rememberReturn } from '../utils/authReturn'
import { printDocument } from '../utils/printDocument'
import { readTarget } from '../utils/targetProfession'
import { copyText } from '../utils/copyText'
import { cap } from '../utils/skillName'
import { CheckIcon, CopyIcon } from '../components/icons'
import {
  COURSE_FILTER_DEFAULTS, COURSE_FILTER_KEYS, activeCourseFilterCount, filterCourses, getCourseFilterOptions, getCourseProviderUrl, normalizeCourse,
  prioritizeCourses,
} from '../utils/courses'

/* ─── Constants ─────────────────────────────────────────────── */
// Roadmap steps and the assistant spell some skills differently ("powerbi" / "power bi").
const skillKey = skill => String(skill).toLowerCase().replace(/[\s._-]+/g, '')

const normalizeSkillKey = s => String(s || '').toLowerCase().replace(/[^a-z0-9+#]+/g, '_').replace(/^_+|_+$/g, '')
const flattenRoadmapSkills = roadmap => Object.entries(roadmap || {}).flatMap(([cat, skills]) =>
  (Array.isArray(skills) ? skills : []).map(skill => ({ cat, skill }))
)
const getProfessionSkillCoverage = (results, profession) => {
  const summary = results.roadmaps_by_profession?.[profession]
  const full = summary?.full ?? (profession === results.top_profession ? results.full_roadmap : null)
  const gap = summary?.gap ?? (profession === results.top_profession && results.roadmap_with_courses
    ? Object.fromEntries(Object.entries(results.roadmap_with_courses).map(([cat, skills]) => [cat, Object.keys(skills)])) : null)
  if (full == null || gap == null) return null
  const all = flattenRoadmapSkills(full)
  const missing = new Set(flattenRoadmapSkills(gap).map(({ cat, skill }) => `${cat}::${normalizeSkillKey(skill)}`))
  const isMissing = ({ cat, skill }) => missing.has(`${cat}::${normalizeSkillKey(skill)}`)
  return { total: all.length, known: all.filter(item => !isMissing(item)), missing: all.filter(isMissing), instead: summary?.instead }
}

/* ─── Progress Ring ──────────────────────────────────────────── */
function SkillDependencyTree({ roadmap, doneSkills, formSkills, knownSkills, t, lang }) {
  // The names a person typed and those the server read in them: "React" is react.js, and JavaScript comes with it.
  const profileSkills = new Set([...(formSkills || []), ...(knownSkills || [])].map(normalizeSkillKey))
  const learned = new Set([
    ...profileSkills,
    ...Array.from(doneSkills || []).map(key => normalizeSkillKey(key.split('::')[1] || key)),
  ])
  const items = flattenRoadmapSkills(Object.fromEntries(
    Object.entries(roadmap || {}).map(([cat, skills]) => [cat, skills.map(item => item.skill)])
  ))
  const enriched = items.map(item => {
    const key = normalizeSkillKey(item.skill)
    const prerequisites = PREREQUISITES[item.skill] || []
    const isDone = learned.has(key)
    const ready = prerequisites.every(dep => learned.has(normalizeSkillKey(dep)))
    return { ...item, key, prerequisites, isDone, ready }
  })
  if (!enriched.length) return null

  return (
    <section className={styles.dependencyPanel} aria-label={t.results.dependencyTree}>
      <header className={styles.dependencyHead}>
        <h3>{t.results.dependencyTree}</h3>
        <p className={styles.methodNote}>{t.review.dependencyNote}</p>
      </header>
      <div className={styles.dependencyTree}>
        {enriched.map(item => (
          <div key={`${item.cat}-${item.skill}`} data-skill={item.skill} className={`${styles.dependencyNode} ${item.isDone ? styles.dependencyDone : item.ready ? styles.dependencyReady : styles.dependencyLocked}`}>
            <div className={styles.dependencyNodeTop}>
              <h3>{cap(item.skill, lang)}</h3>
              <strong>{item.isDone ? profileSkills.has(item.key) ? t.review.fromProfile : t.review.selfMarked : item.ready ? t.results.ready : t.results.locked}</strong>
            </div>
            <div className={styles.dependencyPrereq}>
              {item.prerequisites.length > 0 && <span>{t.results.prerequisites}</span>}
              <div>
                {item.prerequisites.length
                  ? item.prerequisites.map(dep => (
                    <i key={dep} className={learned.has(normalizeSkillKey(dep)) ? styles.prereqDone : ''}>{cap(dep, lang)} — {profileSkills.has(normalizeSkillKey(dep)) ? t.review.fromProfile : learned.has(normalizeSkillKey(dep)) ? t.review.selfMarked : t.review.prerequisiteMissing}</i>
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
const TABS = ['best', 'all', 'roadmap', 'history']
// Without skills the ranking is only about demand, so the profession the plan was asked for opens instead of its first place.
const askedWithoutSkills = results => (results._formData?.skills?.length === 0 && readTarget(results.session_id)) || null

const tabInHistory = () => TABS.includes(window.history.state?.resultsTab) ? window.history.state.resultsTab : 'best'

export default function Results({ results: initialResults, formData, onBack, onRetry, onEditProfile, onRecalculate, onNewAnalysis, onHistorySelect, openAdvisor = false }) {
  const { t, lang, llmProvider, link } = useApp()
  const formatSkill = skill => cap(skill, lang)
  const { user } = useAuth()
  const [results,      setResults]      = useState(initialResults)
  // Whose state is loaded: on opening another result the one on the screen must not be sent as its own, not even once.
  const [stateOf, setStateOf] = useState(null)
  const stateLoaded = stateOf !== null && stateOf.id === results.session_id
  const [persistenceError, setPersistenceError] = useState('') // '', or what failed: 'load' the progress, 'save' it, 'open' another result
  const [loadAttempt, setLoadAttempt] = useState(0)
  const loadedFor = useRef(null)
  const unsent = useRef({}) // changes of the plan and the course filters the server does not have yet
  // What the server has, as JSON: opening a result must not write it back.
  const savedProgress = useRef(null)
  const savedFilters = useRef(null)

  // Each section is a step of the browser's history: Back from the plan returns to the overview, a refresh stays on it.
  const [tab, showTab] = useState(tabInHistory)
  const setTab = useCallback((key, { replace = false } = {}) => {
    showTab(key)
    if (tabInHistory() === key) return
    window.history[replace ? 'replaceState' : 'pushState']({ ...window.history.state, resultsTab: key }, '')
  }, [])
  useEffect(() => {
    const sync = () => showTab(tabInHistory())
    window.addEventListener('popstate', sync)
    return () => window.removeEventListener('popstate', sync)
  }, [])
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
    if (results?._isDemo || isDemoSession(results?.session_id)) return // the example's skills are not the visitor's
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
  const [selectedProf, setSelectedProf] = useState(() => askedWithoutSkills(initialResults))
  const [copied,       setCopied]       = useState(null)
  const [rightOpen,    setRightOpen]    = useState(openAdvisor)
  const closeAdvisor = useCallback(() => setRightOpen(false), [])
  useEffect(() => { if (openAdvisor) setRightOpen(true) }, [openAdvisor])
  const [cardKey,      setCardKey]      = useState(0)
  const [copiedMsg,    setCopiedMsg]    = useState(null)
  const [activeCourse, setActiveCourse] = useState(null)   // ← for course modal
  const closeCourse = useCallback(() => setActiveCourse(null), [])
  const [categoryOrder, setCategoryOrder] = useState([])
  const [skillOrders, setSkillOrders] = useState({})
  const [history, setHistory] = useState([])
  const [historyLoading, setHistoryLoading] = useState(false)
  const [savedCurrent, setSavedCurrent] = useState(false)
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

  useEffect(() => {
    setResults(initialResults)
    setSelectedProf(askedWithoutSkills(initialResults))
    setSavedCurrent(false)
  }, [initialResults])

  const top_profession = results.top_profession
  // Skills the server does not know take no part in the ranking; with none known it is only about demand.
  const unknownSkills = results.unrecognized_skills || []
  const profileSkills = results._formData?.skills
  const noSkills = Array.isArray(profileSkills) && unknownSkills.length >= profileSkills.length
  // Known skills that no profession on the market asks for: the first place is again only about demand.
  const fits = Object.values(results.skill_scores || {})
  const noFit = !noSkills && fits.length > 0 && fits.every(score => !score)
  const byDemand = noSkills || noFit
  const profileNotice = [unknownSkills.length ? t.review[noSkills ? 'unrecognizedAll' : 'unrecognized'](unknownSkills.map(name => {
    const meant = results.skill_suggestions?.[name]
    return meant ? t.review.perhaps(name, cap(meant, lang)) : name
  }).join(', '))
    : noSkills ? t.review.incompleteProfile : '', noFit ? t.review.noFit : ''].filter(Boolean).join(' ')
  const initialChat = byDemand ? t.results.initialChatDemand : t.results.initialChat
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

  const greeting = initialChat ? initialChat(profLabel(top_profession)) : `Your top match is ${profLabel(top_profession)}.`
  const chat = useAdvisorChat({ sessionId: results.session_id, greeting, careerContext: advisorCareerContext })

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
  const shownResult = useRef(null)
  shownResult.current = results.session_id
  const queueChange = (kind, value, body) => { unsent.current[`${kind} ${results.session_id}`] = { kind, id: results.session_id, value, body } }
  const dropChange = kind => {
    const key = `${kind} ${results.session_id}`
    if (!unsent.current[key]?.sending) delete unsent.current[key]
  }
  const sendChanges = options => Object.entries(unsent.current).forEach(([key, change]) => {
    if (change.sending) return
    change.sending = true
    const [save, saved] = change.kind === 'filters' ? [saveCourseFilterPreferences, savedFilters] : [saveRoadmapProgress, savedProgress]
    if (change.id === shownResult.current) saved.current = change.body
    save(change.id, change.value, ...options ? [options] : []).then(() => {
      if (unsent.current[key] === change) delete unsent.current[key]
      if (!Object.keys(unsent.current).length) setPersistenceError(current => current === 'save' ? '' : current)
    }).catch(() => {
      change.sending = false
      if (change.id === shownResult.current && unsent.current[key] === change) saved.current = 'unsaved'
      setPersistenceError('save')
    })
  })
  const sendNow = useRef(sendChanges)
  sendNow.current = sendChanges
  // Marks made just before leaving, or while there was no connection, are sent too.
  useEffect(() => {
    const onHide = () => sendNow.current({ keepalive: true })
    const onOnline = () => sendNow.current()
    window.addEventListener('pagehide', onHide)
    window.addEventListener('online', onOnline)
    return () => { window.removeEventListener('pagehide', onHide); window.removeEventListener('online', onOnline); onHide() }
  }, [results.session_id])
  useEffect(() => {
    const keys = Object.keys(roadmapAdapted)
    setCategoryOrder(keys)
    setSkillOrders(Object.fromEntries(keys.map(cat => [cat, roadmapAdapted[cat].map(item => item.skill)])))
    // Loading again after a failure keeps what was marked in the meantime.
    const madeHere = loadedFor.current === results.session_id ? doneSkills : new Set()
    loadedFor.current = results.session_id
    if (!madeHere.size) setDoneSkills(new Set())
    setPriority([])
    setWeeklyHours(null)
    setRemindWeekly(false)
    setCourseFilters(COURSE_FILTER_DEFAULTS)
    let cancelled = false
    setStateOf(null)
    setPersistenceError('')
    if (results.session_id) {
      getRecommendationState(results.session_id)
        .then(state => {
          if (cancelled) return
          const serverProgress = state.progress || {}
          const guestFallback = !user ? readGuestProfile(results.session_id)?.progress : null
          const hasServerProgress = (Array.isArray(serverProgress.doneSkills) && serverProgress.doneSkills.length > 0)
            || Boolean(serverProgress.selectedProfession)
          const progress = hasServerProgress ? serverProgress : (guestFallback || serverProgress)
          if (Array.isArray(progress.doneSkills)) setDoneSkills(new Set([...progress.doneSkills, ...madeHere]))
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
          savedProgress.current = progress === serverProgress && !madeHere.size ? { profession: progress.selectedProfession } : 'unsaved'
          savedFilters.current = null
          setStateOf({ id: results.session_id })
        })
        .catch(() => { if (!cancelled) setPersistenceError('load') })
    } else {
      setStateOf({ id: results.session_id })
    }
    return () => { cancelled = true }
  }, [resultStorageKey, loadAttempt])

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
    // So is the one a plan without skills was asked for: only this tab knows it.
    if (typeof loaded === 'object') {
      savedProgress.current = (loaded?.profession ? loaded.profession === activeProfName : !askedWithoutSkills(results)) ? body : 'unsaved'
    }
    if (savedProgress.current === body) { dropChange('progress'); return }
    queueChange('progress', payload, body)
    const timer = setTimeout(() => sendNow.current(), 350)
    return () => clearTimeout(timer)
  }, [doneSkills, categoryOrder, skillOrders, activeProfName, results.session_id, stateLoaded, priority, weeklyHours, remindWeekly])

  useEffect(() => {
    if (!results.session_id || !stateLoaded) return
    const body = JSON.stringify(courseFilters)
    if (savedFilters.current === null) savedFilters.current = body
    if (savedFilters.current === body) { dropChange('filters'); return }
    queueChange('filters', courseFilters, body)
    const timer = setTimeout(() => sendNow.current(), 350)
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
      const added = (action.skills || []).filter(skill => !known.has(skillKey(skill))).map(skill => cap(skill))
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
        lines.push(`  - ${formatSkill(s.skill)}`)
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
      setFilteredRoadmap(null)
      setFilterLoading(false)
      return
    }
    if (!gapSkillsList.length) {
      setFilteredRoadmap(null)
      setFilterLoading(false)
      return
    }

    let cancelled = false
    setFilterLoading(true)

    fetchFilteredCourses(gapSkillsList, toBackendFilters(courseFilters), lang)
      .then(data => {
        if (cancelled) return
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
  const opening = useRef(null) // the last one asked for wins, whichever answer comes first
  const openHistoryItem = async item => {
    const sessionId = item.results.session_id
    opening.current = sessionId
    let state
    try {
      state = await getRecommendationState(sessionId)
    } catch {
      setPersistenceError('open')
      return
    }
    if (opening.current !== sessionId) return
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

  const clearHistory = async () => {
    if (!window.confirm(t.review.clearHistoryConfirm)) return
    try {
      await clearRecommendationHistory()
      setHistory([])
      clearLastResult()
      notifyHistoryCleared()
      setPersistenceError(current => (current === 'clear' ? '' : current))
    } catch {
      setPersistenceError('clear')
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

  const handleExportPdf = () => {
    printDocument(planDocument({
      t, lang, results, formData, professions: sorted, scoreRows: ALL_SCORE_ROWS, activeProf, activeProfName, roadmap: roadmapAdapted,
      doneSkills, doneSteps: doneRoadmapSteps, totalSteps: totalRoadmapSteps, matches: matches?.data, impact: progressImpact?.data,
      marketUpdated: market.data?.updated, profLabel, catLabel, skillWord,
    }))
  }

  const layoutClass = `${styles.layout} ${!rightOpen ? styles.layoutRightClosed : ''}`

  const gapData = results.roadmaps_by_profession?.[activeProfName]?.gap
    ?? (activeProfName === top_profession && results.roadmap_with_courses
      ? Object.fromEntries(Object.entries(results.roadmap_with_courses).map(([cat, skills]) => [cat, Object.keys(skills)]))
      : null)
  const missingSkills = gapData ? flattenRoadmapSkills(gapData) : null
  const profile = results._formData || formData || {}
  const country = profile.country === 'RU' ? 'RU' : 'KZ' // results saved before the choice are Kazakhstan's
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
      Promise.resolve(getProgressImpact(activeProfName, profile.skills || [], Array.from(doneSkills), { ...countryParam(country), signal: controller.signal }))
        .then(data => { if (!controller.signal.aborted) setProgressImpact({ loading: false, data: data || null }) })
        .catch(() => { if (!controller.signal.aborted) setProgressImpact({ loading: false, data: null }) })
    }, 400)
    return () => { clearTimeout(timer); controller.abort() }
  }, [activeProfName, profileSkillsKey, doneSkillsKey, tab, country])

  const matches = useVacancyMatches(activeProfName, profile.skills || [], country)
  const learnedSkills = useMemo(() => {
    const known = new Set((profile.skills || []).map(skillKey))
    return [...new Set(Array.from(doneSkills).map(key => key.split('::')[1] || key))].filter(skill => !known.has(skillKey(skill))).sort()
  }, [profileSkillsKey, doneSkillsKey])
  // The plan as one ordered path, for the plan and the overview's next step.
  const [learningPath, setLearningPath] = useState({ loading: false, data: null, error: false })
  const pathKey = `${activeProfName}\u0001${profileSkillsKey}${lang}${country}`
  useEffect(() => {
    if (!activeProfName || (tab !== 'best' && tab !== 'roadmap')) return undefined
    if (learningPath.data?.profession === activeProfName && learningPath.key === pathKey) return undefined
    const controller = new AbortController()
    setLearningPath(prev => ({ ...prev, loading: true, error: false }))
    Promise.resolve(getLearningPath(activeProfName, profile.skills || [], lang, { ...countryParam(country), signal: controller.signal }))
      .then(data => { if (!controller.signal.aborted) setLearningPath({ loading: false, data: data || null, error: false, key: pathKey }) })
      .catch(() => { if (!controller.signal.aborted) setLearningPath({ loading: false, data: null, error: true }) })
    return () => controller.abort()
  }, [activeProfName, profileSkillsKey, lang, tab, country])
  const planNextEntry = orderSteps(orderedRoadmapEntries, learningPath.data?.profession === activeProfName ? learningPath.data.steps : null, priority)
    .find(entry => !doneSkills.has(`${entry.cat}::${entry.item.skill}`))
  // Until the path is here its first step is not known: the order of the categories would name another skill for a second.
  const planNextPending = !learningPath.error && learningPath.key !== pathKey
  const planNext = planNextEntry ? {
    skill: formatSkill(planNextEntry.item.skill),
    meta: stepMeta(planNextEntry.step, null, t, { first: doneSkills.size === 0 }),
    course: prioritizeCourses(filterCourses(planNextEntry.item.courses || [], COURSE_FILTER_DEFAULTS))[0] || null,
  } : null
  // The target chosen in the form: its place while another profession is open, or why the ranking does not have it.
  const target = readTarget(results.session_id)
  const targetRank = professionRanks[target]
  const targetNotice = !target || target === activeProfName ? null : targetRank
    ? <p className={styles.profileNotice} data-target>{t.review.targetRanked(profLabel(target), targetRank, rankedProfessions.length)}{' '}
      <button type="button" className={styles.secondaryAction} onClick={() => handleSelectProf(target)}>{t.review.openCareer(profLabel(target))}</button></p>
    : <p className={styles.profileNotice} data-target>{t.review.targetMissing(profLabel(target))}{isLiveScoring(results) && ` ${t.review.targetMissingWhy}`}{' '}
      <a className={styles.guestSignIn} href={link(`/market?profession=${encodeURIComponent(target)}${country === 'RU' ? '&country=ru' : ''}`)}>{t.shell.marketFor(profLabel(target))}</a></p>
  const showVacancies = () => {
    setTab('best')
    setTimeout(() => {
      const title = document.getElementById('vacancy-matches-title')
      title?.focus({ preventScroll: true })
      title?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }, 50)
  }
  const market = useMarket(activeProfName, 30, { country })
  // The PDF lists the vacancies and the day of the data: pressed before they load, it came out without them.
  const pdfWaits = matches.status === 'loading' || market.status === 'loading'
  const isDemo = results._isDemo || isDemoSession(results.session_id)
  const hasNotice = isDemo || !user || persistenceError

  // A result from the same day, or of another market, says nothing about progress; compare with one made at least a day
  // before this one, so an old result opened again is not compared with a later one.
  const madeAt = new Date(history.find(item => item.results?.session_id === results.session_id)?.createdAt || Date.now()).getTime()
  const previousItem = useMemo(() => (user && history.find(item => item.results?.session_id
    && item.results.session_id !== results.session_id
    && (item.results._formData?.country === 'RU' ? 'RU' : 'KZ') === country
    && madeAt - new Date(item.createdAt).getTime() >= 24 * 60 * 60 * 1000)) || null, [user, history, results.session_id, country, Math.floor(madeAt / 60000)])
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

  const resultsHomeLink = <a href={link('/')} onClick={event => { if (onBack) { event.preventDefault(); onBack() } }}>{t.shell.results}</a>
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
        nav={<SiteNav country={country} results={<ResultsNavigation tabs={tabs} activeTab={tab} onTabChange={setTab} label={t.shell.navLabel} />} />}
        crumbs={shellCrumbs}
        actions={<>
          {market.data?.updated && <span className={styles.dataDate}>{t.shell.dataOn(formatDay(market.data.updated, lang))}</span>}
          <button type="button" className={`${styles.barButton} ${styles.assistantBarBtn}`} data-assistant-open aria-label={aiCtaInfo.buttonFull}
            title={!user && !llmProvider ? t.experience.signInRequired : undefined} onClick={handleOpenAiAdvisor}>
            <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>
            <span className={styles.assistantLabel}>{t.shell.assistant}</span>
          </button>
          <button type="button" className={`${styles.barButton} ${styles.desktopShareBtn}`} onClick={handleShare}>
            {copied === 'share' ? t.results.copied : t.shell.share}
          </button>
          <span className="visuallyHidden" role="status">{copied || copiedMsg ? t.results.copied : ''}</span>
          <div className={styles.actionsDisclosure} ref={moreMenu}>
          <button ref={moreTrigger} type="button" className={styles.barButton} aria-expanded={moreOpen} onClick={() => setMoreOpen(open => !open)}>
            {t.shell.more}
          </button>
          {moreOpen && <div className={styles.actionsMenu} onClick={event => { if (event.target.closest('button:not(:disabled)')) { setMoreOpen(false); moreTrigger.current?.focus() } }}>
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
          <button type="button" className={styles.actionBtn} onClick={handleExportPdf} disabled={pdfWaits} aria-busy={pdfWaits || undefined}>
            {pdfWaits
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
          <p className={styles.profileCount}>{t.shell.skillsCount((profile.skills || []).length)}{country === 'RU' && ` · ${t.shell.marketPage.countries.RU}`}</p>
          <button type="button" className={styles.profileEdit} onClick={() => onEditProfile ? onEditProfile(profile) : onRetry?.()}>{t.shell.editSkills}</button>
        </>}>
      <div className={styles.main}>
        <h1 className="visuallyHidden" ref={resultHeading} tabIndex={-1}>{t.results.title}</h1>
        {hasNotice ? <div className={styles.sessionNotice}>
            {isDemo && <span className={styles.demoBadge}>{t.review.demoLabel}</span>}
            {!user ? <p className={styles.guestNotice}>{t.beta.guestResultsNotice}{' '}
              <a className={styles.guestSignIn} href="#login" onClick={() => rememberReturn()}>{t.beta.signInToSave}</a></p>
              : isDemo && <p>{t.experience.temporary}</p>}
            {persistenceError && <p role="alert">{{ load: t.beta.progressLoadError, save: t.beta.saveError, open: t.review.resultWaitingTitle, clear: t.beta.clearHistoryError }[persistenceError]}{' '}
              {persistenceError === 'load' && <button type="button" className={styles.noticeButton} onClick={() => setLoadAttempt(n => n + 1)}>{t.product.retry}</button>}
              {persistenceError === 'save' && <button type="button" className={styles.noticeButton} onClick={() => sendChanges()}>{t.beta.saveNow}</button>}</p>}
          </div> : <span hidden />}
        <div className={tab === 'history' ? styles.historyFeedbackLayout : undefined}>
        <div className={styles.tabContent} id="results-panel" role="tabpanel" aria-labelledby={`results-tab-${tab}`} key={tab === 'all' ? 'all' : `${tab}${activeProfName}${cardKey}`}>

          {/* ─ BEST MATCH ─ */}
          {tab === 'history' && <HistoryFeedbackPanel results={results} history={history} loading={historyLoading} user={user} t={t} lang={lang} profLabel={profLabel}
            onOpen={openHistoryItem} onCurrent={() => setTab('best')} onClear={clearHistory} />}
          {tab === 'best' && activeProf && (
            <BestMatchPanel profession={activeProf} rank={professionRanks[activeProf.name]} total={rankedProfessions.length}
              isTop={activeProf.name === top_profession} byDemand={byDemand} name={profLabel(activeProf.name)} t={t} profLabel={profLabel} headingRef={careerHeading}
              alternatives={rankedProfessions.filter(p => p.name !== activeProf.name).slice(0, 3)} ranks={professionRanks}
              onSelect={handleSelectProf} onRoadmap={() => setTab('roadmap')} onCompare={() => setTab('all')} onVacancies={showVacancies}
              country={country} matches={matches} market={market} missingSkills={missingSkills}
              progressImpact={progressImpact} hasMarkedSkills={doneSkills.size > 0} previousVisit={previousVisit} planNext={planNext} planNextPending={planNextPending}
              incompleteProfile={profileNotice ? <p className={styles.profileNotice}>{profileNotice} <button type="button" className={styles.secondaryAction} onClick={() => onEditProfile ? onEditProfile(profile) : onRetry?.()}>{unknownSkills.length || noFit ? t.shell.editSkills : t.review.addSkills}</button></p> : null} targetNotice={targetNotice}
              scoring={<ScoringFormulaHeader results={results} profession={activeProf.name} t={t} />}
              vacancies={(!noSkills || learnedSkills.length > 0) && <VacancyMatches profession={activeProf.name} skills={profile.skills || []} learned={learnedSkills} matches={matches} country={country} />}
            />
          )}

          {/* ─ ALL PROFESSIONS ─ */}
          {tab === 'all' && !targetRank && targetNotice}
          {tab === 'all' && (
            <AllProfessionsPanel professions={sorted} selected={activeProf} ranks={professionRanks} topName={byDemand ? null : top_profession} formatSkill={formatSkill}
              marketTrackCount={Object.keys(results.demand_scores || {}).length}
              profLabel={profLabel} t={t} sortOptions={SORT_OPTIONS} sortBy={sortBy} onSort={setSortBy}
              onSelect={setSelectedProf} onOpenDetails={() => { detailFocusRequested.current = true; setTab('best') }}
            />
          )}

          {/* ─ ROADMAP ─ */}
          {tab === 'roadmap' && (
            <LearningRoadmapPanel
              profession={profLabel(activeProfName)} onAddSkills={!isDemo && profile.skills?.length === 0 ? () => (onEditProfile ? onEditProfile(profile) : onRetry?.()) : null} entries={orderedRoadmapEntries} total={totalRoadmapSteps} completed={doneRoadmapSteps}
              doneSkills={doneSkills} onToggleSkill={toggleSkill} path={learningPath.data?.profession === activeProfName || learningPath.loading || learningPath.error ? learningPath : null}
              impact={progressImpact} onShowVacancies={showVacancies} covered={missingSkills?.length === 0} priority={priority} lang={lang}
              weeklyHours={weeklyHours} onWeeklyHours={setWeeklyHours} project={portfolioProject(activeProfName, lang)}
              remind={user && !isDemo && results.session_id ? { on: remindWeekly, set: setRemindWeekly } : null}
              t={t} formatSkill={formatSkill} showRejections={!isDemo} demand={matches.status === 'done' ? matches.data.market?.skills : null}
              fallbackNotice={activeProfName !== top_profession && !results.roadmaps_by_profession?.[activeProfName]?.roadmap_with_courses && rawRoadmap ? t.review.roadmapFallback(profLabel(top_profession)) : null}
              dependencies={<SkillDependencyTree roadmap={roadmapAdapted} doneSkills={doneSkills} formSkills={results._formData?.skills} knownSkills={activeProf?.skillCoverage?.known.map(item => item.skill)} t={t} lang={lang} />}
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
        <div role="group" className="advisorModes" aria-label={t.results.chatTitle}>
          <button type="button" data-mode="preview" aria-pressed={advisorMode === 'preview'} onClick={() => setAdvisorMode('preview')}>{t.experience.modeFree}</button>
          <button type="button" data-mode="byok" aria-pressed={advisorMode === 'byok'} onClick={() => setAdvisorMode('byok')}>{t.experience.modeKey}</button>
        </div>
        <div className={styles.advisorPreview} hidden={advisorMode !== 'preview'}><FreePreview key={results.session_id} sessionId={results.session_id} careerContext={advisorCareerContext} onByok={() => setAdvisorMode('byok')} onAction={runAssistantAction} profLabel={profLabel} formatSkill={formatSkill} /></div>
        <div className={styles.advisorByok} hidden={advisorMode !== 'byok'}>
        <LLMSettings />
        {llmProvider && <AdvisorChat chat={chat} greeting={greeting} copiedMsg={copiedMsg} setCopiedMsg={setCopiedMsg} onAction={runAssistantAction} profLabel={profLabel} />}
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
