import { useEffect, useRef, useState } from 'react'
import { useApp } from '../context/AppContext'
import MarketNav from '../components/MarketNav'
import { track } from '../utils/usage'
import { isPhone } from '../utils/isPhone'
import MarketChart, { formatCount, formatDay } from '../components/MarketChart'
import { useMarket, useMarketProfessions } from '../utils/useMarketData'
import { SkeletonCards } from '../components/Skeleton'
import { ErrorState } from '../components/DataState'
import MarketVacancyList from '../components/MarketVacancyList'
import HiringCompanies from '../components/HiringCompanies'
import SkillTrendsCard from '../components/SkillTrendsCard'
import TelegramFollow from '../components/TelegramFollow'
import { professionFromLink, professionPath } from '../data/professionPages'
import { MARKET_COUNTRIES, VACANCIES_ID, initialCountry, marketText, profileRoute, setCountryInAddress } from '../data/marketText'
import styles from './MarketPage.module.css'

const PERIODS = [7, 14, 30]
const PHONE_ROWS = 5
const DESKTOP_ROWS = 10
const PLACES = ['', 'country', 'remote']
const LEVELS = ['', 'junior', 'junior-1-3', 'middle', 'senior', 'lead']

// Filters live in the address so a filtered view can be shared: /market?place=country&level=junior.
function initialFilter(name, allowed) {
  if (typeof window === 'undefined') return ''
  const value = new URLSearchParams(window.location.search).get(name) || ''
  return allowed.includes(value) ? value : ''
}

function Segmented({ label, options, value, onChange, labels, className }) {
  return <div className={className} role="group" aria-label={label}>
    {options.map(option => <button key={option || 'all'} type="button" aria-pressed={value === option}
      onClick={() => onChange(option)}>{labels[option || 'all']}</button>)}
  </div>
}

// Public view of the vacancies counted every day: the whole market or one profession.
export default function MarketPage() {
  // One column puts the vacancies below every table, so on a phone they come before them. Decided once: moving the list would reset it.
  const [phone] = useState(isPhone)
  const { t, lang, link } = useApp()
  const [country, setCountry] = useState(initialCountry)
  const text = marketText(t.shell.marketPage, country)
  const [days, setDays] = useState(30)
  const [profession, setProfessionState] = useState(() => typeof window === 'undefined' ? '' : professionFromLink(new URLSearchParams(window.location.search).get('profession')))
  const [place, setPlace] = useState(() => initialFilter('place', PLACES))
  const [level, setLevel] = useState(() => initialFilter('level', LEVELS))
  const [companySearch, setCompanySearch] = useState(null)
  const selectCompany = company => setCompanySearch({ value: company, nonce: Date.now() })
  // On a phone the two lists show their first rows only (CSS), until the button opens them.
  const [opened, setOpened] = useState(() => new Set())
  const openList = list => setOpened(previous => new Set([...previous, list]))
  const moreRows = (list, rows) => {
    if (opened.has(list)) return null
    return <>
      {rows > PHONE_ROWS && <button type="button" className={styles.phoneMore} onClick={() => openList(list)}>{text.showMore(rows - PHONE_ROWS)}</button>}
      {rows > DESKTOP_ROWS && <button type="button" className={styles.desktopMore} onClick={() => openList(list)}>{text.showMore(rows - DESKTOP_ROWS)}</button>}
    </>
  }
  const filtered = !!(place || level)
  const market = country === 'KZ' ? {} : { country }
  const overall = useMarket('', days, market)
  // The whole unfiltered market is already loaded for the profession list; other views load on their own.
  const selected = useMarket(profession || filtered ? profession : null, days, { place, level, ...market })
  const current = profession || filtered ? selected : overall
  // While another period loads, the old numbers stay: the period buttons are part of the chart.
  const view = [country, profession, place, level].join('|')
  const kept = useRef(null)
  if (current.status === 'done') kept.current = { view, data: current.data }
  const changingPeriod = current.status === 'loading' && kept.current?.view === view
  const data = current.status === 'done' ? current.data : changingPeriod ? kept.current.data : null
  const chooseCountry = value => {
    setCountryInAddress(value, companySearch?.value)
    setCompanySearch(null) // the list of the other market starts without a company clicked in this one
    setCountry(value)
    track('market_filtered', 'market', `country:${value.toLowerCase()}`)
  }
  const setFilter = (name, value) => {
    const query = new URLSearchParams(window.location.search)
    if (value) query.set(name, value)
    else query.delete(name)
    const search = query.toString()
    window.history.replaceState(window.history.state, '', `${window.location.pathname}${search ? `?${search}` : ''}`)
    if (name === 'profession') setProfessionState(value)
    else (name === 'place' ? setPlace : setLevel)(value)
    track('market_filtered', 'market', `${name}:${value || 'all'}`)
  }
  const setProfession = value => setFilter('profession', value)
  const overview = useMarketProfessions(country)
  const languages = overview.status === 'done' ? overview.data.languages || [] : []
  const professions = overall.status === 'done' ? overall.data.professions : []
  const count = value => formatCount(value, lang)
  const name = value => t.professions[value] || value
  const signed = value => `${value > 0 ? '+' : ''}${count(value)}`
  const since = data?.counted_since
  // Changes are measured from the first comparable day the server names: not a reconstructed day, and not before
  // a newly connected source (hh.kz), whose postings would otherwise read as market growth.
  const comparedFrom = data?.compared_from || since
  const baseIndex = data && comparedFrom ? data.series.findIndex(point => point.day === comparedFrom) : -1
  const showChange = baseIndex >= 0 && baseIndex < data.series.length - 1
  const shortHistory = !!comparedFrom && !showChange
  const professionChange = row => row.series[row.series.length - 1] - row.series[baseIndex]
  const showProfessionChange = showChange
  // A filtered view keeps no daily skill counts, so the server names a later day, or the last one, for skills.
  const skillsFrom = data?.skills_compared_from || comparedFrom
  const showSkillChange = showChange && skillsFrom !== data.series[data.series.length - 1].day
  // With a week of history or less, 7, 14 and 30 days show the same thing.
  const fewDays = days === 30 && overall.status === 'done' && overall.data.series.length <= 7

  // A link from a city's or a skill's page filters only the vacancies: the reader is taken to them once the page has its height.
  const settled = current.status !== 'loading'
  useEffect(() => {
    if (!settled || window.location.hash !== `#${VACANCIES_ID}`) return undefined
    const frame = requestAnimationFrame(() => {
      document.getElementById(VACANCIES_ID)?.scrollIntoView?.({ block: 'start' })
      window.history.replaceState(window.history.state, '', window.location.pathname + window.location.search) // once: later filters stay where they are
    })
    return () => cancelAnimationFrame(frame)
  }, [settled])

  const vacancies = <MarketVacancyList key={country} profession={profession || null} place={place || null} level={level || null} country={country} externalSearch={companySearch} />

  const juniorsQuery = [country === 'RU' && 'country=ru', level === 'junior-1-3' && 'experience=1-3'].filter(Boolean).join('&')
  const juniorsRoute = `/juniors${juniorsQuery && `?${juniorsQuery}`}`
  return <main id="main" className={styles.page}>
    <MarketNav current="market" />
    <header className={styles.header}>
      <h1>{text.title}</h1>
      <p>{text.intro}</p>
    </header>

    <div className={styles.controls}>
      <div className={styles.filter}><span>{text.countryLabel}</span>
        <Segmented className={styles.periods} label={text.countryLabel} options={MARKET_COUNTRIES} value={country}
          labels={text.countries} onChange={chooseCountry} /></div>
      <label>{text.profession}
        <select value={profession} onChange={event => setProfession(event.target.value)}>
          <option value="">{text.allProfessions}</option>
          {profession && ![...professions, ...languages].some(row => row.profession === profession) && <option value={profession}>{name(profession)}</option>}
          {professions.map(row => <option key={row.profession} value={row.profession}>{name(row.profession)}</option>)}
          {languages.length > 0 && <optgroup label={t.shell.professionPage.languagesTitle}>
            {languages.map(row => <option key={row.profession} value={row.profession}>{name(row.profession)}</option>)}
          </optgroup>}
        </select>
      </label>
      <div className={styles.filter}><span>{text.place}</span>
        <Segmented className={styles.periods} label={text.place} options={PLACES} value={place} labels={text.places}
          onChange={value => setFilter('place', value)} /></div>
      <label className={styles.short}>{text.level}
        <select value={level} onChange={event => setFilter('level', event.target.value)}>
          {LEVELS.map(option => <option key={option} value={option}>{text.levels[option || 'all']}</option>)}
        </select>
      </label>
    </div>
    {(level === 'junior' || level === 'junior-1-3') && <p className={styles.muted}>{level === 'junior-1-3' ? text.juniorPlusNote : text.juniorNote} <a href={link(juniorsRoute)}>{t.shell.juniorsPage.title} →</a></p>}

    {current.status === 'error' && <ErrorState message={text.error} retryLabel={t.product.retry} onRetry={current.retry} />}
    {current.status === 'loading' && !changingPeriod && <SkeletonCards count={3} rows={3} label={t.shell.loading} />}

    {data && filtered && !data.snapshot.open && <p className={styles.card}>{text.emptyFiltered}</p>}
    {data && <>
      <dl className={styles.stats}>
        <div><dt>{text.open}</dt><dd>{count(data.snapshot.open)}</dd></div>
        <div data-muted={place === 'remote' || undefined}><dt>{text.country}</dt><dd>{count(data.snapshot.country)}</dd></div>
        <div data-muted={place === 'country' || undefined}><dt>{text.remote}</dt><dd>{count(data.snapshot.remote)}</dd></div>
      </dl>
      {data.updated && <p className={styles.muted}>{text.statsBase(count(data.snapshot.open), formatDay(String(data.updated).slice(0, 10), lang))}</p>}
      <section className={styles.card} aria-busy={changingPeriod || undefined}>
        <MarketChart series={data.series} title={profession ? name(profession) : t.shell.chartTitle} countedSince={since} comparedFrom={data.compared_from} notes={data.notes} country={country}
          controls={!fewDays && <div className={styles.periods} role="group" aria-label={text.period}>
            {PERIODS.map(value => <button key={value} type="button" aria-pressed={days === value} onClick={() => setDays(value)}>{text.days(value)}</button>)}
          </div>} />
      </section>
      {shortHistory && <p className={styles.muted}>{text.shortHistory(formatDay(comparedFrom, lang))}</p>}
    </>}
    {phone && vacancies}
    {data && <>
      <div className={styles.grid}>
        {!profession && <section className={styles.card} aria-labelledby="market-professions">
          <h2 id="market-professions">{text.professionsTitle}</h2>
          <table className={styles.table} data-collapsed={!opened.has('professions') || undefined} data-desktop-collapsed={!opened.has('professions') && data.professions.length > DESKTOP_ROWS ? 'true' : undefined}>
            <thead><tr><th scope="col">{text.columns.profession}</th><th scope="col">{text.columns.open}</th>{showProfessionChange && <th scope="col">{text.columns.change}</th>}</tr></thead>
            <tbody>{data.professions.map(row => <tr key={row.profession}>
              <th scope="row"><a className={styles.rowLink} href={link(`${professionPath(row.profession)}${country === 'KZ' ? '' : '?country=ru'}`)}>{name(row.profession)}</a></th>
              <td>{count(row.open)}</td>
              {showProfessionChange && (() => {
                const delta = professionChange(row)
                const base = Math.max(row.open - delta, 1)
                const tone = Math.abs(delta) >= 5 && Math.abs(delta) / base >= 0.05 ? Math.sign(delta) : 0
                return <td data-change={tone}>{signed(delta)}</td>
              })()}
            </tr>)}</tbody>
          </table>
          {moreRows('professions', data.professions.length)}
          {showProfessionChange && <p className={styles.muted}>{text.changeNote(formatDay(comparedFrom, lang))}</p>}
        </section>}
        <SkillTrendsCard
          id="market-skills"
          title={text.skillsTitle}
          skills={data.skills}
          showChange={showSkillChange}
          days={days}
          profession={profession || null}
          place={place}
          level={level}
          country={country}
          collapsedPhone={!opened.has('skills')}
          collapsedDesktop={!opened.has('skills') && data.skills.length > DESKTOP_ROWS}
          moreRows={moreRows('skills', data.skills.length)}
          changeNote={showSkillChange && <p className={styles.muted}>{text.changeNote(formatDay(skillsFrom, lang))}</p>}
        />
      </div>
    </>}
    {/* These load by themselves: the daily numbers above do not hold them up or take them away. */}
    {!phone && vacancies}
    <HiringCompanies profession={profession || null} place={place} level={level} country={country} onSelectCompany={selectCompany} />
    {profession && <TelegramFollow profession={profession} country={country} />}
    <section className={`${styles.card} ${styles.cta}`} aria-labelledby="market-cta">
      <div><h2 id="market-cta">{text.ctaTitle}</h2><p>{text.ctaText}</p></div>
      <a className={styles.ctaButton} href={link(profileRoute(country))}>{text.ctaButton}</a>
    </section>
    <p className={styles.muted}>{text.sourcesNote} <a href={link('/about#methodology')}>{text.methodLink}</a></p>
  </main>
}
