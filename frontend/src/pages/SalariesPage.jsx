import { useState } from 'react'
import { useApp } from '../context/AppContext'
import MarketNav from '../components/MarketNav'
import { formatCount } from '../components/MarketChart'
import { CountrySwitch, useCountry } from '../components/MarketParts'
import { percentOf } from '../components/ShareBar'
import SalaryCheck from '../components/SalaryCheck'
import { FEW_SALARIES, RangeBand, salaryLimit } from '../components/SalaryBand'
import { SkeletonCards } from '../components/Skeleton'
import { ErrorState } from '../components/DataState'
import { useMarketSalariesOverview } from '../utils/useMarketData'
import { money, moneyRange } from '../utils/money'
import { track } from '../utils/usage'
import { professionPath } from '../data/professionPages'
import { cityName } from '../data/cities'
import { cityPath } from '../data/cityPages'
import { skillPath } from '../data/skillPages'
import { skillLabel } from '../data/skillLabels'
import { marketText as textFor, profileRoute } from '../data/marketText'
import styles from './MarketPage.module.css'
import own from './SalariesPage.module.css'

const LEVELS = ['', 'junior', 'junior-1-3', 'middle', 'senior', 'lead']
const pageText = (t, country) => (country === 'RU' ? { ...t.shell.salariesPage, ...t.shell.salariesPage.russia } : t.shell.salariesPage)

const isFew = salary => salary.count < FEW_SALARIES
function Sample({ salary }) {
  const { t, lang } = useApp()
  return <>{formatCount(salary.count, lang)}{isFew(salary) && <span className={own.few}> · {t.shell.salariesPage.few}</span>}</>
}

function SalaryTable({ id, title, note, head, rows, currency }) {
  const { t, lang } = useApp()
  const text = t.shell.salariesPage
  if (!rows.length) return null
  return <section className={styles.card} aria-labelledby={id}>
    <h2 id={id}>{title}</h2>
    <table className={styles.table}>
      <thead><tr><th scope="col">{head}</th><th scope="col">{text.median}</th><th scope="col">{text.sample}</th></tr></thead>
      <tbody>{rows.map(row => <tr key={row.name}>
        <th scope="row">{row.href ? <a className={styles.rowLink} href={row.href}>{row.name}</a> : row.name}</th>
        <td>{money(row.median, currency, lang)}</td>
        <td><Sample salary={row} /></td>
      </tr>)}</tbody>
    </table>
    <p className={styles.muted}>{note}</p>
    {rows.some(isFew) && <p className={styles.muted}>{text.fewNote(FEW_SALARIES)}</p>}
  </section>
}

// What open vacancies pay: professions on one scale for a chosen level, then levels, skills and cities.
export default function SalariesPage() {
  const { t, lang, link } = useApp()
  const [country, setCountry, withCountry] = useCountry('salaries')
  const [level, setLevel] = useState('')
  const state = useMarketSalariesOverview(country)
  const text = pageText(t, country)
  const marketText = textFor(t.shell.marketPage, country)
  const data = state.status === 'done' ? state.data : null
  const currency = data?.currency
  const amount = value => money(value, currency, lang)
  const range = salary => moneyRange(salary.p25, salary.p75, currency, lang)
  const overall = data && (level ? data.levels[level] : data.salary)
  const rows = data ? data.professions.map(row => ({ ...row, salary: level ? row.levels[level] : row.salary })).filter(row => row.salary)
    .sort((a, b) => b.salary.median - a.salary.median) : []
  // One scale for every level, so that switching between them moves the bands and not the ruler.
  const limit = data ? salaryLimit(data.professions.flatMap(row => [row.salary, ...Object.values(row.levels)]).filter(Boolean).map(salary => salary.p75)) : 1
  const reliableRows = rows.filter(row => !isFew(row.salary))
  const fewRows = rows.filter(row => isFew(row.salary))
  const renderRows = list => <table className={`${styles.table} ${own.table}`}>
    <thead><tr><th scope="col">{marketText.columns.profession}</th><th scope="col">{text.median}</th>
      <th scope="col" className={own.rangeCell}>{text.half} <span className={own.scale} aria-hidden="true">0–{amount(limit)}</span></th><th scope="col" className={own.count}>{text.sample}</th></tr></thead>
    <tbody>{list.map(row => <tr key={row.profession}>
      <th scope="row"><a className={styles.rowLink} href={withCountry(link(professionPath(row.profession)))}>{t.professions[row.profession] || row.profession}</a></th>
      <td>{amount(row.salary.median)}</td>
      <td className={own.rangeCell}><RangeBand salary={row.salary} limit={limit} /><span className={own.range}>{range(row.salary)}<span className={own.phoneCount}> · {text.sample.toLowerCase()}: <Sample salary={row.salary} /></span></span></td>
      <td className={own.count}><Sample salary={row.salary} /></td>
    </tr>)}</tbody>
  </table>
  const chooseLevel = value => { setLevel(value); track('market_filtered', 'salaries', `level:${value || 'all'}`) }
  return <main id="main" className={styles.page}>
    <MarketNav current="salaries" />
    <header className={styles.header}>
      <h1>{data?.salary ? text.headline(amount(data.salary.median)) : text.title}</h1>
      <p>{data?.salary ? text.headlineSub(range(data.salary), formatCount(data.salary.count, lang), formatCount(data.open, lang)) : text.intro}</p>
    </header>
    <CountrySwitch country={country} onChange={setCountry} />
    {state.status === 'error' && <ErrorState message={marketText.error} retryLabel={t.product.retry} onRetry={state.retry} />}
    {state.status === 'loading' && <SkeletonCards count={2} rows={6} label={t.shell.loading} />}
    {data && !data.salary && <p className={styles.card}>{text.none}</p>}
    {data?.salary && <>
      <section className={styles.card} aria-labelledby="salaries-professions">
        <h2 id="salaries-professions">{text.professionsTitle}</h2>
        <div className={own.levels}><div className={styles.periods} role="group" aria-label={marketText.level}>
          {LEVELS.map(value => <button key={value || 'all'} type="button" aria-pressed={level === value} onClick={() => chooseLevel(value)}>{marketText.levels[value || 'all']}</button>)}
        </div></div>
        {/* The median of all levels is the heading of the page. */}
        {level && overall && <p className={own.overall} aria-live="polite"><strong>{amount(overall.median)}</strong> <span>{text.overall(range(overall), formatCount(overall.count, lang))}</span></p>}
        {rows.length > 0 ? <>
          {reliableRows.length > 0 && renderRows(reliableRows)}
          {fewRows.length > 0 && <div className={own.fewGroup}>
            <h3 className={own.fewTitle}>{text.fewGroupTitle(FEW_SALARIES)}</h3>
            {renderRows(fewRows)}
          </div>}
        </> : <p className={styles.muted}>{text.noneAtLevel}</p>}
        {[overall, ...rows.map(row => row.salary)].some(salary => salary && isFew(salary)) && <p className={styles.muted}>{text.fewNote(FEW_SALARIES)} {text.fewLevels}</p>}
        <p className={styles.muted}>{text.note(formatCount(data.with_salary, lang), formatCount(data.open, lang), percentOf(data.with_salary / data.open))}</p>
      </section>
      <SalaryCheck key={country} data={data} country={country} />
      <div className={styles.grid}>
        <SalaryTable id="salaries-skills" title={text.skillsTitle} note={text.skillsNote} head={marketText.columns.skill} currency={currency}
          rows={data.skills.map(row => ({ ...row, name: skillLabel(row.skill, lang), href: skillPath(row.skill) && withCountry(link(skillPath(row.skill))) }))} />
        <SalaryTable id="salaries-cities" title={text.citiesTitle} note={text.citiesNote} head={marketText.cityLabel} currency={currency}
          rows={data.cities.map(row => ({ ...row, name: cityName(row.city, lang), href: link(cityPath(row.city)) }))} />
      </div>
      <section className={`${styles.card} ${styles.cta}`} aria-labelledby="salaries-cta">
        <div><h2 id="salaries-cta">{marketText.ctaTitle}</h2><p>{marketText.ctaText}</p></div>
        <a className={styles.ctaButton} href={link(profileRoute(country))}>{marketText.ctaButton}</a>
      </section>
    </>}
    <p className={styles.muted}>{marketText.sourcesNote} <a href={link('/about#methodology')}>{marketText.methodLink}</a></p>
  </main>
}
