import { useState } from 'react'
import { useApp } from '../context/AppContext'
import { useMarketCompanies } from '../utils/useMarketData'
import { ErrorState } from './DataState'
import { formatCount } from './MarketChart'
import { SkeletonLines } from './Skeleton'
import { skillLabel } from '../data/skillLabels'
import styles from '../pages/MarketPage.module.css'

const PHONE_ROWS = 5
const DESKTOP_ROWS = 10

// Top hiring companies for /market, /professions/<slug>, /skills/<slug> and /cities/<slug>. Clicking a company filters the vacancy list below.
export default function HiringCompanies({ profession = null, skill = '', city = '', place = '', level = '', country = 'KZ', onSelectCompany }) {
  const { t, lang } = useApp()
  const text = t.shell.marketPage
  const [expanded, setExpanded] = useState(false)
  const companies = useMarketCompanies(profession, { ...(skill ? { skill } : {}), ...(city ? { city } : {}), place, level, ...(country !== 'KZ' ? { country } : {}) }, 30)
  const items = companies.status === 'done' ? companies.data.items : []

  if (companies.status !== 'done') return (
    <section className={styles.card} aria-labelledby="market-companies">
      <h2 id="market-companies">{text.companiesTitle}</h2>
      {companies.status === 'error'
        ? <ErrorState message={text.companiesError} retryLabel={t.product.retry} onRetry={companies.retry} />
        : <SkeletonLines lines={PHONE_ROWS} label={t.shell.loading} />}
    </section>
  )
  if (!items.length) return null

  return (
    <section className={styles.card} aria-labelledby="market-companies">
      <h2 id="market-companies">{text.companiesTitle}</h2>
      <div className={styles.tableWrap}>
        <table
          className={styles.table}
          data-collapsed={!expanded && items.length > PHONE_ROWS ? 'true' : undefined}
          data-desktop-collapsed={!expanded && items.length > DESKTOP_ROWS ? 'true' : undefined}
        >
          <thead>
            <tr>
              <th scope="col">{text.columns.company}</th>
              <th scope="col">{text.columns.open}</th>
              <th scope="col">{text.columns.withSalary}</th>
              <th scope="col" className={styles.companySkillsCol}>{text.columns.topSkills}</th>
            </tr>
          </thead>
          <tbody>
            {items.map(row => (
              <tr key={row.company}>
                <th scope="row">
                  <button
                    type="button"
                    className={styles.rowLink}
                    onClick={() => onSelectCompany?.(row.company)}
                  >
                    {row.company}
                  </button>
                </th>
                <td>{formatCount(row.open, lang)}</td>
                <td>{formatCount(row.with_salary, lang)}</td>
                <td className={styles.companySkillsCell}>
                  {row.top_skills?.length ? row.top_skills.map(skill => skillLabel(skill, lang)).join(', ') : '—'}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!expanded && items.length > PHONE_ROWS && (
        <button type="button" className={styles.phoneMore} onClick={() => setExpanded(true)}>
          {text.showMore(items.length - PHONE_ROWS)}
        </button>
      )}
      {!expanded && items.length > DESKTOP_ROWS && (
        <button type="button" className={styles.desktopMore} onClick={() => setExpanded(true)}>
          {text.showMore(items.length - DESKTOP_ROWS)}
        </button>
      )}
      <p className={styles.muted}>{text.companiesHint}</p>
    </section>
  )
}
