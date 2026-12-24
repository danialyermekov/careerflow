import { useEffect, useState } from 'react'
import { useApp } from '../context/AppContext'
import MarketChart, { formatCount } from '../components/MarketChart'
import HiringCompanies from '../components/HiringCompanies'
import SkillTrendsCard from '../components/SkillTrendsCard'
import MarketVacancyList from '../components/MarketVacancyList'
import TelegramFollow from '../components/TelegramFollow'
import { SkeletonCards, SkeletonLines } from '../components/Skeleton'
import { ErrorState } from '../components/DataState'
import { skillLabel } from '../components/VacancyMatches'
import { track } from '../utils/usage'
import { useMarket, useMarketProfessions, useMarketSalaries } from '../utils/useMarketData'
import { LANGUAGE_NAMES, LANGUAGE_PROFESSIONS, PAGE_NAMES, PROFESSION_NAMES, professionFromPage, professionPath, professionSlug } from '../data/professionPages'
import { MARKET_COUNTRIES, countryParam, initialCountry, marketText as textFor, profileRoute, setCountryInAddress } from '../data/marketText'
import { money } from '../utils/money'
import styles from './MarketPage.module.css'
import own from './ProfessionPage.module.css'

const MAX_COMPARE = 4
const KZT_PER_RUB = 5  // the same rough rate the server compares salaries with
const CURRENCY_TO_KZT = { KZT: 1, USD: 500, EUR: 540, RUB: 5 }

function medianKztFor(info) {
  if (!info) return null
  if (info.salary_kzt != null) return info.salary_kzt
  if (info.salary && CURRENCY_TO_KZT[info.salary.currency]) {
    return Math.round(info.salary.median * CURRENCY_TO_KZT[info.salary.currency])
  }
  return null
}

function readCompareSlugs() {
  if (typeof window === 'undefined') return []
  const raw = new URLSearchParams(window.location.search).get('p') || ''
  const validSlugs = new Set(PAGE_NAMES.map(professionSlug))
  const seen = new Set()
  const out = []
  for (const part of raw.split(',')) {
    const slug = part.trim().toLowerCase()
    if (slug && validSlugs.has(slug) && !seen.has(slug)) {
      seen.add(slug)
      out.push(slug)
    }
    if (out.length >= MAX_COMPARE) break
  }
  return out
}

// The market of the page, kept in the address (?country=ru) and in the links between the profession pages.
function useCountry() {
  const [country, setState] = useState(initialCountry)
  const setCountry = value => {
    setCountryInAddress(value)
    setState(value)
    track('market_filtered', 'professions', `country:${value}`)
  }
  return [country, setCountry, href => (country === 'KZ' ? href : `${href}${href.includes('?') ? '&' : '?'}country=${country.toLowerCase()}`)]
}

// The professions of the summary, then its languages: only those with enough vacancies are there.
const overviewRows = data => [...data.items, ...(data.languages || [])]
const offeredLanguages = overview => overview.status === 'done' ? (overview.data.languages || []).map(row => row.profession) : LANGUAGE_NAMES
// «Бэкенд-разработчик» и «Инженер-программист»
const languageProfessions = (t, text) => LANGUAGE_PROFESSIONS.map(name => `«${t.professions[name] || name}»`).join(` ${text.and} `)

const pageText = (t, country) => (country === 'RU' ? { ...t.shell.professionPage, ...t.shell.professionPage.russia } : t.shell.professionPage)

function CountrySwitch({ country, onChange }) {
  const { t } = useApp()
  const text = t.shell.marketPage
  return <div className={styles.controls}><div className={styles.filter}><span>{text.countryLabel}</span>
    <div className={styles.periods} role="group" aria-label={text.countryLabel}>
      {MARKET_COUNTRIES.map(code => <button key={code} type="button" aria-pressed={country === code}
        onClick={() => onChange(code)}>{text.countries[code]}</button>)}
    </div></div></div>
}

// Every level: how many vacancies are open to it and what they pay, in the market's own currency when enough of them state it.
function Levels({ profession, country, levels, withCountry }) {
  const { t, lang, link } = useApp()
  const text = t.shell.professionPage
  const names = t.shell.marketPage.levels
  const currency = country === 'RU' ? 'RUB' : 'KZT'
  if (!levels?.some(row => row.open > 0)) return null
  return <section className={styles.card} aria-labelledby="profession-levels">
    <h2 id="profession-levels">{text.levelsTitle}</h2>
    <div className={styles.tableWrap}><table className={styles.table}>
      <thead><tr><th scope="col">{t.shell.marketPage.level}</th><th scope="col">{t.shell.marketPage.columns.open}</th><th scope="col">{text.levelsSalary}</th></tr></thead>
      <tbody>{levels.map(row => {
        const salary = row.groups.find(group => group.currency === currency) || row.groups[0]
        return <tr key={row.level}>
          <th scope="row">{row.open > 0
            ? <a className={styles.rowLink} href={withCountry(link(`/market?${new URLSearchParams({ profession, level: row.level })}`))}>{names[row.level]}</a>
            : names[row.level]}</th>
          <td>{formatCount(row.open, lang)}</td>
          <td>{salary ? <>{money(salary.median, salary.currency, lang)} <span className={own.sample}>{text.levelsSample(formatCount(salary.count, lang), salary.count)}</span></> : '—'}</td>
        </tr>
      })}</tbody>
    </table></div>
    <p className={styles.muted}>{text.levelsNote}</p>
  </section>
}

function Salaries({ profession, country, withCountry }) {
  const { t, lang } = useApp()
  const text = t.shell.professionPage
  const salaries = useMarketSalaries(profession, country)
  const data = salaries.status === 'done' ? salaries.data : null
  return <><section className={styles.card} aria-labelledby="profession-salaries">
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
  {data && <Levels profession={profession} country={country} levels={data.levels} withCountry={withCountry} />}</>
}

// All professions with links to their pages, enriched with cached market summary (open now, median salary, junior share, top 3 skills).
export function ProfessionIndex() {
  const { t, lang, link } = useApp()
  const [country, setCountry, withCountry] = useCountry()
  const text = pageText(t, country)
  const cmp = text.compare
  // The ticked professions stay in the address, so Back from the comparison returns to them.
  const [selected, setSelected] = useState(readCompareSlugs)
  useEffect(() => {
    const query = new URLSearchParams(window.location.search)
    if (selected.length) query.set('p', selected.join(','))
    else query.delete('p')
    const search = query.toString().replaceAll('%2C', ',')
    window.history.replaceState(window.history.state, '', `${window.location.pathname}${search ? `?${search}` : ''}`)
  }, [selected])
  const overview = useMarketProfessions(country)
  const market = useMarket(overview.status === 'error' ? '' : null, 30, countryParam(country))
  const byName = Object.fromEntries(
    overview.status === 'done'
      ? overviewRows(overview.data).map(row => [row.profession, row])
      : market.status === 'done'
        ? market.data.professions.map(row => [row.profession, { profession: row.profession, open: row.open }])
        : []
  )
  const names = [...PROFESSION_NAMES].sort((a, b) => (byName[b]?.open || 0) - (byName[a]?.open || 0))
  const toggleCompare = slug => {
    setSelected(prev => {
      if (prev.includes(slug)) return prev.filter(item => item !== slug)
      if (prev.length >= MAX_COMPARE) return prev
      return [...prev, slug]
    })
  }
  const bySlug = Object.fromEntries(PAGE_NAMES.map(name => [professionSlug(name), name]))
  const compareHref = withCountry(`${link('/professions/compare')}?p=${selected.join(',')}`)
  const languages = [...offeredLanguages(overview)].sort((a, b) => (byName[b]?.open || 0) - (byName[a]?.open || 0))
  const card = name => {
    const slug = professionSlug(name)
    const info = byName[name]
    const openCount = info?.open || 0
    const juniorPct = info?.junior_share != null && openCount > 0 ? Math.round(info.junior_share * 100) : null
    const medianText = info?.salary ? text.medianShort(money(info.salary.median, info.salary.currency, lang)) : null
    const topSkills = info?.top_skills || []
    const isSelected = selected.includes(slug)
    const disabled = !isSelected && selected.length >= MAX_COMPARE
    return <li key={name} className={`${own.indexCard}${isSelected ? ` ${own.indexCardSelected}` : ''}`}>
      <div className={own.indexHead}>
        <a className={own.indexLink} href={withCountry(link(professionPath(name)))}>{t.professions[name] || name}</a>
        {openCount > 0 && <span className={own.indexOpen}>{text.openCount(formatCount(openCount, lang))}</span>}
      </div>
      {(medianText || juniorPct != null) && <div className={own.indexStats}>
        {medianText && <strong>{medianText}</strong>}
        {juniorPct != null && <span>{text.juniorShare(formatCount(juniorPct, lang))}</span>}
      </div>}
      {topSkills.length > 0 && <p className={own.indexSkills} aria-label={text.topSkillsLabel}>
        {topSkills.map(skill => <span key={skill}>{skillLabel(skill)}</span>)}
      </p>}
      <div className={own.indexFooter}>
        <label className={own.compareCheck}>
          <input
            type="checkbox"
            checked={isSelected}
            disabled={disabled}
            aria-label={`${cmp.checkbox}: ${t.professions[name] || name}`}
            onChange={() => toggleCompare(slug)}
          />
          <span>{cmp.checkbox}</span>
        </label>
      </div>
    </li>
  }

  return <main id="main" className={styles.page}>
    <header className={styles.header}><h1>{text.indexTitle}</h1><p>{text.indexIntro}</p></header>
    <CountrySwitch country={country} onChange={setCountry} />
    {overview.status === 'error' && market.status === 'error' && <ErrorState message={t.shell.marketPage.error} retryLabel={t.product.retry} onRetry={() => { overview.retry(); market.retry() }} />}
    <ul className={own.index}>{names.map(card)}</ul>
    {languages.length > 0 && <section className={own.languages} aria-labelledby="professions-languages">
      <h2 id="professions-languages">{text.languagesTitle}</h2>
      <p className={styles.muted}>{text.languagesNote(languageProfessions(t, text))}</p>
      <ul className={own.index}>{languages.map(card)}</ul>
    </section>}
    {selected.length >= 2 && <div className={own.compareBar} role="region" aria-label={cmp.title}>
      <div className={own.compareBarNames}>
        {selected.map(slug => <span key={slug} className={own.compareBarChip}>{t.professions[bySlug[slug]] || bySlug[slug]}</span>)}
      </div>
      <div className={own.compareBarActions}>
        <button type="button" className={own.compareClearBtn} onClick={() => setSelected([])}>{cmp.clear}</button>
        <a href={compareHref} className={styles.ctaButton}>{cmp.barBtn(selected.length)}</a>
      </div>
    </div>}
    <p className={styles.muted}>{textFor(t.shell.marketPage, country).sourcesNote}</p>
  </main>
}

export function ProfessionCompare() {
  const { t, lang, link } = useApp()
  const [country, setCountry, withCountry] = useCountry()
  const text = pageText(t, country)
  const cmp = { ...text.compare, ...(country === 'RU' ? { intro: text.compareIntro } : {}) }
  const medianLabel = country === 'RU' ? text.medianLabel : cmp.rows.medianKzt
  const median = info => {
    const kzt = medianKztFor(info)
    if (kzt == null) return '—'
    return country === 'RU' ? money(Math.round(kzt / KZT_PER_RUB), 'RUB', lang) : money(kzt, 'KZT', lang)
  }
  const overview = useMarketProfessions(country)
  const slugs = readCompareSlugs()
  const bySlug = Object.fromEntries(PAGE_NAMES.map(name => [professionSlug(name), name]))
  const itemsBySlug = overview.status === 'done'
    ? Object.fromEntries(overviewRows(overview.data).map(row => [row.slug, row]))
    : {}
  const rows = slugs.map(slug => {
    const name = bySlug[slug]
    const info = itemsBySlug[slug] || { profession: name, slug, open: 0, new_7d: 0, junior_share: null, top_skills: [], skills: [], salary: null, salary_kzt: null }
    return { slug, name, label: t.professions[name] || name, info }
  })

  const skillSets = rows.map(row => new Set((row.info.skills?.length ? row.info.skills : row.info.top_skills || []).map(s => s.toLowerCase())))
  const commonSkills = rows.length >= 2
    ? [...skillSets[0]].filter(skill => skillSets.every(set => set.has(skill)))
    : []
  const commonSet = new Set(commonSkills)
  const professionsHref = withCountry(link('/professions'))

  return <main id="main" className={styles.page}>
    <nav className={own.breadcrumb} aria-label={text.breadcrumb}>
      <a href={professionsHref}>{text.breadcrumb}</a> / <span>{cmp.title}</span>
    </nav>
    <header className={styles.header}>
      <h1>{cmp.title}</h1>
      <p>{cmp.intro}</p>
    </header>
    <CountrySwitch country={country} onChange={setCountry} />

    {overview.status === 'error' && <ErrorState message={t.shell.marketPage.error} retryLabel={t.product.retry} onRetry={overview.retry} />}
    {overview.status === 'loading' && <SkeletonCards count={2} rows={3} label={t.shell.loading} />}

    {overview.status === 'done' && rows.length < 2 && (
      <section className={styles.card}>
        <p className={styles.muted}>{cmp.needMore}</p>
        <p style={{ marginTop: 12 }}><a className={styles.ctaButton} href={professionsHref}>{text.allProfessions}</a></p>
      </section>
    )}

    {overview.status === 'done' && rows.length >= 2 && <>
      <section className={styles.card} aria-labelledby="compare-table-heading">
        <h2 id="compare-table-heading" className={own.hidden}>{cmp.title}</h2>
        <div className={own.compareTableWrap}>
          <table className={own.compareTable}>
            <thead>
              <tr>
                <td />
                {rows.map(row => (
                  <th key={row.slug} scope="col">
                    <a href={withCountry(link(professionPath(row.name)))}>{row.label}</a>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              <tr>
                <th scope="row">{cmp.rows.open}</th>
                {rows.map(row => <td key={row.slug}>{formatCount(row.info.open || 0, lang)}</td>)}
              </tr>
              <tr>
                <th scope="row">{cmp.rows.new7d}</th>
                {rows.map(row => <td key={row.slug}>{row.info.new_7d != null ? `+${formatCount(row.info.new_7d, lang)}` : '—'}</td>)}
              </tr>
              <tr>
                <th scope="row">{cmp.rows.juniorShare}</th>
                {rows.map(row => <td key={row.slug}>{row.info.junior_share != null && row.info.open > 0 ? `${Math.round(row.info.junior_share * 100)}%` : '—'}</td>)}
              </tr>
              <tr>
                <th scope="row">{medianLabel}</th>
                {rows.map(row => <td key={row.slug}>{median(row.info)}</td>)}
              </tr>
              <tr>
                <th scope="row">{cmp.rows.topSkills}</th>
                {rows.map(row => {
                  const list = row.info.skills?.length ? row.info.skills.slice(0, 6) : (row.info.top_skills || [])
                  return <td key={row.slug}>
                    <div className={own.compareSkillList}>
                      {list.length ? list.map(skill => (
                        <span key={skill} className={`${own.compareSkillTag}${commonSet.has(skill.toLowerCase()) ? ` ${own.compareSkillCommon}` : ''}`}>
                          {skillLabel(skill)}
                        </span>
                      )) : '—'}
                    </div>
                  </td>
                })}
              </tr>
              <tr>
                <th scope="row">{cmp.rows.commonSkills}</th>
                <td colSpan={rows.length}>
                  {commonSkills.length ? (
                    <div className={own.compareSkillList}>
                      {commonSkills.map(skill => (
                        <span key={skill} className={`${own.compareSkillTag} ${own.compareSkillCommon}`}>{skillLabel(skill)}</span>
                      ))}
                    </div>
                  ) : <span className={styles.muted}>{cmp.noCommon}</span>}
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div className={own.compareCards}>
          {rows.map(row => {
            const list = row.info.skills?.length ? row.info.skills.slice(0, 6) : (row.info.top_skills || [])
            return (
              <article key={row.slug} className={own.compareCard}>
                <h2><a href={withCountry(link(professionPath(row.name)))}>{row.label}</a></h2>
                <dl className={own.compareDl}>
                  <div><dt>{cmp.rows.open}</dt><dd>{formatCount(row.info.open || 0, lang)}</dd></div>
                  <div><dt>{cmp.rows.new7d}</dt><dd>{row.info.new_7d != null ? `+${formatCount(row.info.new_7d, lang)}` : '—'}</dd></div>
                  <div><dt>{cmp.rows.juniorShare}</dt><dd>{row.info.junior_share != null && row.info.open > 0 ? `${Math.round(row.info.junior_share * 100)}%` : '—'}</dd></div>
                  <div><dt>{medianLabel}</dt><dd>{median(row.info)}</dd></div>
                </dl>
                {list.length > 0 && (
                  <div className={own.compareSkillList}>
                    {list.map(skill => (
                      <span key={skill} className={`${own.compareSkillTag}${commonSet.has(skill.toLowerCase()) ? ` ${own.compareSkillCommon}` : ''}`}>
                        {skillLabel(skill)}
                      </span>
                    ))}
                  </div>
                )}
              </article>
            )
          })}
          <article className={own.compareCard}>
            <h2>{cmp.rows.commonSkills}</h2>
            {commonSkills.length ? (
              <div className={own.compareSkillList}>
                {commonSkills.map(skill => (
                  <span key={skill} className={`${own.compareSkillTag} ${own.compareSkillCommon}`}>{skillLabel(skill)}</span>
                ))}
              </div>
            ) : <p className={styles.muted}>{cmp.noCommon}</p>}
          </article>
        </div>
      </section>
    </>}
    <p className={styles.muted}><a href={professionsHref}>{text.allProfessions}</a></p>
  </main>
}

// Links to the pages of single languages: on the pages of the professions they are counted in and on their own.
function Languages({ profession, country, withCountry }) {
  const { t, lang, link } = useApp()
  const text = t.shell.professionPage
  const isLanguage = LANGUAGE_NAMES.includes(profession)
  const shown = isLanguage || LANGUAGE_PROFESSIONS.includes(profession)
  const overview = useMarketProfessions(shown ? country : null)
  const open = Object.fromEntries(overview.status === 'done' ? (overview.data.languages || []).map(row => [row.profession, row.open]) : [])
  const names = offeredLanguages(overview).filter(name => name !== profession)
  if (!shown || (!isLanguage && !names.length)) return null
  return <section className={styles.card} aria-labelledby="profession-languages">
    <h2 id="profession-languages">{text.languagesTitle}</h2>
    <p className={styles.muted}>{(isLanguage ? text.languageNote : text.languagesNote)(languageProfessions(t, text))}</p>
    <ul className={own.languageLinks}>{[...(isLanguage ? LANGUAGE_PROFESSIONS : []), ...names].map(name => <li key={name}>
      <a href={withCountry(link(professionPath(name)))}>{t.professions[name] || name}{open[name] ? <span>{formatCount(open[name], lang)}</span> : null}</a>
    </li>)}</ul>
  </section>
}

// One profession: demand by day, the skills its vacancies ask for, stated salaries and open postings.
export default function ProfessionPage({ page }) {
  const { t, lang, link } = useApp()
  const [companySearch, setCompanySearch] = useState(null)
  const selectCompany = company => setCompanySearch({ value: company, nonce: Date.now() })
  const [country, setCountry, withCountry] = useCountry()
  const profession = professionFromPage(page)
  const market = useMarket(profession, 30, countryParam(country))
  if (page === 'professions/compare') return <ProfessionCompare />
  if (!profession) return <ProfessionIndex />
  const text = pageText(t, country)
  const marketText = textFor(t.shell.marketPage, country)
  const name = t.professions[profession] || profession
  const data = market.status === 'done' ? market.data : null
  return <main id="main" className={styles.page}>
    <nav className={own.breadcrumb} aria-label={text.breadcrumb}><a href={withCountry(link('/professions'))}>{text.breadcrumb}</a> / <span>{name}</span></nav>
    <header className={styles.header}><h1>{text.title(name)}</h1><p>{text.intro(name)}</p></header>
    <CountrySwitch country={country} onChange={value => { setCompanySearch(null); setCountry(value) }} />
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
        <MarketChart series={data.series} title={name} countedSince={data.counted_since} notes={data.notes} country={country} />
      </section>
      <Languages profession={profession} country={country} withCountry={withCountry} />
      <Salaries profession={profession} country={country} withCountry={withCountry} />
      <SkillTrendsCard
        id="profession-skills"
        title={text.skillsTitle}
        skills={data.skills}
        days={30}
        profession={profession}
        country={country}
      />
      <HiringCompanies profession={profession} country={country} onSelectCompany={selectCompany} />
      <MarketVacancyList key={country} country={country} profession={profession} place={null} level={null} externalSearch={companySearch} />
      <TelegramFollow profession={profession} country={country} />
      <section className={`${styles.card} ${styles.cta}`} aria-labelledby="profession-cta">
        <div><h2 id="profession-cta">{marketText.ctaTitle}</h2><p>{marketText.ctaText}</p></div>
        <a className={styles.ctaButton} href={link(profileRoute(country))}>{marketText.ctaButton}</a>
      </section>
    </>}
    <p className={styles.muted}>
      <a href={withCountry(link(`/market?${new URLSearchParams({ profession })}`))}>{text.marketLink}</a> · <a href={withCountry(link('/professions'))}>{text.allProfessions}</a>
    </p>
    <p className={styles.muted}>{marketText.sourcesNote}</p>
  </main>
}
