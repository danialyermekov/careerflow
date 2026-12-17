import { useEffect, useState } from 'react'
import { useApp } from '../context/AppContext'
import { getMarketVacancies } from '../utils/api'
import { track } from '../utils/usage'
import { formatCount, formatDay } from './MarketChart'
import { skillLabel } from './VacancyMatches'
import { SkeletonLines } from './Skeleton'
import ApplyButton from './ApplyButton'
import styles from '../pages/MarketPage.module.css'

const PAGE = 20
const SOURCE_NAMES = { hh: 'hh.kz', himalayas: 'Himalayas', remoteok: 'Remote OK', freehire: 'freehire.me' }

// The open postings behind the market page's numbers, newest first, with links to the originals.
export default function MarketVacancyList({ profession, place, level }) {
  const { t, lang } = useApp()
  const text = t.shell.marketPage
  const [state, setState] = useState({ status: 'loading', items: [], total: 0 })
  const [offset, setOffset] = useState(0)
  useEffect(() => { setOffset(0) }, [profession, place, level])
  useEffect(() => {
    let active = true
    setState(previous => ({ ...previous, status: 'loading', items: offset ? previous.items : [] }))
    getMarketVacancies({ profession, place, level, offset, limit: PAGE })
      .then(data => active && setState(previous => ({ status: 'done', total: data.total,
        items: offset ? [...previous.items, ...data.items] : data.items })))
      .catch(() => active && setState(previous => ({ ...previous, status: 'error' })))
    return () => { active = false }
  }, [profession, place, level, offset])

  const name = value => t.professions[value] || value
  const { items, total, status } = state
  if (status === 'error' && !items.length) return null
  return <section className={styles.card} aria-labelledby="market-vacancies">
    <header className={styles.cardHead}>
      <h2 id="market-vacancies">{text.vacanciesTitle}</h2>
      {status !== 'loading' || items.length ? <span className={styles.muted}>{text.vacanciesCount(formatCount(total, lang))}</span> : null}
    </header>
    {!items.length && status === 'loading' && <SkeletonLines lines={4} label={t.shell.loading} />}
    {!!items.length && <ul className={styles.jobs}>{items.map(job => <li key={job.url}>
      <div>
        <a className={styles.jobTitle} href={job.url} target="_blank" rel="noopener noreferrer"
          onClick={() => track('vacancy_opened', 'market', job.source)}>{job.title}</a>
        <p className={styles.jobMeta}>{[job.company, !profession && name(job.profession),
          job.location_country === 'KZ' ? text.places.country : text.places.remote,
          job.published_at && formatDay(job.published_at.slice(0, 10), lang, { day: 'numeric', month: 'short' })].filter(Boolean).join(' · ')}</p>
        {!!job.skills.length && <p className={styles.jobSkills}>{job.skills.map(skillLabel).join(', ')}</p>}
      </div>
      <div className={styles.jobSide}>
        <span className={styles.jobSource}>{SOURCE_NAMES[job.source] || job.source} ↗</span>
        <ApplyButton job={job} place={profession ? 'professions' : 'market'} />
      </div>
    </li>)}</ul>}
    {status === 'done' && !total && <p className={styles.muted}>{text.emptyFiltered}</p>}
    {items.length < total && <button type="button" className={styles.more} disabled={status === 'loading'}
      onClick={() => setOffset(items.length)}>{status === 'loading' ? t.shell.loading : text.showMore(formatCount(Math.min(PAGE, total - items.length), lang))}</button>}
  </section>
}
