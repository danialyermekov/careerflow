import { useEffect, useState } from 'react'
import { useApp } from '../context/AppContext'
import { getMarketVacancies } from '../utils/api'
import { track } from '../utils/usage'
import { formatCount, formatDay } from './MarketChart'
import { salaryText, skillLabel } from './VacancyMatches'
import { SkeletonLines } from './Skeleton'
import ApplyButton from './ApplyButton'
import styles from '../pages/MarketPage.module.css'

const PAGE = 20
const SOURCE_NAMES = { hh: 'hh.kz', freehire: 'freehire.me', himalayas: 'Himalayas', remoteok: 'Remote OK' }
const SOURCES = ['hh', 'freehire', 'himalayas', 'remoteok']

// The open postings behind the market page's numbers, newest first, with server-side search, filters and pagination.
export default function MarketVacancyList({ profession, place, level }) {
  const { t, lang } = useApp()
  const text = t.shell.marketPage
  const [searchInput, setSearchInput] = useState('')
  const [q, setQ] = useState('')
  const [hasSalary, setHasSalary] = useState(false)
  const [source, setSource] = useState('')
  const [state, setState] = useState({ status: 'loading', items: [], total: 0 })

  useEffect(() => {
    const trimmed = searchInput.trim()
    if (!trimmed) {
      setQ('')
      return undefined
    }
    const timer = setTimeout(() => setQ(trimmed), 250)
    return () => clearTimeout(timer)
  }, [searchInput])

  const filterKey = `${profession || ''}\u0001${place || ''}\u0001${level || ''}\u0001${q}\u0001${hasSalary ? '1' : '0'}\u0001${source}`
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
    }
    getMarketVacancies(params)
      .then(data => active && setState(previous => ({ status: 'done', total: data.total,
        items: offset ? [...previous.items, ...data.items] : data.items })))
      .catch(() => active && setState(previous => ({ ...previous, status: 'error' })))
    return () => { active = false }
  }, [profession, place, level, q, hasSalary, source, offset])

  const name = value => t.professions[value] || value
  const { items, total, status } = state
  if (status === 'error' && !items.length && !q && !hasSalary && !source) return null
  return <section className={styles.card} aria-labelledby="market-vacancies">
    <header className={styles.cardHead}>
      <h2 id="market-vacancies">{text.vacanciesTitle}</h2>
      {status !== 'loading' || items.length ? <span className={styles.muted}>{text.vacanciesCount(formatCount(total, lang))}</span> : null}
    </header>
    <div className={styles.jobFilters}>
      <input
        type="search"
        className={styles.jobSearch}
        aria-label={text.searchLabel}
        placeholder={text.searchPlaceholder}
        value={searchInput}
        onChange={event => setSearchInput(event.target.value)}
        onKeyDown={event => { if (event.key === 'Enter') setQ(searchInput.trim()) }}
      />
      <select className={styles.jobSelect} aria-label={text.sourceLabel} value={source} onChange={event => setSource(event.target.value)}>
        <option value="">{text.allSources}</option>
        {SOURCES.map(key => <option key={key} value={key}>{SOURCE_NAMES[key]}</option>)}
      </select>
      <label className={styles.jobCheck}>
        <input type="checkbox" checked={hasSalary} onChange={event => setHasSalary(event.target.checked)} />
        <span>{text.withSalary}</span>
      </label>
    </div>
    {!items.length && status === 'loading' && <SkeletonLines lines={4} label={t.shell.loading} />}
    {!!items.length && <ul className={styles.jobs}>{items.map(job => {
      const salary = salaryText(job, lang, t.vacancies)
      return <li key={job.url}>
        <div>
          <a className={styles.jobTitle} href={job.url} target="_blank" rel="noopener noreferrer"
            onClick={() => track('vacancy_opened', 'market', job.source)}>{job.title}</a>
          <p className={styles.jobMeta}>{[job.company, !profession && name(job.profession),
            job.location_country === 'KZ' ? text.places.country : text.places.remote,
            salary,
            job.published_at && formatDay(job.published_at.slice(0, 10), lang, { day: 'numeric', month: 'short' })].filter(Boolean).join(' · ')}</p>
          {!!job.skills.length && <p className={styles.jobSkills}>{job.skills.map(skillLabel).join(', ')}</p>}
        </div>
        <div className={styles.jobSide}>
          <span className={styles.jobSource}>{SOURCE_NAMES[job.source] || job.source} ↗</span>
          <ApplyButton job={job} place={profession ? 'professions' : 'market'} />
        </div>
      </li>
    })}</ul>}
    {status === 'done' && !total && <p className={styles.muted}>{text.emptyFiltered}</p>}
    {items.length < total && <button type="button" className={styles.more} disabled={status === 'loading'}
      onClick={() => setPaging({ key: filterKey, offset: items.length })}>{status === 'loading' ? t.shell.loading : text.showMore(formatCount(Math.min(PAGE, total - items.length), lang))}</button>}
  </section>
}
