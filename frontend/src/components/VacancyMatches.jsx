import { useEffect, useState } from 'react'
import { useApp } from '../context/AppContext'
import { getVacancyMatches } from '../utils/api'
import styles from './VacancyMatches.module.css'

const SOURCE_NAMES = { himalayas: 'Himalayas', remoteok: 'Remote OK', freehire: 'freehire.me' }
const SKILL_LABELS = {
  sql: 'SQL', aws: 'AWS', gcp: 'GCP', llm: 'LLM', dbt: 'dbt', vba: 'VBA', sas: 'SAS', php: 'PHP', 'c#': 'C#', 'c++': 'C++',
  powerbi: 'Power BI', 'react.js': 'React', 'vue.js': 'Vue', 'angular.js': 'Angular', 'next.js': 'Next.js', 'node.js': 'Node.js',
  postgresql: 'PostgreSQL', mongodb: 'MongoDB', 'no-sql': 'NoSQL', numpy: 'NumPy', 'scikit-learn': 'scikit-learn',
  pytorch: 'PyTorch', tensorflow: 'TensorFlow', fastapi: 'FastAPI', javascript: 'JavaScript', typescript: 'TypeScript',
  elasticsearch: 'Elasticsearch', github: 'GitHub', r: 'R', go: 'Go', c: 'C', html: 'HTML', css: 'CSS',
  'rest api': 'REST API', graphql: 'GraphQL', grpc: 'gRPC', 'ci/cd': 'CI/CD', ios: 'iOS', mlops: 'MLOps', nlp: 'NLP',
  rag: 'RAG', etl: 'ETL', 'a/b testing': 'A/B testing', bigquery: 'BigQuery', clickhouse: 'ClickHouse', rabbitmq: 'RabbitMQ',
  'ruby on rails': 'Ruby on Rails', 'react native': 'React Native',
}
export const skillLabel = skill => SKILL_LABELS[skill] || skill.charAt(0).toUpperCase() + skill.slice(1)

function salaryText(job, lang, t) {
  if (!job.salary_min && !job.salary_max) return null
  const format = value => {
    try {
      return new Intl.NumberFormat(lang === 'kk' ? 'kk-KZ' : lang, { style: 'currency', currency: job.salary_currency || 'USD', maximumFractionDigits: 0 }).format(value)
    } catch { return `${value} ${job.salary_currency || ''}`.trim() }
  }
  const range = job.salary_min && job.salary_max && job.salary_min !== job.salary_max
    ? `${format(job.salary_min)}–${format(job.salary_max)}` : format(job.salary_min || job.salary_max)
  const period = { annual: t.perYear, year: t.perYear, month: t.perMonth, monthly: t.perMonth, hour: t.perHour, hourly: t.perHour }[job.salary_period] || ''
  return `${range}${period}`
}

function MarketProfile({ market, t }) {
  if (!market?.skills?.length) return null
  const percent = value => Math.round(value * 100)
  return <div className={styles.market}>
    <h3>{t.marketTitle}</h3>
    {market.coverage != null && <p className={styles.coverage}>{t.coverage(percent(market.coverage))}</p>}
    {!market.reliable && <p className={styles.note}>{t.unreliable(market.sample)}</p>}
    <ul className={styles.marketList}>{market.skills.map(item => <li key={item.skill} data-known={item.known}>
      <span className={styles.marketSkill}>{skillLabel(item.skill)}</span>
      <span className={styles.marketBar} aria-hidden="true"><i style={{ width: `${percent(item.share)}%` }} /></span>
      <span className={styles.marketShare}>{t.marketShare(percent(item.share))}</span>
      <span className={styles.marketStatus}>{item.known ? `✓ ${t.known}` : t.toLearnShort}</span>
    </li>)}</ul>
  </div>
}

function workplace(job, t) {
  if (job.worldwide) return t.worldwide
  if (job.is_remote === false) return job.location_country === 'KZ' ? t.onsiteKz : null
  return t.remote
}

function VacancyCard({ job, lang, t }) {
  const source = SOURCE_NAMES[job.source] || job.source
  const meta = [job.company, t.seniority[job.seniority] || job.seniority, salaryText(job, lang, t), workplace(job, t)].filter(Boolean)
  return <li className={styles.card}>
    <h4 className={styles.jobTitle}>{job.title}</h4>
    {!!meta.length && <p className={styles.meta}>{meta.join(' · ')}</p>}
    {!!job.missing_skills.length && <div className={styles.skillRow}><span>{t.learn}:</span>
      {job.missing_skills.map(skill => <span key={skill} className={styles.missing}>{skillLabel(skill)}</span>)}</div>}
    {!!job.matched_skills.length && <div className={styles.skillRow}><span>{t.have}:</span>
      {job.matched_skills.map(skill => <span key={skill} className={styles.matched}>{skillLabel(skill)}</span>)}</div>}
    {!!job.nice_skills?.length && <p className={styles.nice}>{t.nice}: {job.nice_skills.map(skillLabel).join(', ')}</p>}
    {/* Remote OK's API terms require a followed link back, so no rel="nofollow". */}
    <a className={styles.open} href={job.url} target="_blank" rel="noopener noreferrer">{t.openOn(source)} ↗</a>
  </li>
}

export default function VacancyMatches({ profession, professionLabel, skills }) {
  const { lang, t } = useApp()
  const text = t.vacancies
  const [state, setState] = useState({ status: 'loading' })
  const [view, setView] = useState('ready')
  const skillKey = (skills || []).join('\u0000')

  useEffect(() => {
    let active = true
    setState({ status: 'loading' })
    Promise.resolve(getVacancyMatches(profession, skillKey ? skillKey.split('\u0000') : []))
      .then(data => {
        if (!active) return
        if (!data || !Array.isArray(data.ready) || !Array.isArray(data.almost)) throw new Error('Unexpected response')
        setState({ status: 'done', data })
        setView(data.ready.length || !data.almost.length ? 'ready' : 'almost')
      })
      .catch(() => active && setState({ status: 'error' }))
    return () => { active = false }
  }, [profession, skillKey])

  const data = state.data
  const jobs = data ? data[view] : []
  return <section className={styles.panel} aria-labelledby="vacancy-matches-title" aria-busy={state.status === 'loading'}>
    <h2 id="vacancy-matches-title">{text.title}</h2>
    {state.status === 'loading' && <p className={styles.note}>{text.loading}</p>}
    {state.status === 'error' && <p className={styles.note}>{text.error}</p>}
    {data && !data.total && <p className={styles.note}>{text.noJobs}</p>}
    {data && !!data.total && <>
      <p className={styles.summary}>{text.summary(data.total, professionLabel, data.days)}</p>
      <MarketProfile market={data.market} t={text} />
      <div className={styles.toggle} role="group" aria-label={text.title}>
        <button type="button" aria-pressed={view === 'ready'} onClick={() => setView('ready')}>{text.ready(data.ready.length)}</button>
        <button type="button" aria-pressed={view === 'almost'} onClick={() => setView('almost')}>{text.almost(data.almost.length)}</button>
      </div>
      {jobs.length
        ? <ul className={styles.list}>{jobs.map(job => <VacancyCard key={job.url} job={job} lang={lang} t={text} />)}</ul>
        : <p className={styles.note}>{view === 'ready' ? text.readyEmpty : text.almostEmpty}</p>}
    </>}
    <p className={styles.sourceNote}>{text.sourceNote}</p>
  </section>
}
