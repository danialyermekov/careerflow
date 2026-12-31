import { useState } from 'react'
import { useApp } from '../context/AppContext'
import { formatNumber } from '../utils/scoring'
import { skillLabel } from '../data/skillLabels'
import SkillName from './SkillName'
import ShareBar, { ShareScale } from './ShareBar'
import { shareLimit } from '../utils/chartScale'
import { SkeletonLines } from './Skeleton'
import styles from './SkillDemand.module.css'


// The skills a profession's vacancies require, with the share of vacancies asking for each.
// Skills the user has are green; missing ones stay calm, with the vacancies where they are the only gap.
// `instead`: skills the plan leaves out and the person's own one that does the same job (Java for a PHP developer).
// `compact` leaves out the frame, the heading and the button for the example on the home page.
export default function SkillDemand({ matches, visible = 8, compact = false, country = 'KZ', instead = {}, title = '' }) {
  const { lang, t } = useApp()
  const text = t.shell
  const [expanded, setExpanded] = useState(false)
  const market = matches?.data?.market
  const frame = compact ? styles.compact : styles.card
  const heading = title || text.skillDemand
  if (matches?.status === 'loading') return <section className={frame} aria-busy="true">{!compact && <h2>{heading}</h2>}<SkeletonLines lines={6} label={text.loading} /></section>
  if (!market?.skills?.length) return null
  const skills = expanded ? market.skills : market.skills.slice(0, visible)
  // Results saved earlier also name a skill the person does not have; that one is missing as well, nothing does its job.
  const replacement = skill => market.skills.some(item => item.skill === instead[skill] && !item.known) ? null : instead[skill]
  const limit = shareLimit(market.skills.map(item => item.share))
  return (
    <section className={frame} aria-labelledby={compact ? undefined : 'skill-demand-title'}>
      {!compact && <header className={styles.head}>
        <h2 id="skill-demand-title">{heading}</h2>
        <p className={styles.note}>{text.skillDemandNote(formatNumber(market.sample, lang))}</p>
      </header>}
      {!market.reliable && <p className={styles.note}>{t.vacancies.unreliable(market.sample)}</p>}
      <table className={styles.table}>
        <thead><tr><th scope="col">{text.columns.skill}</th><th scope="col">{text.columns.share} <ShareScale limit={limit} /></th><th scope="col" className={styles.status}>{text.columns.status}</th></tr></thead>
        <tbody>{skills.map(item => <tr key={item.skill} data-known={item.known}>
          <th scope="row">{compact ? skillLabel(item.skill, lang) : <SkillName skill={item.skill} country={country} className={styles.name} />}{!compact && !item.known && item.unlocks > 0 && <small>{text.onlyGap(item.unlocks)}</small>}</th>
          <td><ShareBar share={item.share} limit={limit} own={item.known} /></td>
          <td className={styles.status}>{item.known
            ? <span className={styles.have}>{text.have}</span>
            : <span className={styles.missing}>{replacement(item.skill) ? text.instead(skillLabel(replacement(item.skill), lang)) : text.missing}</span>}</td>
        </tr>)}</tbody>
      </table>
      {!compact && market.skills.length > visible && <button type="button" className={styles.more} aria-expanded={expanded}
        onClick={() => setExpanded(open => !open)}>{expanded ? text.showLess : text.showAll(market.skills.length)}</button>}
    </section>
  )
}
