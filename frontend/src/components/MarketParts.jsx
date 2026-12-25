// What the pages of professions, skills and cities share: the market switch, stated salaries, tables of levels and of shares.
import { useState } from 'react'
import { useApp } from '../context/AppContext'
import { MARKET_COUNTRIES, initialCountry, setCountryInAddress } from '../data/marketText'
import { money, moneyRange } from '../utils/money'
import { track } from '../utils/usage'
import { shareLimit } from '../utils/chartScale'
import { formatCount } from './MarketChart'
import ShareBar, { ShareScale } from './ShareBar'
import { RangeBand, salaryLimit } from './SalaryBand'
import styles from '../pages/MarketPage.module.css'
import own from '../pages/ProfessionPage.module.css'
import band from '../pages/SalariesPage.module.css'

// [country, setCountry, withCountry]: withCountry keeps the market in a link to another page.
export function useCountry(page = 'professions') {
  const [country, setState] = useState(initialCountry)
  const setCountry = (value, company) => {
    setCountryInAddress(value, company)
    setState(value)
    track('market_filtered', page, `country:${value}`)
  }
  return [country, setCountry, href => (country === 'KZ' ? href : `${href}${href.includes('?') ? '&' : '?'}country=${country.toLowerCase()}`)]
}

export function CountrySwitch({ country, onChange }) {
  const { t } = useApp()
  const text = t.shell.marketPage
  return <div className={styles.controls}><div className={styles.filter}><span>{text.countryLabel}</span>
    <div className={styles.periods} role="group" aria-label={text.countryLabel}>
      {MARKET_COUNTRIES.map(code => <button key={code} type="button" aria-pressed={country === code}
        onClick={() => onChange(code)}>{text.countries[code]}</button>)}
    </div></div></div>
}

// `data`: open, groups of application/profession_pages.py salary_summary. `compare`: a line to read the median against.
export function SalaryCards({ data, compare = null }) {
  const { t, lang } = useApp()
  const text = t.shell.professionPage
  if (!data.groups.length) return <p className={styles.muted}>{text.salaryNone}</p>
  return <>
    <div className={own.salaryGrid}>
      {data.groups.map(group => <div key={group.currency} className={own.salary}>
        <p className={own.median}>{money(group.median, group.currency, lang)} <span>{text.salaryPerMonth}, {text.salaryMedian}</span></p>
        <p>{text.salaryRange}: {money(group.p25, group.currency, lang)} – {money(group.p75, group.currency, lang)}</p>
        <p className={styles.muted}>{text.salarySample(formatCount(group.count, lang), formatCount(data.open, lang), data.open)}</p>
      </div>)}
    </div>
    {compare && <p className={own.compare}>{compare}</p>}
    <p className={styles.muted}>{text.salaryNote}</p>
  </>
}

// Every level: how many vacancies are open to it and what they pay, in the market's own currency when enough of them state it.
export function LevelsTable({ levels, country, href }) {
  const { t, lang } = useApp()
  const text = t.shell.professionPage
  const names = t.shell.marketPage.levels
  const currency = country === 'RU' ? 'RUB' : 'KZT'
  if (!levels?.some(row => row.open > 0)) return null
  const salaryOf = row => row.groups.find(group => group.currency === currency) || row.groups[0]
  const limit = salaryLimit(levels.map(salaryOf).filter(salary => salary?.currency === currency).map(salary => salary.p75))
  return <section className={styles.card} aria-labelledby="market-levels">
    <h2 id="market-levels">{text.levelsTitle}</h2>
    <div className={styles.tableWrap}><table className={styles.table}>
      <thead><tr><th scope="col">{t.shell.marketPage.level}</th><th scope="col">{t.shell.marketPage.columns.open}</th><th scope="col">{text.levelsSalary}</th>
        {limit > 1 && <th scope="col" className={own.levelBand}>{t.shell.salariesPage.half} <span className={band.scale} aria-hidden="true">0–{money(limit, currency, lang)}</span></th>}</tr></thead>
      <tbody>{levels.map(row => {
        const salary = salaryOf(row)
        return <tr key={row.level}>
          <th scope="row">{row.open > 0 ? <a className={styles.rowLink} href={href(row.level)}>{names[row.level]}</a> : names[row.level]}</th>
          <td>{formatCount(row.open, lang)}</td>
          <td>{salary ? <>{money(salary.median, salary.currency, lang)} <span className={own.sample}>{text.levelsSample(formatCount(salary.count, lang), salary.count)}</span></> : '—'}</td>
          {limit > 1 && <td className={own.levelBand}>{salary?.currency === currency && <><RangeBand salary={salary} limit={limit} />
            <span className={band.range}>{moneyRange(salary.p25, salary.p75, currency, lang)}</span></>}</td>}
        </tr>
      })}</tbody>
    </table></div>
    <p className={styles.muted}>{text.levelsNote}</p>
  </section>
}

// `rows`: { name, href, open, share }; `head`: the names of the first and of the last column.
export function ShareTable({ id, title, note, head, rows }) {
  const { t, lang } = useApp()
  const limit = shareLimit(rows.map(row => row.share))
  if (!rows.length) return null
  return <section className={styles.card} aria-labelledby={id}>
    <h2 id={id}>{title}</h2>
    <table className={styles.table}>
      <thead><tr><th scope="col">{head[0]}</th><th scope="col">{t.shell.marketPage.columns.open}</th><th scope="col">{head[1]} <ShareScale limit={limit} /></th></tr></thead>
      <tbody>{rows.map(row => <tr key={row.name}>
        <th scope="row">{row.href ? <a className={styles.rowLink} href={row.href}>{row.name}</a> : row.name}</th>
        <td>{formatCount(row.open, lang)}</td>
        <td><ShareBar share={row.share} limit={limit} /></td>
      </tr>)}</tbody>
    </table>
    <p className={styles.muted}>{note}</p>
  </section>
}
