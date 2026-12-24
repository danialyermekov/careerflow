import { useEffect, useRef, useState } from 'react'
import { useApp } from '../context/AppContext'
import { formatNumber } from '../utils/scoring'
import { track } from '../utils/usage'
import { useVacancyMatches } from '../utils/useMarketData'
import { EmptyState, ErrorState } from './DataState'
import { SkeletonCards } from './Skeleton'
import ApplyButton from './ApplyButton'
import { useAuth } from '../context/AuthContext'
import { rememberReturn } from '../utils/authReturn'
import styles from './VacancyMatches.module.css'
import { SOURCE_NAMES, sourceName, sourceSite, vacanciesText } from '../data/marketText'

export const PAGE_SIZE = 10
const PHONE_PAGE_SIZE = 5
const PHONE = '(max-width: 760px)'

// Five cards a page on a phone, where each takes most of the screen.
const phoneQuery = () => (typeof window !== 'undefined' && window.matchMedia ? window.matchMedia(PHONE) : null)

function usePageSize() {
  const [phone, setPhone] = useState(() => !!phoneQuery()?.matches)
  useEffect(() => {
    const query = phoneQuery()
    if (!query) return undefined
    const update = () => setPhone(query.matches)
    query.addEventListener?.('change', update)
    return () => query.removeEventListener?.('change', update)
  }, [])
  return phone ? PHONE_PAGE_SIZE : PAGE_SIZE
}

const SOURCES = ['hh', 'freehire', 'himalayas', 'remoteok']
const LEVELS = ['junior', 'middle', 'senior', 'lead', 'unknown']
const SENIORITY_GROUP = { intern: 'junior', 'entry-level': 'junior', 'mid-level': 'middle', senior: 'senior', manager: 'lead', director: 'lead' }
const jobLevel = job => SENIORITY_GROUP[String(job.seniority || '').toLowerCase()] || 'unknown'
const jobPlace = (job, country) => (job.location_country === country ? 'country' : 'remote')
const SKILL_LABELS = {
  sql: 'SQL', aws: 'AWS', gcp: 'GCP', llm: 'LLM', dbt: 'dbt', vba: 'VBA', sas: 'SAS', php: 'PHP', 'c#': 'C#', 'c++': 'C++',
  powerbi: 'Power BI', 'react.js': 'React', 'vue.js': 'Vue', 'angular.js': 'Angular', 'next.js': 'Next.js', 'node.js': 'Node.js',
  postgresql: 'PostgreSQL', mongodb: 'MongoDB', 'no-sql': 'NoSQL', numpy: 'NumPy', 'scikit-learn': 'scikit-learn',
  pytorch: 'PyTorch', tensorflow: 'TensorFlow', fastapi: 'FastAPI', javascript: 'JavaScript', typescript: 'TypeScript',
  elasticsearch: 'Elasticsearch', github: 'GitHub', r: 'R', go: 'Go', c: 'C', html: 'HTML', css: 'CSS',
  'rest api': 'REST API', graphql: 'GraphQL', grpc: 'gRPC', 'ci/cd': 'CI/CD', ios: 'iOS', mlops: 'MLOps', nlp: 'NLP',
  rag: 'RAG', etl: 'ETL', 'a/b testing': 'A/B testing', bigquery: 'BigQuery', clickhouse: 'ClickHouse', rabbitmq: 'RabbitMQ',
  'ruby on rails': 'Ruby on Rails', 'react native': 'React Native', 'power bi': 'Power BI', sql_server: 'SQL Server',
  'sql server': 'SQL Server', 'ms sql': 'MS SQL', mysql: 'MySQL', 'tableau': 'Tableau', 'excel': 'Excel',
  dwh: 'DWH', bi: 'BI', crm: 'CRM', erp: 'ERP', vpn: 'VPN', jira: 'Jira',
  bpmn: 'BPMN', uml: 'UML', siem: 'SIEM', soc: 'SOC', iam: 'IAM', owasp: 'OWASP', 'iso 27001': 'ISO 27001', '1c': '1C',
  xml: 'XML', soap: 'SOAP', sap: 'SAP', itil: 'ITIL', pmp: 'PMP', jmeter: 'JMeter', vmware: 'VMware', 'ms project': 'MS Project',
  'adobe photoshop': 'Adobe Photoshop', 'adobe illustrator': 'Adobe Illustrator', 'adobe after effects': 'Adobe After Effects',
  'adobe indesign': 'Adobe InDesign', 'active directory': 'Active Directory', 'windows server': 'Windows Server',
  'microsoft 365': 'Microsoft 365', 'ux research': 'UX research', requirements: 'Requirements analysis',
  bitrix: '1C-Bitrix', 'ms sql server': 'MS SQL Server', datalens: 'DataLens', nestjs: 'NestJS', 'entity framework': 'Entity Framework',
  'unreal engine': 'Unreal Engine', pytest: 'pytest', nginx: 'nginx', 'yandex cloud': 'Yandex Cloud', voip: 'VoIP',
  'pc hardware': 'PC hardware', dlp: 'DLP', fstec: 'FSTEC / 152-FZ', plc: 'PLC / SCADA', fpga: 'FPGA',
}
export const skillLabel = skill => SKILL_LABELS[String(skill).toLowerCase()] || skill.charAt(0).toUpperCase() + skill.slice(1)

export function salaryText(job, lang, t) {
  if (!job.salary_min && !job.salary_max) return null
  const format = value => {
    try {
      return new Intl.NumberFormat(lang === 'kk' ? 'kk-KZ' : lang, { style: 'currency', currency: job.salary_currency || 'USD', currencyDisplay: 'narrowSymbol', maximumFractionDigits: 0 }).format(value)
    } catch { return `${value} ${job.salary_currency || ''}`.trim() }
  }
  const range = job.salary_min && job.salary_max && job.salary_min !== job.salary_max
    ? `${format(job.salary_min)} – ${format(job.salary_max)}` : format(job.salary_min || job.salary_max)
  const period = { annual: t.perYear, year: t.perYear, month: t.perMonth, monthly: t.perMonth, hour: t.perHour, hourly: t.perHour }[job.salary_period] || ''
  return `${range}${period}`
}

function workplace(job, t, country) {
  if (job.eligibility === 'kz_listed' || job.eligibility === 'ru_listed') return t.kzListed
  if (job.worldwide) return t.worldwide
  if (job.is_remote === false) return job.location_country === country ? t.onsiteKz : null
  return t.remote
}

function VacancyCard({ job, lang, t, country }) {
  const place = workplace(job, t, country)
  const source = sourceSite(job, SOURCE_NAMES)
  const seniority = t.seniority[job.seniority] || job.seniority
  const salary = salaryText(job, lang, t)
  const hasMeta = Boolean(job.company || seniority || salary)
  return <li className={styles.row}>
    <div className={styles.jobMain}>
      {/* Remote OK's API terms require a followed link back, so no rel="nofollow". */}
      <h3 className={styles.jobTitle}>
        <a className={styles.jobLink} href={job.url} target="_blank" rel="noopener noreferrer" onClick={() => track('vacancy_opened', 'results', job.source)}>{job.title}</a>
      </h3>
      {hasMeta && <p className={styles.meta}>
        {job.company && <span className={styles.company} title={job.company}>{job.company}</span>}
        {job.company && (seniority || salary) && <span className={styles.metaSep} aria-hidden="true">·</span>}
        {seniority && <span className={styles.metaItem}>{seniority}</span>}
        {seniority && salary && <span className={styles.metaSep} aria-hidden="true">·</span>}
        {salary && <span className={styles.metaItem}>{salary}</span>}
      </p>}
      {!!job.matched_skills.length && <p className={styles.have}>{t.have}: {job.matched_skills.map(skillLabel).join(', ')}</p>}
      {!!job.nice_skills?.length && <p className={styles.nice}>{t.nice}: {job.nice_skills.map(skillLabel).join(', ')}</p>}
    </div>
    <span className={styles.place} data-empty={!place || undefined}>{place || '—'}</span>
    <div className={styles.gaps} data-empty={!job.missing_skills.length || undefined}>{job.missing_skills.length
      ? <><span className={styles.gapLabel}>{t.learn}:</span>{job.missing_skills.map(skill => <span key={skill} className={styles.missing}>{skillLabel(skill)}</span>)}</>
      : <span className={styles.none}>{t.nothingToLearn}</span>}</div>
    <div className={styles.actions}>
      <span className={styles.sourceBadge}>{source}</span>
      <ApplyButton job={job} place="results" />
    </div>
  </li>
}

function pageItems(current, total) {
  if (total <= 7) return Array.from({ length: total }, (_, index) => index + 1)
  if (current <= 4) return [1, 2, 3, 4, 5, 'ellipsis-end', total]
  if (current >= total - 3) return [1, 'ellipsis-start', total - 4, total - 3, total - 2, total - 1, total]
  return [1, 'ellipsis-start', current - 1, current, current + 1, 'ellipsis-end', total]
}

// Pass `matches` (from useVacancyMatches) to share one request with the rest of the page.
export default function VacancyMatches({ profession, professionLabel, skills, matches, country = 'KZ' }) {
  const { lang, t, link } = useApp()
  const { user } = useAuth()
  const text = vacanciesText(t.vacancies, country)
  const ftext = text.filters
  const pagText = t.shell.vacanciesPagination
  const own = useVacancyMatches(matches ? null : profession, skills, country)
  const state = matches || own
  const [view, setView] = useState('matched')
  const [level, setLevel] = useState('')
  const [place, setPlace] = useState('')
  const [source, setSource] = useState('')
  const [query, setQuery] = useState('')
  const [hasSalary, setHasSalary] = useState(false)
  const [page, setPage] = useState(1)
  const listRef = useRef(null)
  const focusPending = useRef(false)
  const data = state.data
  useEffect(() => {
    if (data) {
      setView('matched')
      setLevel('')
      setPlace('')
      setSource('')
      setQuery('')
      setHasSalary(false)
      setPage(1)
    }
  }, [data])

  const switchView = next => {
    setView(next)
    setPage(1)
  }

  const updateFilter = setter => value => {
    setter(value)
    setPage(1)
  }

  const resetFilters = () => {
    setLevel('')
    setPlace('')
    setSource('')
    setQuery('')
    setHasSalary(false)
    setPage(1)
  }

  const allJobs = data ? [...(data.ready || []), ...(data.almost || [])] : []
  const qNorm = query.trim().toLowerCase()
  const hasFilters = Boolean(level || place || source || qNorm || hasSalary)
  const scopedJobs = allJobs.filter(job => {
    if (level && jobLevel(job) !== level) return false
    if (place && jobPlace(job, country) !== place) return false
    if (source && job.source !== source) return false
    if (hasSalary && !(job.salary_min > 0 || job.salary_max > 0)) return false
    if (qNorm && !`${job.title || ''} ${job.company || ''}`.toLowerCase().includes(qNorm)) return false
    return true
  })

  const exactJobs = scopedJobs.filter(job => (job.missing_skills || []).length === 0)
  const oneJobs = scopedJobs.filter(job => (job.missing_skills || []).length === 1)
  const almostJobs = scopedJobs.filter(job => (job.missing_skills || []).length >= 2)
  const buckets = { matched: scopedJobs, exact: exactJobs, one: oneJobs, almost: almostJobs }

  const pageSize = usePageSize()
  const jobs = buckets[view] || []
  const totalPages = Math.max(1, Math.ceil(jobs.length / pageSize))
  const currentPage = Math.min(page, totalPages)
  const start = (currentPage - 1) * pageSize
  const visibleJobs = jobs.slice(start, start + pageSize)
  const fmt = n => formatNumber(n, lang)

  const goToPage = nextPage => {
    const clamped = Math.max(1, Math.min(totalPages, nextPage))
    if (clamped === currentPage) return
    focusPending.current = true
    setPage(clamped)
  }

  useEffect(() => {
    if (!focusPending.current) return
    focusPending.current = false
    const reduced = typeof window !== 'undefined' && typeof window.matchMedia === 'function'
      && window.matchMedia('(prefers-reduced-motion: reduce)').matches
    listRef.current?.scrollIntoView?.({ behavior: reduced ? 'auto' : 'smooth', block: 'start' })
    listRef.current?.focus({ preventScroll: true })
  }, [currentPage])

  const emptyMessage = hasFilters
    ? text.filteredEmpty
    : view === 'exact'
      ? text.exactEmpty
      : view === 'one'
        ? text.oneEmpty
        : text.almostEmpty

  return <section className={styles.panel} aria-labelledby="vacancy-matches-title" aria-busy={state.status === 'loading'}>
    <header className={styles.head}>
      <h2 id="vacancy-matches-title">{text.title}</h2>
      {data && !!data.total && <div className={styles.toggle} role="group" aria-label={text.title}>
        <button type="button" aria-pressed={view === 'matched'} onClick={() => switchView('matched')}>{text.allMatched(scopedJobs.length)}</button>
        <button type="button" aria-pressed={view === 'exact'} onClick={() => switchView('exact')}>{text.exact(exactJobs.length)}</button>
        <button type="button" aria-pressed={view === 'one'} onClick={() => switchView('one')}>{text.oneAway(oneJobs.length)}</button>
        <button type="button" aria-pressed={view === 'almost'} onClick={() => switchView('almost')}>{text.almost(almostJobs.length)}</button>
      </div>}
    </header>
    {state.status === 'loading' && <SkeletonCards count={3} rows={2} label={text.loading} />}
    {state.status === 'error' && <ErrorState message={text.error} retryLabel={t.product.retry} onRetry={state.retry} />}
    {data && !data.total && <EmptyState message={text.noJobs} />}
    {data && !!data.total && <>
      <p className={styles.summary}>{text.summary(data.total, professionLabel, data.days)}{!user && <> <a href={link('/#login')} onClick={() => rememberReturn()}>{t.applications.signInTitle}</a></>}</p>
      <div className={styles.filters}>
        <input
          type="search"
          className={styles.filterSearch}
          aria-label={ftext.searchLabel}
          placeholder={ftext.searchPlaceholder}
          value={query}
          onChange={event => updateFilter(setQuery)(event.target.value)}
        />
        <select className={styles.filterSelect} aria-label={ftext.level} value={level} onChange={event => updateFilter(setLevel)(event.target.value)}>
          <option value="">{ftext.allLevels}</option>
          {LEVELS.map(key => <option key={key} value={key}>{t.shell.seniority[key]}</option>)}
        </select>
        <select className={styles.filterSelect} aria-label={ftext.place} value={place} onChange={event => updateFilter(setPlace)(event.target.value)}>
          <option value="">{ftext.allPlaces}</option>
          <option value="country">{ftext.country}</option>
          <option value="remote">{ftext.remote}</option>
        </select>
        <select className={styles.filterSelect} aria-label={ftext.source} value={source} onChange={event => updateFilter(setSource)(event.target.value)}>
          <option value="">{ftext.allSources}</option>
          {SOURCES.map(key => <option key={key} value={key}>{sourceName(key, country)}</option>)}
        </select>
        <label className={styles.filterCheck}>
          <input type="checkbox" checked={hasSalary} onChange={event => updateFilter(setHasSalary)(event.target.checked)} />
          <span>{ftext.withSalary}</span>
        </label>
        {hasFilters && <button type="button" className={styles.filterReset} onClick={resetFilters}>{ftext.reset}</button>}
      </div>
      {jobs.length
        ? <>
          <div className={styles.table}>
            <div className={styles.tableHead}>
              <span>{t.shell.columns.title}</span>
              <span>{t.shell.columns.place}</span>
              <span>{t.shell.columns.missing}</span>
              <span className={styles.actionsHead}>{t.shell.columns.source}</span>
            </div>
            <ul ref={listRef} tabIndex={-1} className={styles.list}>
              {visibleJobs.map((job, index) => <VacancyCard key={`${job.url}-${start + index}`} job={job} lang={lang} t={text} country={country} />)}
            </ul>
          </div>
          {totalPages > 1 && <div className={styles.paginationBar}>
            <p className={styles.pageRange} aria-live="polite">{pagText.showing(fmt(start + 1), fmt(start + visibleJobs.length), fmt(jobs.length))}</p>
            <nav className={styles.pagination} aria-label={pagText.nav}>
              <button type="button" onClick={() => goToPage(currentPage - 1)} disabled={currentPage <= 1} aria-label={pagText.prev}>
                <svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round"><path d="M15 18l-6-6 6-6"/></svg>
              </button>
              {pageItems(currentPage, totalPages).map(item => typeof item === 'number'
                ? <button type="button" key={item} onClick={() => goToPage(item)} aria-current={item === currentPage ? 'page' : undefined} aria-label={pagText.page(item)}>{item}</button>
                : <span key={item} className={styles.ellipsis} aria-hidden="true">…</span>)}
              <button type="button" onClick={() => goToPage(currentPage + 1)} disabled={currentPage >= totalPages} aria-label={pagText.next}>
                <svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round"><path d="M9 18l6-6-6-6"/></svg>
              </button>
            </nav>
          </div>}
        </>
        : <EmptyState message={emptyMessage} />}
    </>}
    <p className={styles.sourceNote}>{text.sourceNote}</p>
  </section>
}
