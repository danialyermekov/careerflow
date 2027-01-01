import { useEffect, useRef, useState } from 'react'
import { useApp } from '../context/AppContext'
import MarketNav from '../components/MarketNav'
import MarketChart, { formatCount } from '../components/MarketChart'
import HiringCompanies from '../components/HiringCompanies'
import RelatedProfessions from '../components/RelatedProfessions'
import SkillTrendsCard from '../components/SkillTrendsCard'
import MarketVacancyList from '../components/MarketVacancyList'
import { CountrySwitch, LevelsTable, SalaryCards, useCountry } from '../components/MarketParts'
import TelegramFollow from '../components/TelegramFollow'
import { ButtonSpinner, SkeletonCards, SkeletonLines } from '../components/Skeleton'
import { ErrorState } from '../components/DataState'
import { skillLabel } from '../data/skillLabels'
import { useMarket, useMarketProfessions, useMarketSalaries, usePlanFromZero } from '../utils/useMarketData'
import { LANGUAGE_NAMES, LANGUAGE_PROFESSIONS, PAGE_NAMES, PROFESSION_NAMES, professionFromPage, professionPath, professionSlug } from '../data/professionPages'
import { countryParam, marketText as textFor, profileRoute } from '../data/marketText'
import { money } from '../utils/money'
import { FEW_SALARIES } from '../components/SalaryBand'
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

// The chosen professions stay in the address: Back returns to them, and the comparison can be sent as a link.
function useCompareSlugs() {
  const [slugs, setSlugs] = useState(readCompareSlugs)
  useEffect(() => {
    const query = new URLSearchParams(window.location.search)
    if (slugs.length) query.set('p', slugs.join(','))
    else query.delete('p')
    const search = query.toString().replaceAll('%2C', ',')
    window.history.replaceState(window.history.state, '', `${window.location.pathname}${search ? `?${search}` : ''}`)
  }, [slugs])
  return [slugs, setSlugs]
}

// Pairs people hesitate between, offered while nothing is chosen.
const COMPARE_PAIRS = [['data-analyst', 'data-scientist'], ['frontend-developer', 'backend-developer'], ['business-analyst', 'project-manager'], ['java-developer', 'python-developer']]

// What is compared and one more to add, on the page of the comparison itself.
function ComparePicker({ slugs, onChange, bySlug, languages }) {
  const { t } = useApp()
  const cmp = t.shell.professionPage.compare
  const label = slug => t.professions[bySlug[slug]] || bySlug[slug]
  const options = names => names.map(professionSlug).filter(slug => !slugs.includes(slug)).sort((a, b) => label(a).localeCompare(label(b)))
    .map(slug => <option key={slug} value={slug}>{label(slug)}</option>)
  // The arrows on a closed list choose at once, so a choice made with the keyboard waits for Enter or the button.
  const [waiting, setWaiting] = useState('')
  const byKey = useRef(false)
  const select = useRef(null)
  const chosen = useRef(null)
  const moved = useRef(false)
  const change = next => { moved.current = true; setWaiting(''); onChange(next) }
  const add = slug => change([...slugs, slug])
  useEffect(() => { // the control that was pressed may be gone, and the focus with it
    if (moved.current && !document.activeElement?.closest('main')) (select.current || chosen.current?.querySelector('li:last-child button'))?.focus()
    moved.current = false
  }, [slugs])
  const pairs = COMPARE_PAIRS.filter(pair => pair.every(slug => !LANGUAGE_NAMES.includes(bySlug[slug]) || languages.includes(bySlug[slug])))
  return <section className={own.picker} aria-label={cmp.hint}>
    {slugs.length > 0 && <ul ref={chosen} className={own.pickerChosen}>{slugs.map(slug => <li key={slug}>
      {label(slug)}
      <button type="button" aria-label={cmp.remove(label(slug))} onClick={() => change(slugs.filter(item => item !== slug))}>×</button>
    </li>)}</ul>}
    {slugs.length < MAX_COMPARE
      ? <div className={styles.controls}><label><span>{cmp.add}</span>
        <select ref={select} value={waiting} onPointerDown={() => { byKey.current = false }}
          onKeyDown={event => { byKey.current = true; if (event.key === 'Enter' && waiting) { event.preventDefault(); add(waiting) } }}
          onChange={event => { if (byKey.current) setWaiting(event.target.value); else if (event.target.value) add(event.target.value) }}>
          <option value="">{cmp.choose}</option>
          <optgroup label={cmp.professions}>{options(PROFESSION_NAMES)}</optgroup>
          {languages.length > 0 && <optgroup label={t.shell.professionPage.languagesTitle}>{options(languages)}</optgroup>}
        </select></label>
        {waiting && <button type="button" className={own.pickerAdd} onClick={() => add(waiting)}>{cmp.addChosen}</button>}</div>
      : <p className={styles.muted}>{cmp.full(MAX_COMPARE)}</p>}
    {slugs.length === 0 && <div className={own.pickerPairs}><span>{cmp.pairs}</span>
      {pairs.map(pair => <button key={pair.join()} type="button" onClick={() => change(pair)}>{pair.map(label).join(cmp.versus)}</button>)}
    </div>}
    {slugs.length === 1 && <p className={styles.muted}>{cmp.oneMore}</p>}
  </section>
}

// The market of the page, kept in the address (?country=ru) and in the links between the profession pages.
// The professions of the summary, then its languages: only those with enough vacancies are there.
const overviewRows = data => [...data.items, ...(data.languages || [])]
const offeredLanguages = overview => overview.status === 'done' ? (overview.data.languages || []).map(row => row.profession) : LANGUAGE_NAMES
// «Бэкенд-разработчик» и «Инженер-программист», in English “Backend Developer” and “Software Engineer”
const languageProfessions = (t, text) => {
  const names = LANGUAGE_PROFESSIONS.map(name => text.quoted(t.professions[name] || name))
  return [names.slice(0, -1).join(', '), names[names.length - 1]].join(` ${text.and} `)
}

const pageText = (t, country) => (country === 'RU' ? { ...t.shell.professionPage, ...t.shell.professionPage.russia } : t.shell.professionPage)

function Salaries({ profession, country, withCountry }) {
  const { t, link } = useApp()
  const text = t.shell.professionPage
  const salaries = useMarketSalaries(profession, country)
  const data = salaries.status === 'done' ? salaries.data : null
  return <><section className={styles.card} aria-labelledby="profession-salaries">
    <h2 id="profession-salaries">{text.salaryTitle}</h2>
    {salaries.status === 'loading' && <SkeletonLines lines={2} label={t.shell.loading} />}
    {salaries.status === 'error' && <p className={styles.muted} role="alert">{text.salaryError}</p>}
    {data && <SalaryCards data={data} />}
  </section>
  {data && <LevelsTable levels={data.levels} country={country} href={level => withCountry(link(`/market?${new URLSearchParams({ profession, level })}`))} />}</>
}

// All professions with links to their pages, enriched with cached market summary (open now, median salary, junior share, top 3 skills).
export function ProfessionIndex() {
  const { t, lang, link } = useApp()
  const [country, setCountry, withCountry] = useCountry()
  const text = pageText(t, country)
  const cmp = text.compare
  const [selected, setSelected] = useCompareSlugs()
  const [sort, setSort] = useState('open')
  const [dir, setDir] = useState('desc')
  const overview = useMarketProfessions(country)
  const market = useMarket(overview.status === 'error' ? '' : null, 30, countryParam(country))
  const byName = Object.fromEntries(
    overview.status === 'done'
      ? overviewRows(overview.data).map(row => [row.profession, row])
      : market.status === 'done'
        ? market.data.professions.map(row => [row.profession, { profession: row.profession, open: row.open }])
        : []
  )
  const toggleSort = column => {
    if (sort === column) setDir(current => current === 'desc' ? 'asc' : 'desc')
    else { setSort(column); setDir('desc') }
  }
  const sortList = list => [...list].sort((a, b) => {
    const sign = dir === 'desc' ? 1 : -1
    if (sort === 'salary') {
      const sa = medianKztFor(byName[a])
      const sb = medianKztFor(byName[b])
      if (sa == null && sb == null) return (byName[b]?.open || 0) - (byName[a]?.open || 0)
      if (sa == null) return 1
      if (sb == null) return -1
      return (sb - sa) * sign || (byName[b]?.open || 0) - (byName[a]?.open || 0)
    }
    return ((byName[b]?.open || 0) - (byName[a]?.open || 0)) * sign
  })
  // The rows are in the order of the numbers, so they wait for them. A page built for search engines links every profession at once.
  const loading = !import.meta.env.SSR && (overview.status === 'loading' || market.status === 'loading')
  const names = sortList(PROFESSION_NAMES)
  const toggleCompare = slug => {
    setSelected(prev => {
      if (prev.includes(slug)) return prev.filter(item => item !== slug)
      if (prev.length >= MAX_COMPARE) return prev
      return [...prev, slug]
    })
  }
  const bySlug = Object.fromEntries(PAGE_NAMES.map(name => [professionSlug(name), name]))
  const compareHref = withCountry(`${link('/professions/compare')}?p=${selected.join(',')}`)
  const languages = sortList(offeredLanguages(overview))
  const cols = {
    profession: t.shell.marketPage.columns.profession,
    open: t.shell.marketPage.columns.open,
    salary: t.shell.salariesPage.median,
    junior: cmp.rows.juniorShare,
    skills: text.topSkillsLabel,
    compare: cmp.checkbox,
  }
  const sortMark = column => sort !== column ? '↕' : dir === 'desc' ? '↓' : '↑'
  const sortAria = column => sort !== column ? 'none' : dir === 'desc' ? 'descending' : 'ascending'

  const renderTable = (list, labelId) => <div className={own.catalogCard}>
    <table className={own.catalogTable} aria-labelledby={labelId}>
      <thead>
        <tr>
          <th scope="col">{cols.profession}</th>
          <th scope="col" className={own.numCol} aria-sort={sortAria('open')}>
            <button type="button" className={own.sortBtn} data-active={sort === 'open' || undefined} onClick={() => toggleSort('open')}>
              {cols.open} <span aria-hidden="true">{sortMark('open')}</span>
            </button>
          </th>
          <th scope="col" className={own.numCol} aria-sort={sortAria('salary')}>
            <button type="button" className={own.sortBtn} data-active={sort === 'salary' || undefined} onClick={() => toggleSort('salary')}>
              {cols.salary} <span aria-hidden="true">{sortMark('salary')}</span>
            </button>
          </th>
          <th scope="col" className={own.numCol}>{cols.junior}</th>
          <th scope="col">{cols.skills}</th>
          <th scope="col" className={own.cmpCol}>{cols.compare}</th>
        </tr>
      </thead>
      <tbody>{list.map(name => {
        const slug = professionSlug(name)
        const info = byName[name]
        const openCount = info?.open || 0
        const juniorPct = info?.junior_share != null && openCount > 0 ? Math.round(info.junior_share * 100) : null
        const medianText = info?.salary ? text.medianShort(money(info.salary.median, info.salary.currency, lang)) : null
        const salaryFew = !medianText && overview.status === 'done'
        const topSkills = info?.top_skills || []
        const isSelected = selected.includes(slug)
        const disabled = !isSelected && selected.length >= MAX_COMPARE
        return <tr key={name} className={isSelected ? own.rowSelected : undefined}>
          <th scope="row" className={own.nameCell}>
            <a className={own.tableLink} href={withCountry(link(professionPath(name)))}>{t.professions[name] || name}</a>
          </th>
          <td className={own.numCell} data-label={cols.open}>{openCount > 0 ? formatCount(openCount, lang) : '—'}</td>
          <td className={own.numCell} data-label={cols.salary}>
            {medianText ? <><strong>{medianText}</strong>{info.salary.count < FEW_SALARIES && <span className={own.mutedCell}> · {t.shell.salariesPage.few}</span>}</> : <span className={own.mutedCell}>{salaryFew ? text.salaryFew : '—'}</span>}
          </td>
          <td className={own.numCell} data-label={cols.junior}>{juniorPct != null ? `${formatCount(juniorPct, lang)}%` : '—'}</td>
          <td className={own.skillsCell} data-label={cols.skills}>
            {topSkills.length > 0 ? <span className={own.indexSkills}>{topSkills.map(skill => <span key={skill}>{skillLabel(skill, lang)}</span>)}</span> : '—'}
          </td>
          <td className={own.cmpCell} data-label={cols.compare}>
            <label className={own.compareCheck}>
              <input
                type="checkbox"
                checked={isSelected}
                disabled={disabled}
                aria-label={`${cmp.checkbox}: ${t.professions[name] || name}`}
                onChange={() => toggleCompare(slug)}
              />
              <span className={own.mobileOnly}>{cmp.checkbox}</span>
            </label>
          </td>
        </tr>
      })}</tbody>
    </table>
  </div>

  return <main id="main" className={styles.page}>
    <MarketNav current="professions" />
    <header className={styles.header}><h1 id="professions-heading">{text.indexTitle}</h1><p>{text.indexIntro}</p></header>
    <div className={styles.controls}>
      <CountrySwitch country={country} onChange={setCountry} />
      <div className={`${styles.periods} ${own.mobileSort}`} role="group" aria-label={cols.open}>
        <button type="button" aria-pressed={sort === 'open'} onClick={() => toggleSort('open')}>{cols.open} {sortMark('open')}</button>
        <button type="button" aria-pressed={sort === 'salary'} onClick={() => toggleSort('salary')}>{cols.salary} {sortMark('salary')}</button>
      </div>
    </div>
    <p className={styles.muted}><a href={withCountry(link('/professions/compare'))}>{cmp.title}</a></p>
    {overview.status === 'error' && market.status === 'error' && <ErrorState message={t.shell.marketPage.error} retryLabel={t.product.retry} onRetry={() => { overview.retry(); market.retry() }} />}
    {loading ? <SkeletonCards count={8} rows={2} label={t.shell.loading} />
      : renderTable(names, 'professions-heading')}
    {/* Which languages have enough vacancies is known with the numbers: before them all six would be offered to compare. */}
    {!loading && languages.length > 0 && <section className={own.languages} aria-labelledby="professions-languages">
      <h2 id="professions-languages">{text.languagesTitle}</h2>
      <p className={styles.muted}>{text.languagesNote(languageProfessions(t, text))}</p>
      {renderTable(languages, 'professions-languages')}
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
  const [slugs, setSlugs] = useCompareSlugs()
  const text = pageText(t, country)
  const cmp = { ...text.compare, ...(country === 'RU' ? { intro: text.compareIntro } : {}) }
  const medianLabel = country === 'RU' ? text.medianLabel : cmp.rows.medianKzt
  const median = info => {
    const kzt = medianKztFor(info)
    if (kzt == null) return '—'
    return country === 'RU' ? money(Math.round(kzt / KZT_PER_RUB), 'RUB', lang) : money(kzt, 'KZT', lang)
  }
  const overview = useMarketProfessions(country)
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
    <MarketNav current="professions" inside />
    <nav className={own.breadcrumb} aria-label={text.breadcrumb}>
      <a href={professionsHref}>{text.breadcrumb}</a> / <span>{cmp.title}</span>
    </nav>
    <header className={styles.header}>
      <h1>{cmp.title}</h1>
      <p>{cmp.intro}</p>
    </header>
    <CountrySwitch country={country} onChange={setCountry} />
    <ComparePicker slugs={slugs} onChange={setSlugs} bySlug={bySlug} languages={offeredLanguages(overview)} />

    {overview.status === 'error' && <ErrorState message={t.shell.marketPage.error} retryLabel={t.product.retry} onRetry={overview.retry} />}
    {overview.status === 'loading' && <SkeletonCards count={2} rows={3} label={t.shell.loading} />}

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
                          {skillLabel(skill, lang)}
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
                        <span key={skill} className={`${own.compareSkillTag} ${own.compareSkillCommon}`}>{skillLabel(skill, lang)}</span>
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
                        {skillLabel(skill, lang)}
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
                  <span key={skill} className={`${own.compareSkillTag} ${own.compareSkillCommon}`}>{skillLabel(skill, lang)}</span>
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
// A plan needs 25 vacancies of the last 30 days (backend application/market_profiles.py), the page counts 60 days.
const MAYBE_FEW = 50

export default function ProfessionPage({ page, onPlanFromZero, planLoading = false, planError = '' }) {
  const { t, lang, link } = useApp()
  const [companySearch, setCompanySearch] = useState(null)
  const selectCompany = company => setCompanySearch({ value: company, nonce: Date.now() })
  const [country, setCountry, withCountry] = useCountry()
  const profession = professionFromPage(page)
  const market = useMarket(profession, 30, countryParam(country))
  // The one-language pages are parts of other professions and have no plan of their own.
  const planned = onPlanFromZero && PROFESSION_NAMES.includes(profession) ? profession : null
  // Asked only where vacancies may be too few: the check counts towards the visitor's limit of plan requests.
  const zeroPlan = usePlanFromZero(market.data?.snapshot.open < MAYBE_FEW ? planned : null, lang, country)
  if (page === 'professions/compare') return <ProfessionCompare />
  if (!profession) return <ProfessionIndex />
  const text = pageText(t, country)
  const marketText = textFor(t.shell.marketPage, country)
  const name = t.professions[profession] || profession
  const data = market.status === 'done' ? market.data : null
  const planButton = className => !planned ? null : zeroPlan.data && !zeroPlan.data.steps.length
    ? <p className={own.planFew}>{text.planFew}</p>
    : <button type="button" className={className} disabled={planLoading || market.status === 'loading' || zeroPlan.status === 'loading'} aria-busy={planLoading || undefined} onClick={() => onPlanFromZero(profession, country)}>
      {planLoading && <ButtonSpinner />}{text.planFromZero}</button>
  return <main id="main" className={styles.page}>
    <MarketNav current="professions" inside />
    <nav className={own.breadcrumb} aria-label={text.breadcrumb}><a href={withCountry(link('/professions'))}>{text.breadcrumb}</a> / <span>{name}</span></nav>
    <header className={styles.header}><h1>{text.title(name)}</h1><p>{text.intro(name)}</p>{planButton(own.planLink)}{planned && planError && <p role="alert">{planError}</p>}</header>
    <CountrySwitch country={country} onChange={value => { setCompanySearch(null); setCountry(value, companySearch?.value) }} />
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
        <MarketChart series={data.series} title={name} countedSince={data.counted_since} comparedFrom={data.compared_from} notes={data.notes} country={country} />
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
        wide
      />
      <RelatedProfessions profession={profession} country={country} withCountry={withCountry} />
      <HiringCompanies profession={profession} country={country} onSelectCompany={selectCompany} />
      <MarketVacancyList key={country} country={country} profession={profession} place={null} level={null} externalSearch={companySearch} />
      <TelegramFollow profession={profession} country={country} />
      <section className={`${styles.card} ${styles.cta}`} aria-labelledby="profession-cta">
        <div><h2 id="profession-cta">{marketText.ctaTitle}</h2><p>{marketText.ctaText}</p></div>
        <div className={own.ctaActions}><a className={styles.ctaButton} href={link(profileRoute(country))}>{marketText.ctaButton}</a>{planButton(own.planButton)}</div>
      </section>
    </>}
    <p className={styles.muted}>
      <a href={withCountry(link(`/market?${new URLSearchParams({ profession })}`))}>{text.marketLink}</a> · <a href={withCountry(link('/professions'))}>{text.allProfessions}</a>
    </p>
    <p className={styles.muted}>{marketText.sourcesNote}</p>
  </main>
}
