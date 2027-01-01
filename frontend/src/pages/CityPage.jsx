import { useState } from 'react'
import { useApp } from '../context/AppContext'
import MarketNav from '../components/MarketNav'
import MarketChart, { formatCount } from '../components/MarketChart'
import HiringCompanies from '../components/HiringCompanies'
import MarketVacancyList from '../components/MarketVacancyList'
import { CountrySwitch, LevelsTable, SalaryCards, ShareTable, useCountry } from '../components/MarketParts'
import ShareBar, { ShareScale, percentOrLess } from '../components/ShareBar'
import { SkeletonCards } from '../components/Skeleton'
import { ErrorState } from '../components/DataState'
import { useMarketCities, useMarketCity } from '../utils/useMarketData'
import { money } from '../utils/money'
import { shareLimit } from '../utils/chartScale'
import { cityName } from '../data/cities'
import { CITY_PAGES, cityFromPage, cityPath, inCity, marketOfCity } from '../data/cityPages'
import { skillLabel } from '../data/skillLabels'
import { VACANCIES_ID, marketText as textFor, profileRoute } from '../data/marketText'
import styles from './MarketPage.module.css'
import own from './SkillPage.module.css'

const pageText = (t, country) => (country === 'RU' ? { ...t.shell.cityPage, ...t.shell.cityPage.russia } : t.shell.cityPage)

// The cities with a page, the most vacancies first, and links to those of the other country.
function CityIndex() {
  const { t, lang, link } = useApp()
  const [country, setCountry, withCountry] = useCountry('cities')
  const text = pageText(t, country)
  const cities = useMarketCities(country)
  const rows = cities.status === 'done' ? cities.data.items : Object.keys(CITY_PAGES[country]).map(city => ({ city }))
  const marketText = textFor(t.shell.marketPage, country)
  const limit = shareLimit(rows.map(row => row.share || 0))
  const elsewhere = Object.keys(CITY_PAGES[country === 'KZ' ? 'RU' : 'KZ'])
  const links = names => names.map((city, index) => <span key={city}>{index > 0 && ', '}<a href={link(cityPath(city))}>{cityName(city, lang)}</a></span>)
  return <main id="main" className={styles.page}>
    <MarketNav current="cities" />
    <header className={styles.header}><h1>{text.indexTitle}</h1><p>{text.indexIntro}</p></header>
    <CountrySwitch country={country} onChange={setCountry} />
    {cities.status === 'error' && <ErrorState message={t.shell.marketPage.error} retryLabel={t.product.retry} onRetry={cities.retry} />}
    <section className={styles.card} aria-labelledby="cities-list" aria-busy={cities.status === 'loading' || undefined}>
      <h2 id="cities-list" className={own.hidden}>{text.breadcrumb}</h2>
      <div className={own.scroll} role="region" aria-labelledby="cities-list" tabIndex={0}><table className={`${styles.table} ${own.cities}`}>
        <thead><tr><th scope="col">{marketText.cityLabel}</th><th scope="col">{marketText.columns.open}</th>
          <th scope="col" className={own.wide}>{text.indexShare} <ShareScale limit={limit} /></th><th scope="col" className={own.wide}>{text.indexJunior}</th>
          <th scope="col" className={own.top}>{text.indexTop}</th><th scope="col">{t.shell.professionPage.levelsSalary}</th></tr></thead>
        {/* The numbers fill the rows that are there already: a city goes to its place without moving the page. */}
        <tbody>{rows.map((row, place) => <tr key={place}>
          <th scope="row"><a className={styles.rowLink} href={link(cityPath(row.city))}>{cityName(row.city, lang)}</a></th>
          <td>{row.open != null && formatCount(row.open, lang)}</td>
          <td className={own.wide}>{row.open > 0 && <ShareBar share={row.share} limit={limit} />}</td>
          <td className={own.wide}>{row.open > 0 && row.junior != null && formatCount(row.junior, lang)}</td>
          <td className={own.top}>{t.professions[row.profession] || row.profession}</td>
          <td>{row.salary ? money(row.salary.median, row.salary.currency, lang) : row.open != null && '—'}</td>
        </tr>)}</tbody>
      </table></div>
      <p className={styles.muted}>{text.indexNote}</p>
    </section>
    <p className={styles.muted}>{text.elsewhere} {links(elsewhere)}.</p>
    <p className={styles.muted}>{text.remoteNote} <a href={withCountry(link('/market?place=remote'))}>{text.remoteLink}</a>.</p>
    <p className={styles.muted}>{marketText.sourcesNote}</p>
  </main>
}

// One city: who is wanted there, what is asked, how people work, what is paid next to the whole country, and the vacancies.
export default function CityPage({ page }) {
  const { t, lang, link } = useApp()
  const [companySearch, setCompanySearch] = useState(null)
  const city = cityFromPage(page)
  const state = useMarketCity(city)
  if (!city) return <CityIndex />
  const country = marketOfCity(city)
  const text = pageText(t, country)
  const marketText = textFor(t.shell.marketPage, country)
  const columns = marketText.columns
  const inside = inCity(city, lang)
  const data = state.status === 'done' ? state.data : null
  const withCountry = href => (country === 'KZ' ? href : `${href}${href.includes('?') ? '&' : '?'}country=${country.toLowerCase()}`)
  const marketHref = extra => withCountry(link(`/market?${new URLSearchParams({ city, ...extra })}`)) + `#${VACANCIES_ID}`
  const allSalary = data?.country_salary
  return <main id="main" className={styles.page}>
    <MarketNav current="cities" inside withCountry={withCountry} />
    <nav className={own.breadcrumb} aria-label={text.breadcrumb}><a href={withCountry(link('/cities'))}>{text.breadcrumb}</a> / <span>{cityName(city, lang)}</span></nav>
    <header className={styles.header}><h1>{text.title(inside)}</h1><p>{text.intro(inside)}</p></header>
    {state.status === 'error' && <ErrorState message={marketText.error} retryLabel={t.product.retry} onRetry={state.retry} />}
    {state.status === 'loading' && <SkeletonCards count={2} rows={3} label={t.shell.loading} />}
    {data && !data.open && <p className={styles.card}>{text.none(inside)}</p>}
    {data && data.open > 0 && <>
      <dl className={styles.stats}>
        <div><dt>{text.open}</dt><dd>{formatCount(data.open, lang)}</dd></div>
        <div><dt>{text.share}</dt><dd>{percentOrLess(data.share)}</dd></div>
        <div><dt>{text.fresh}</dt><dd>{formatCount(data.new_7d, lang)}</dd></div>
        <div><dt>{text.junior}</dt><dd>{formatCount(data.junior, lang)}</dd></div>
      </dl>
      {data.history?.series.length > 1 && <section className={styles.card} aria-label={text.trend(inside)}>
        <MarketChart series={data.history.series} title={text.trend(inside)} countedSince={data.history.counted_since} comparedFrom={data.history.compared_from} notes={data.history.notes} country={country} />
      </section>}
      <div className={styles.grid}>
        <ShareTable id="city-professions" title={text.professionsTitle(inside)} note={text.shareNote} head={[columns.profession, text.shareColumn]}
          rows={data.professions.map(row => ({ ...row, name: t.professions[row.profession] || row.profession, href: marketHref({ profession: row.slug }) }))} />
        <ShareTable id="city-skills" title={text.skillsTitle(inside)} note={text.shareNote} head={[columns.skill, text.shareColumn]}
          rows={data.skills.map(row => ({ ...row, name: skillLabel(row.skill, lang), href: marketHref({ skill: row.skill }) }))} />
      </div>
      <div className={`${styles.grid} ${styles.gridEven}`}>
        <section className={styles.card} aria-labelledby="city-salaries">
          <h2 id="city-salaries">{text.salaryTitle(inside)}</h2>
          <SalaryCards data={data} compare={allSalary && text.countrySalary(money(allSalary.median, allSalary.currency, lang), formatCount(allSalary.count, lang))} />
        </section>
        <ShareTable id="city-formats" title={text.formatsTitle(inside)} note={text.shareNote} head={[marketText.formatLabel, text.shareColumn]}
          rows={data.formats.filter(row => row.open).map(row => ({ ...row, name: marketText.formats[row.format], href: marketHref({ work_format: row.format }) }))} />
      </div>
      <LevelsTable levels={data.levels} country={country} href={level => marketHref({ level })} />
      <HiringCompanies city={city} country={country} onSelectCompany={company => setCompanySearch({ value: company, nonce: Date.now() })} />
      <MarketVacancyList key={city} country={country} city={city} profession={null} place={null} level={null} externalSearch={companySearch} />
      <section className={`${styles.card} ${styles.cta}`} aria-labelledby="city-cta">
        <div><h2 id="city-cta">{marketText.ctaTitle}</h2><p>{marketText.ctaText}</p></div>
        <a className={styles.ctaButton} href={link(profileRoute(country))}>{marketText.ctaButton}</a>
      </section>
    </>}
    <p className={styles.muted}><a href={withCountry(link('/cities'))}>{text.allCities}</a> · <a href={withCountry(link('/market'))}>{t.shell.nav.market}</a></p>
    <p className={styles.muted}>{marketText.sourcesNote}</p>
  </main>
}
