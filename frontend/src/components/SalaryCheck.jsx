import { useState } from 'react'
import { useApp } from '../context/AppContext'
import { formatCount } from './MarketChart'
import { FEW_SALARIES, RangeBand, salaryLimit } from './SalaryBand'
import { money, moneyRange } from '../utils/money'
import { track } from '../utils/usage'
import { VACANCIES_ID, marketText as textFor } from '../data/marketText'
import styles from '../pages/MarketPage.module.css'
import own from './SalaryCheck.module.css'

const LEVELS = ['junior', 'junior-1-3', 'middle', 'senior', 'lead']
const MAX_DIGITS = 9
const MAX_FILTER = 100_000_000 // the list of vacancies takes no more

// Where a sum stands among the stated salaries: only their quartiles are known, so no exact place is named.
export function verdict(amount, { p25, median, p75 }) {
  if (amount < p25) return { key: 'low' }
  if (amount > p75) return { key: 'high' }
  const percent = Math.round(100 * Math.abs(amount - median) / median)
  return percent ? { key: amount < median ? 'below' : 'above', percent } : { key: 'equal' }
}

// "They offer 450 000, is that normal?": the sum against the open vacancies of a profession and level.
export default function SalaryCheck({ data, country }) {
  const { t, lang, link } = useApp()
  const text = t.shell.salariesPage.check
  const marketText = textFor(t.shell.marketPage, country)
  const [digits, setDigits] = useState('')
  const [slug, setSlug] = useState('')
  const [level, setLevel] = useState('')
  const row = data.professions.find(item => item.slug === slug)
  const levels = (row || data).levels
  const chosenLevel = levels[level] ? level : ''
  const salary = chosenLevel ? levels[chosenLevel] : (row || data).salary
  const amount = Number(digits)
  const partial = amount > 0 && amount < data.salary.p25 / 20  // "600" for 600 thousand
  const answer = amount > 0 && !partial && verdict(amount, salary)
  const params = new URLSearchParams({ ...(row && { profession: slug }), ...(chosenLevel && { level: chosenLevel }), min_salary: digits, ...(country === 'RU' && { country: 'ru' }) })
  const limit = salaryLimit([salary.p75 * 1.5])
  const example = formatCount(data.salary.median, lang)
  return <section className={styles.card} aria-labelledby="salary-check">
    <h2 id="salary-check">{text.title}</h2>
    <p className={styles.muted}>{text.intro}</p>
    <div className={`${styles.controls} ${own.fields}`}>
      <label><span>{text.amount(data.currency === 'RUB' ? '₽' : '₸')}</span>
        <input inputMode="numeric" autoComplete="off" value={digits && formatCount(amount, lang)} placeholder={example}
          onChange={event => setDigits(event.target.value.replace(/\D/g, '').replace(/^0+/, '').slice(0, MAX_DIGITS))}
          onBlur={() => answer && track('market_filtered', 'salaries', 'check')} /></label>
      <label><span>{marketText.columns.profession}</span>
        <select value={slug} onChange={event => setSlug(event.target.value)}>
          <option value="">{text.anyProfession}</option>
          {data.professions.filter(item => item.salary).map(item => <option key={item.slug} value={item.slug}>{t.professions[item.profession] || item.profession}</option>)}
        </select></label>
      <label><span>{marketText.level}</span>
        <select value={chosenLevel} onChange={event => setLevel(event.target.value)}>
          <option value="">{marketText.levels.all}</option>
          {LEVELS.filter(value => levels[value]).map(value => <option key={value} value={value}>{marketText.levels[value]}</option>)}
        </select></label>
    </div>
    <div className={own.answer} role="status">
      {partial && <p>{text.partial(example)}</p>}
      {answer && <>
        <p><strong>{text.verdicts[answer.key](answer.percent)}</strong></p>
        <RangeBand salary={salary} limit={limit} mark={amount} />
        <p className={own.detail}>{text.detail(money(salary.median, data.currency, lang), moneyRange(salary.p25, salary.p75, data.currency, lang), formatCount(salary.count, lang))}
          {salary.count < FEW_SALARIES && ` ${text.few}`}</p>
      </>}
    </div>
    {answer && amount <= MAX_FILTER && <p className={own.link}><a className={styles.rowLink} href={`${link(`/market?${params}`)}#${VACANCIES_ID}`}>{text.vacancies} →</a></p>}
  </section>
}
