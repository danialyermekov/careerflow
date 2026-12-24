import { useState } from 'react'
import { useApp } from '../context/AppContext'
import MarketChart, { formatCount } from '../components/MarketChart'
import HiringCompanies from '../components/HiringCompanies'
import MarketVacancyList from '../components/MarketVacancyList'
import { CountrySwitch, LevelsTable, SalaryCards, useCountry } from '../components/MarketParts'
import ShareBar, { ShareScale, percentOf } from '../components/ShareBar'
import { SkeletonCards } from '../components/Skeleton'
import { ErrorState } from '../components/DataState'
import { useMarketSkill, useMarketSkills } from '../utils/useMarketData'
import { shareLimit } from '../utils/chartScale'
import { LANGUAGE_NAMES, professionPath } from '../data/professionPages'
import { SKILL_PAGES, skillFromPage, skillPath } from '../data/skillPages'
import { skillLabel } from '../data/skillLabels'
import { marketText as textFor, profileRoute } from '../data/marketText'
import styles from './MarketPage.module.css'
import own from './SkillPage.module.css'

const pageText = (t, country) => (country === 'RU' ? { ...t.shell.skillPage, ...t.shell.skillPage.russia } : t.shell.skillPage)

// All skills with a page, the most wanted first.
function SkillIndex() {
  const { t, lang, link } = useApp()
  const [country, setCountry, withCountry] = useCountry('skills')
  const text = pageText(t, country)
  const skills = useMarketSkills(country)
  const rows = skills.status === 'done' ? skills.data.items : SKILL_PAGES.map(skill => ({ skill }))
  const elsewhere = ['1C Developer', ...LANGUAGE_NAMES.filter(name => name !== 'Python Developer')]
  return <main id="main" className={styles.page}>
    <header className={styles.header}><h1>{text.indexTitle}</h1><p>{text.indexIntro}</p></header>
    <CountrySwitch country={country} onChange={setCountry} />
    {skills.status === 'error' && <ErrorState message={t.shell.marketPage.error} retryLabel={t.product.retry} onRetry={skills.retry} />}
    <section className={styles.card} aria-labelledby="skills-list" aria-busy={skills.status === 'loading' || undefined}>
      <h2 id="skills-list" className={own.hidden}>{text.breadcrumb}</h2>
      <ul className={own.index}>{rows.map(row => <li key={row.skill}>
        <a href={withCountry(link(skillPath(row.skill)))}>{skillLabel(row.skill)}</a>
        <span>{row.open != null && formatCount(row.open, lang)}</span>
        <span className={own.share}>{row.share != null && percentOf(row.share)}</span>
      </li>)}</ul>
      <p className={styles.muted}>{text.indexNote}</p>
    </section>
    <p className={styles.muted}>{text.elsewhere} {elsewhere.map((name, index) => <span key={name}>{index > 0 && ', '}<a href={withCountry(link(professionPath(name)))}>{t.professions[name] || name}</a></span>)}.</p>
    <p className={styles.muted}>{textFor(t.shell.marketPage, country).sourcesNote}</p>
  </main>
}

function ShareTable({ id, title, note, head, rows }) {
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

// One skill: who asks for it, together with what, what those vacancies pay, and the vacancies themselves.
export default function SkillPage({ page }) {
  const { t, lang, link } = useApp()
  const [companySearch, setCompanySearch] = useState(null)
  const [country, setCountry, withCountry] = useCountry('skills')
  const skill = skillFromPage(page)
  const state = useMarketSkill(skill, country)
  if (!skill) return <SkillIndex />
  const text = pageText(t, country)
  const marketText = textFor(t.shell.marketPage, country)
  const columns = marketText.columns
  const name = skillLabel(skill)
  const data = state.status === 'done' ? state.data : null
  const marketHref = extra => withCountry(link(`/market?${new URLSearchParams({ skill, ...extra })}`))
  return <main id="main" className={styles.page}>
    <nav className={own.breadcrumb} aria-label={text.breadcrumb}><a href={withCountry(link('/skills'))}>{text.breadcrumb}</a> / <span>{name}</span></nav>
    <header className={styles.header}><h1>{text.title(name)}</h1><p>{text.intro(name)}</p></header>
    <CountrySwitch country={country} onChange={value => { setCompanySearch(null); setCountry(value) }} />
    {state.status === 'error' && <ErrorState message={marketText.error} retryLabel={t.product.retry} onRetry={state.retry} />}
    {state.status === 'loading' && <SkeletonCards count={2} rows={3} label={t.shell.loading} />}
    {data && !data.open && <p className={styles.card}>{text.none(name)}</p>}
    {data && data.open > 0 && <>
      <dl className={styles.stats}>
        <div><dt>{text.open(name)}</dt><dd>{formatCount(data.open, lang)}</dd></div>
        <div><dt>{text.share}</dt><dd>{percentOf(data.share)}</dd></div>
        <div><dt>{text.fresh}</dt><dd>{formatCount(data.new_7d, lang)}</dd></div>
        <div><dt>{text.junior}</dt><dd>{formatCount(data.junior, lang)}</dd></div>
      </dl>
      {data.history?.series.length > 1 && <section className={styles.card} aria-label={text.trend(name)}>
        <MarketChart series={data.history.series} title={text.trend(name)} countedSince={data.history.counted_since} notes={data.history.notes} country={country} />
      </section>}
      <div className={styles.grid}>
        <ShareTable id="skill-professions" title={text.professionsTitle(name)} note={text.professionsNote(name)} head={[columns.profession, text.professionsShare]}
          rows={data.professions.map(row => ({ ...row, name: t.professions[row.profession] || row.profession, href: withCountry(link(professionPath(row.profession))) }))} />
        <ShareTable id="skill-with" title={text.withTitle(name)} note={text.withNote(name)} head={[columns.skill, text.withShare(name)]}
          rows={data.with.map(row => ({ ...row, name: skillLabel(row.skill), href: skillPath(row.skill) && withCountry(link(skillPath(row.skill))) }))} />
      </div>
      <section className={styles.card} aria-labelledby="skill-salaries">
        <h2 id="skill-salaries">{text.salaryTitle(name)}</h2>
        <SalaryCards data={data} />
      </section>
      <LevelsTable levels={data.levels} country={country} href={level => marketHref({ level })} />
      <HiringCompanies skill={skill} country={country} onSelectCompany={company => setCompanySearch({ value: company, nonce: Date.now() })} />
      <MarketVacancyList key={country} country={country} skill={skill} profession={null} place={null} level={null} externalSearch={companySearch} />
      <section className={`${styles.card} ${styles.cta}`} aria-labelledby="skill-cta">
        <div><h2 id="skill-cta">{marketText.ctaTitle}</h2><p>{marketText.ctaText}</p></div>
        <a className={styles.ctaButton} href={link(profileRoute(country))}>{marketText.ctaButton}</a>
      </section>
    </>}
    <p className={styles.muted}><a href={withCountry(link('/skills'))}>{text.allSkills}</a> · <a href={withCountry(link('/market'))}>{t.shell.nav.market}</a></p>
    <p className={styles.muted}>{marketText.sourcesNote}</p>
  </main>
}
