import { useState } from 'react'
import { useApp } from '../context/AppContext'
import MarketChart, { formatCount, formatDay } from '../components/MarketChart'
import { useMarket } from '../utils/useMarketData'
import { SkeletonCards } from '../components/Skeleton'
import { ErrorState } from '../components/DataState'
import { skillLabel } from '../components/VacancyMatches'
import styles from './MarketPage.module.css'

const PERIODS = [7, 14, 30]

// Public view of the vacancies counted every day: the whole market or one profession.
export default function MarketPage() {
  const { t, lang } = useApp()
  const text = t.shell.marketPage
  const [days, setDays] = useState(30)
  const [profession, setProfession] = useState('')
  const overall = useMarket('', days)
  const selected = useMarket(profession || null, days)
  const current = profession ? selected : overall
  const data = current.status === 'done' ? current.data : null
  const professions = overall.status === 'done' ? overall.data.professions : []
  const count = value => formatCount(value, lang)
  const name = value => t.professions[value] || value
  const signed = value => `${value > 0 ? '+' : ''}${count(value)}`
  const pointsOf = value => Math.round(value * 1000) / 10
  const since = data?.counted_since
  // Reconstructed days are estimates; changes are measured from the first counted day only.
  const firstCounted = data ? data.series.findIndex(point => !point.reconstructed) : -1
  const countedDays = data ? data.series.length - Math.max(firstCounted, 0) : 0
  const shortHistory = since && countedDays < days
  const professionChange = row => firstCounted < 0 ? 0 : row.series[row.series.length - 1] - row.series[firstCounted]
  const showProfessionChange = firstCounted >= 0 && countedDays >= 2
  const showSkillChange = firstCounted === 0 && countedDays >= 2

  return <main className={styles.page}>
    <header className={styles.header}>
      <h1>{text.title}</h1>
      <p>{text.intro}</p>
    </header>

    <div className={styles.controls}>
      <label>{text.profession}
        <select value={profession} onChange={event => setProfession(event.target.value)}>
          <option value="">{text.allProfessions}</option>
          {professions.map(row => <option key={row.profession} value={row.profession}>{name(row.profession)}</option>)}
        </select>
      </label>
      <div className={styles.periods} role="group" aria-label={text.period}>
        {PERIODS.map(value => <button key={value} type="button" aria-pressed={days === value} onClick={() => setDays(value)}>{text.days(value)}</button>)}
      </div>
    </div>

    {current.status === 'error' && <ErrorState message={text.error} retryLabel={t.product.retry} onRetry={current.retry} />}
    {current.status === 'loading' && <SkeletonCards count={3} rows={3} label={t.shell.loading} />}

    {data && <>
      <dl className={styles.stats}>
        <div><dt>{text.open}</dt><dd>{count(data.snapshot.open)}</dd></div>
        <div><dt>{text.country}</dt><dd>{count(data.snapshot.country)}</dd></div>
        <div><dt>{text.remote}</dt><dd>{count(data.snapshot.remote)}</dd></div>
      </dl>
      <section className={styles.card}>
        <MarketChart series={data.series} title={profession ? name(profession) : t.shell.chartTitle} countedSince={since} />
      </section>
      {shortHistory && <p className={styles.muted}>{text.shortHistory(formatDay(since, lang))}</p>}

      <div className={styles.grid}>
        {!profession && <section className={styles.card} aria-labelledby="market-professions">
          <h2 id="market-professions">{text.professionsTitle}</h2>
          <table className={styles.table}>
            <thead><tr><th scope="col">{text.columns.profession}</th><th scope="col">{text.columns.open}</th>{showProfessionChange && <th scope="col">{text.columns.change}</th>}</tr></thead>
            <tbody>{data.professions.map(row => <tr key={row.profession}>
              <th scope="row"><button type="button" className={styles.rowLink} onClick={() => setProfession(row.profession)}>{name(row.profession)}</button></th>
              <td>{count(row.open)}</td>
              {showProfessionChange && <td data-change={Math.sign(professionChange(row))}>{signed(professionChange(row))}</td>}
            </tr>)}</tbody>
          </table>
          {showProfessionChange && <p className={styles.muted}>{text.changeNote}</p>}
        </section>}
        <section className={styles.card} aria-labelledby="market-skills">
          <h2 id="market-skills">{text.skillsTitle}</h2>
          <table className={styles.table}>
            <thead><tr><th scope="col">{text.columns.skill}</th><th scope="col">{text.columns.share}</th>{showSkillChange && <th scope="col">{text.columns.change}</th>}</tr></thead>
            <tbody>{data.skills.map(row => <tr key={row.skill}>
              <th scope="row">{skillLabel(row.skill)}</th>
              <td><span className={styles.bar} aria-hidden="true"><i style={{ width: `${Math.round(row.share * 100)}%` }} /></span>{Math.round(row.share * 100)}%</td>
              {showSkillChange && <td data-change={Math.sign(pointsOf(row.change))}>{text.points(pointsOf(row.change))}</td>}
            </tr>)}</tbody>
          </table>
          {showSkillChange && <p className={styles.muted}>{text.changeNote}</p>}
        </section>
      </div>
    </>}
    <p className={styles.muted}>{text.sourcesNote}</p>
  </main>
}
