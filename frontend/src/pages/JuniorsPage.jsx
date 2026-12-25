import { useState } from 'react'
import { useApp } from '../context/AppContext'
import MarketNav from '../components/MarketNav'
import { track } from '../utils/usage'
import { isPhone } from '../utils/isPhone'
import { formatCount, formatDay } from '../components/MarketChart'
import MarketVacancyList from '../components/MarketVacancyList'
import TelegramFollow from '../components/TelegramFollow'
import { SkeletonCards } from '../components/Skeleton'
import { ErrorState } from '../components/DataState'
import SkillName from '../components/SkillName'
import { useJuniorMarket } from '../utils/useMarketData'
import { professionPath } from '../data/professionPages'
import { MARKET_COUNTRIES, initialCountry, marketText as textFor, profileRoute, setCountryInAddress, sourceName } from '../data/marketText'
import ShareBar, { ShareScale } from '../components/ShareBar'
import { shareLimit } from '../utils/chartScale'
import { money } from '../utils/money'
import styles from './MarketPage.module.css'
import own from './ProfessionPage.module.css'

// Long lists show their top rows first so the cards side by side stay about the same height.
const ROWS_SHOWN = 8
const COMPANIES_SHOWN = 6

function Rows({ rows, limit, more, children }) {
  const [open, setOpen] = useState(false)
  const shown = open ? rows : rows.slice(0, limit)
  return <>
    {children(shown)}
    {!open && rows.length > limit && <button type="button" className={styles.more} onClick={() => setOpen(true)}>{more(rows.length - limit)}</button>}
  </>
}

const MODES = ['', '1-3']

function initialExperience() {
  if (typeof window === 'undefined') return ''
  return new URLSearchParams(window.location.search).get('experience') === '1-3' ? '1-3' : ''
}

// Entry-level view of the market: how many vacancies a junior can apply to, where entry is easier and what they ask for.
export default function JuniorsPage() {
  // Vacancies before the tables on a phone, as on the market page.
  const [phone] = useState(isPhone)
  const { t, lang, link } = useApp()
  const [country, setCountryState] = useState(initialCountry)
  const base = t.shell.juniorsPage
  const text = country === 'RU' ? { ...base, ...base.russia } : base
  const marketText = textFor(t.shell.marketPage, country)
  const [company, setCompany] = useState(null)
  const [experience, setExperienceState] = useState(initialExperience)
  const includeOneToThree = experience === '1-3'
  const market = useJuniorMarket(experience, country)
  const setCountry = value => {
    setCountryInAddress(value, company?.value)
    setCountryState(value)
    setCompany(null)
    track('market_filtered', 'juniors', `country:${value}`)
  }
  const data = market.status === 'done' ? market.data : null
  const professionLimit = shareLimit((data?.professions || []).map(row => row.share))
  const skillLimit = shareLimit((data?.skills || []).map(row => row.share))
  const count = value => formatCount(value, lang)
  const name = value => t.professions[value] || value
  const setExperience = value => {
    const next = value === '1-3' ? '1-3' : ''
    const query = new URLSearchParams(window.location.search)
    if (next) query.set('experience', next)
    else query.delete('experience')
    const search = query.toString()
    window.history.replaceState(window.history.state, '', `${window.location.pathname}${search ? `?${search}` : ''}`)
    setExperienceState(next)
    setCompany(current => current && { ...current, nonce: 0 }) // the list opens anew and would repeat the click on an employer
    track('market_filtered', 'juniors', `experience:${next || 'junior'}`)
  }
  const vacancies = <MarketVacancyList key={country} profession={null} place={null} level={includeOneToThree ? 'junior-1-3' : 'junior'} country={country} externalSearch={company} />
  return <main id="main" className={styles.page}>
    <MarketNav current="juniors" />
    <header className={styles.header}><h1>{text.title}</h1><p>{text.intro}</p></header>
    <div className={styles.controls}>
      <div className={styles.filter}><span>{text.scope}</span>
        <div className={styles.periods} role="group" aria-label={text.scope}>
          {MODES.map(mode => <button key={mode || 'junior'} type="button" aria-pressed={experience === mode}
            onClick={() => setExperience(mode)}>{text.modes[mode || 'junior']}</button>)}
        </div>
      </div>
      <div className={styles.filter}><span>{marketText.countryLabel}</span>
        <div className={styles.periods} role="group" aria-label={marketText.countryLabel}>
          {MARKET_COUNTRIES.map(code => <button key={code} type="button" aria-pressed={country === code}
            onClick={() => setCountry(code)}>{marketText.countries[code]}</button>)}
        </div>
      </div>
    </div>
    {market.status === 'error' && <ErrorState message={marketText.error} retryLabel={t.product.retry} onRetry={market.retry} />}
    {market.status === 'loading' && <SkeletonCards count={3} rows={3} label={t.shell.loading} />}
    {data && <>
      <dl className={styles.stats}>
        <div><dt>{includeOneToThree ? text.openPlus : text.open}</dt><dd>{count(data.junior)}</dd></div>
        <div><dt>{marketText.country}</dt><dd>{count(data.in_country)}</dd></div>
        <div><dt>{marketText.remote}</dt><dd>{count(data.remote)}</dd></div>
      </dl>
      <p className={styles.muted}>
        {text.ofAll(count(data.junior), count(data.open))}
        {data.experience.one_to_three > 0 && ` ${(includeOneToThree ? text.includesOneToThree : text.oneToThree)(count(data.experience.one_to_three), sourceName('hh', country), data.experience.one_to_three)}`}
        {data.updated && ` ${text.updated(formatDay(data.updated, lang))}`}
      </p>
      {phone && vacancies}
      <div className={`${styles.grid} ${styles.gridEven}`}>
        <section className={styles.card} aria-labelledby="juniors-professions">
          <h2 id="juniors-professions">{text.professionsTitle}</h2>
          {data.professions.length ? <Rows rows={data.professions} limit={ROWS_SHOWN} more={marketText.showMore}>{rows => <table className={styles.table}>
            <thead><tr><th scope="col">{marketText.columns.profession}</th><th scope="col">{text.columns.junior}</th><th scope="col">{text.columns.share} <ShareScale limit={professionLimit} /></th></tr></thead>
            <tbody>{rows.map(row => <tr key={row.profession}>
              <th scope="row"><a className={styles.rowLink} href={link(`${professionPath(row.profession)}${country === 'RU' ? '?country=ru' : ''}`)}>{name(row.profession)}</a></th>
              <td>{count(row.junior)}</td>
              <td><ShareBar share={row.share} limit={professionLimit} /></td>
            </tr>)}</tbody>
          </table>}</Rows> : <p className={styles.muted}>{marketText.emptyFiltered}</p>}
          <p className={styles.muted}>{text.professionsNote}</p>
        </section>
        <section className={styles.card} aria-labelledby="juniors-skills">
          <h2 id="juniors-skills">{text.skillsTitle}</h2>
          {data.skills.length ? <Rows rows={data.skills} limit={ROWS_SHOWN} more={marketText.showMore}>{rows => <table className={styles.table}>
            <thead><tr><th scope="col">{marketText.columns.skill}</th><th scope="col">{marketText.columns.share} <ShareScale limit={skillLimit} /></th></tr></thead>
            <tbody>{rows.map(row => <tr key={row.skill}>
              <th scope="row"><SkillName skill={row.skill} country={country} className={styles.rowLink} /></th>
              <td><ShareBar share={row.share} limit={skillLimit} /></td>
            </tr>)}</tbody>
          </table>}</Rows> : <p className={styles.muted}>{marketText.emptyFiltered}</p>}
        </section>
      </div>
      <div className={styles.grid}>
        <section className={styles.card} aria-labelledby="juniors-salaries">
          <h2 id="juniors-salaries">{text.salaryTitle}</h2>
          {data.salary.groups.length ? <div className={own.salaryGrid}>
            {data.salary.groups.map(group => <div key={group.currency} className={own.salary}>
              <p className={own.median}>{money(group.median, group.currency, lang)} <span>{t.shell.professionPage.salaryPerMonth}, {t.shell.professionPage.salaryMedian}</span></p>
              <p>{t.shell.professionPage.salaryRange}: {money(group.p25, group.currency, lang)} – {money(group.p75, group.currency, lang)}</p>
              <p className={styles.muted}>{t.shell.professionPage.salarySample(count(group.count), count(data.salary.open), data.salary.open)}</p>
            </div>)}
          </div> : <p className={styles.muted}>{text.salaryNone(count(data.salary.with_salary), data.salary.with_salary)}</p>}
        </section>
        {data.companies.length > 0 && <section className={styles.card} aria-labelledby="juniors-companies">
          <h2 id="juniors-companies">{text.companiesTitle}</h2>
          <Rows rows={data.companies} limit={COMPANIES_SHOWN} more={marketText.showMore}>{rows => <table className={styles.table}>
            <thead><tr><th scope="col">{text.columns.company}</th><th scope="col">{text.columns.junior}</th></tr></thead>
            <tbody>{rows.map(row => <tr key={row.company}>
              <th scope="row"><button type="button" className={styles.rowLink} onClick={() => setCompany({ value: row.company, nonce: Date.now() })}>{row.company}</button></th>
              <td>{count(row.open)}</td>
            </tr>)}</tbody>
          </table>}</Rows>
          <p className={styles.muted}>{marketText.companiesHint}</p>
        </section>}
      </div>
      {!phone && vacancies}
      <TelegramFollow juniors country={country} />
      <section className={`${styles.card} ${styles.cta}`} aria-labelledby="juniors-cta">
        <div><h2 id="juniors-cta">{marketText.ctaTitle}</h2><p>{marketText.ctaText}</p></div>
        <a className={styles.ctaButton} href={link(profileRoute(country))}>{marketText.ctaButton}</a>
      </section>
    </>}
    <p className={styles.muted}>{text.method.replaceAll('hh.kz', sourceName('hh', country))}</p>
    <p className={styles.muted}><a href={link(`/market?level=${includeOneToThree ? 'junior-1-3' : 'junior'}${country === 'RU' ? '&country=ru' : ''}`)}>{text.marketLink}</a> · <a href={link(`/professions${country === 'RU' ? '?country=ru' : ''}`)}>{t.shell.professionPage.allProfessions}</a></p>
    <p className={styles.muted}>{marketText.sourcesNote}</p>
  </main>
}
