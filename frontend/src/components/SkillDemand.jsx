import { useState } from 'react'
import { useApp } from '../context/AppContext'
import { formatNumber } from '../utils/scoring'
import { skillLabel } from './VacancyMatches'
import { SkeletonLines } from './Skeleton'
import styles from './SkillDemand.module.css'

const VISIBLE = 8

// The skills a profession's vacancies require, with the share of vacancies asking for each.
// Skills the user has stay neutral; missing ones are amber with the vacancies where they are the only gap.
export default function SkillDemand({ matches }) {
  const { lang, t } = useApp()
  const text = t.shell
  const [expanded, setExpanded] = useState(false)
  const market = matches?.data?.market
  if (matches?.status === 'loading') return <section className={styles.card} aria-busy="true"><h2>{text.skillDemand}</h2><SkeletonLines lines={6} label={text.loading} /></section>
  if (!market?.skills?.length) return null
  const skills = expanded ? market.skills : market.skills.slice(0, VISIBLE)
  const percent = value => Math.round(value * 100)
  return (
    <section className={styles.card} aria-labelledby="skill-demand-title">
      <header className={styles.head}>
        <h2 id="skill-demand-title">{text.skillDemand}</h2>
        <p className={styles.note}>{text.skillDemandNote(formatNumber(market.sample, lang))}</p>
      </header>
      {!market.reliable && <p className={styles.note}>{t.vacancies.unreliable(market.sample)}</p>}
      <table className={styles.table}>
        <thead><tr><th scope="col">{text.columns.skill}</th><th scope="col">{text.columns.share}</th><th scope="col" className={styles.status}>{text.columns.status}</th></tr></thead>
        <tbody>{skills.map(item => <tr key={item.skill} data-known={item.known}>
          <th scope="row">{skillLabel(item.skill)}</th>
          <td><span className={styles.share}>
            <span className={styles.bar} aria-hidden="true"><i style={{ width: `${percent(item.share)}%` }} /></span>
            <span className={styles.value}>{percent(item.share)}%</span>
          </span></td>
          <td className={styles.status}>{item.known
            ? <span className={styles.have}>{text.have}</span>
            : <span className={styles.missing}>{text.missing}{item.unlocks > 0 && <small>{text.onlyGap(item.unlocks)}</small>}</span>}</td>
        </tr>)}</tbody>
      </table>
      {market.skills.length > VISIBLE && <button type="button" className={styles.more} aria-expanded={expanded}
        onClick={() => setExpanded(open => !open)}>{expanded ? text.showLess : text.showAll(market.skills.length)}</button>}
    </section>
  )
}
