import { useState } from 'react'
import { useApp } from '../context/AppContext'
import MarketChart, { formatCount } from '../components/MarketChart'
import HiringCompanies from '../components/HiringCompanies'
import MarketVacancyList from '../components/MarketVacancyList'
import TelegramFollow from '../components/TelegramFollow'
import { SkeletonCards, SkeletonLines } from '../components/Skeleton'
import { ErrorState } from '../components/DataState'
import { skillLabel } from '../components/VacancyMatches'
import { useMarket, useMarketProfessions, useMarketSalaries } from '../utils/useMarketData'
import { PROFESSION_NAMES, professionFromPage, professionPath } from '../data/professionPages'
import styles from './MarketPage.module.css'
import own from './ProfessionPage.module.css'

export function money(value, currency, lang) {
  try {
    return new Intl.NumberFormat(lang === 'kk' ? 'kk-KZ' : lang, { style: 'currency', currency, maximumFractionDigits: 0 }).format(value)
  } catch { return `${formatCount(value, lang)} ${currency}` }
}

function Salaries({ profession }) {
  const { t, lang } = useApp()
  const text = t.shell.professionPage
  const salaries = useMarketSalaries(profession)
  const data = salaries.status === 'done' ? salaries.data : null
  return <section className={styles.card} aria-labelledby="profession-salaries">
    <h2 id="profession-salaries">{text.salaryTitle}</h2>
    {salaries.status === 'loading' && <SkeletonLines lines={2} label={t.shell.loading} />}
    {salaries.status === 'error' && <p className={styles.muted} role="alert">{text.salaryError}</p>}
    {data && !data.groups.length && <p className={styles.muted}>{text.salaryNone}</p>}
    {data && data.groups.length > 0 && <div className={own.salaryGrid}>
      {data.groups.map(group => <div key={group.currency} className={own.salary}>
        <p className={own.median}>{money(group.median, group.currency, lang)} <span>{text.salaryPerMonth}, {text.salaryMedian}</span></p>
        <p>{text.salaryRange}: {money(group.p25, group.currency, lang)} – {money(group.p75, group.currency, lang)}</p>
        <p className={styles.muted}>{text.salarySample(formatCount(group.count, lang), formatCount(data.open, lang))}</p>
      </div>)}
    </div>}
    {data && data.groups.length > 0 && <p className={styles.muted}>{text.salaryNote}</p>}
  </section>
}

// All professions with links to their pages, enriched with cached market summary (open now, median salary, junior share, top 3 skills).
export function ProfessionIndex() {
  const { t, lang } = useApp()
  const text = t.shell.professionPage
  const overview = useMarketProfessions()
  const market = useMarket(overview.status === 'error' ? '' : null, 30)
  const byName = Object.fromEntries(
    overview.status === 'done'
      ? overview.data.items.map(row => [row.profession, row])
      : market.status === 'done'
        ? market.data.professions.map(row => [row.profession, { profession: row.profession, open: row.open }])
        : []
  )
  const names = [...PROFESSION_NAMES].sort((a, b) => (byName[b]?.open || 0) - (byName[a]?.open || 0))
  return <main className={styles.page}>
    <header className={styles.header}><h1>{text.indexTitle}</h1><p>{text.indexIntro}</p></header>
    <ul className={own.index}>{names.map(name => {
      const info = byName[name]
      const openCount = info?.open || 0
      const juniorPct = info?.junior_share != null && openCount > 0 ? Math.round(info.junior_share * 100) : null
      const medianText = info?.salary ? text.medianShort(money(info.salary.median, info.salary.currency, lang)) : null
      const topSkills = info?.top_skills || []
      return <li key={name} className={own.indexCard}>
        <div className={own.indexHead}>
          <a className={own.indexLink} href={professionPath(name)}>{t.professions[name] || name}</a>
          {openCount > 0 && <span className={own.indexOpen}>{text.openCount(formatCount(openCount, lang))}</span>}
        </div>
        {(medianText || juniorPct != null) && <div className={own.indexStats}>
          {medianText && <strong>{medianText}</strong>}
          {juniorPct != null && <span>{text.juniorShare(formatCount(juniorPct, lang))}</span>}
        </div>}
        {topSkills.length > 0 && <p className={own.indexSkills} aria-label={text.topSkillsLabel}>
          {topSkills.map(skill => <span key={skill}>{skillLabel(skill)}</span>)}
        </p>}
      </li>
    })}</ul>
    <p className={styles.muted}>{t.shell.marketPage.sourcesNote}</p>
  </main>
}

// One profession: demand by day, the skills its vacancies ask for, stated salaries and open postings.
export default function ProfessionPage({ page }) {
  const { t, lang } = useApp()
  const [companySearch, setCompanySearch] = useState(null)
  const selectCompany = company => setCompanySearch({ value: company, nonce: Date.now() })
  const profession = professionFromPage(page)
  const market = useMarket(profession, 30)
  if (!profession) return <ProfessionIndex />
  const text = t.shell.professionPage
  const marketText = t.shell.marketPage
  const name = t.professions[profession] || profession
  const data = market.status === 'done' ? market.data : null
  return <main className={styles.page}>
    <nav className={own.breadcrumb} aria-label={text.breadcrumb}><a href="/professions">{text.breadcrumb}</a> / <span>{name}</span></nav>
    <header className={styles.header}><h1>{text.title(name)}</h1><p>{text.intro(name)}</p></header>
    {market.status === 'error' && <ErrorState message={marketText.error} retryLabel={t.product.retry} onRetry={market.retry} />}
    {market.status === 'loading' && <SkeletonCards count={2} rows={3} label={t.shell.loading} />}
    {data && <>
      <dl className={styles.stats}>
        <div><dt>{marketText.open}</dt><dd>{formatCount(data.snapshot.open, lang)}</dd></div>
        <div><dt>{marketText.country}</dt><dd>{formatCount(data.snapshot.country, lang)}</dd></div>
        <div><dt>{marketText.remote}</dt><dd>{formatCount(data.snapshot.remote, lang)}</dd></div>
      </dl>
      <section className={styles.card} aria-labelledby="profession-trend">
        <h2 id="profession-trend" className={own.hidden}>{text.trendTitle}</h2>
        <MarketChart series={data.series} title={name} countedSince={data.counted_since} notes={data.notes} />
      </section>
      <Salaries profession={profession} />
      <section className={styles.card} aria-labelledby="profession-skills">
        <h2 id="profession-skills">{text.skillsTitle}</h2>
        <table className={styles.table}>
          <thead><tr><th scope="col">{marketText.columns.skill}</th><th scope="col">{marketText.columns.share}</th></tr></thead>
          <tbody>{data.skills.map(row => <tr key={row.skill}>
            <th scope="row">{skillLabel(row.skill)}</th>
            <td><span className={styles.bar} aria-hidden="true"><i style={{ width: `${Math.round(row.share * 100)}%` }} /></span>{Math.round(row.share * 100)}%</td>
          </tr>)}</tbody>
        </table>
      </section>
      <HiringCompanies profession={profession} onSelectCompany={selectCompany} />
      <MarketVacancyList profession={profession} place={null} level={null} externalSearch={companySearch} />
      <TelegramFollow profession={profession} />
      <section className={`${styles.card} ${styles.cta}`} aria-labelledby="profession-cta">
        <div><h2 id="profession-cta">{marketText.ctaTitle}</h2><p>{marketText.ctaText}</p></div>
        <a className={styles.ctaButton} href="/#profile">{marketText.ctaButton}</a>
      </section>
    </>}
    <p className={styles.muted}>
      <a href={`/market?${new URLSearchParams({ profession })}`}>{text.marketLink}</a> · <a href="/professions">{text.allProfessions}</a>
    </p>
    <p className={styles.muted}>{marketText.sourcesNote}</p>
  </main>
}
