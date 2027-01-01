import { useEffect } from 'react'
import { useApp } from '../context/AppContext'
import MarketChart, { formatCount, formatDay } from '../components/MarketChart'
import SkillDemand from '../components/SkillDemand'
import { FEW_SALARIES } from '../components/SalaryBand'
import { DEMO_PROFILE } from '../utils/demoProfile'
import { useMarket, useMarketSalariesOverview, useVacancyMatches } from '../utils/useMarketData'
import { money } from '../utils/money'
import { ButtonSpinner, SkeletonLines } from '../components/Skeleton'
import { professionPath } from '../data/professionPages'
import styles from './Hero.module.css'

// Professions with enough current vacancies when this list was written; the ranking itself uses whatever the data holds.
const tracks = ['Software Engineer', 'Backend Developer', 'Frontend Developer', 'Full-stack Developer', 'Mobile Developer',
  'QA Engineer', '1C Developer', 'Machine Learning Engineer', 'Data Scientist', 'Data Engineer', 'Data Analyst', 'Business Analyst',
  'Cloud Engineer', 'System Administrator', 'IT Support Specialist', 'Security Engineer', 'Solutions Architect',
  'Product Manager', 'Project Manager', 'UI/UX Designer']
// The preview shows the demo profile against the profession it ranks first.
const PREVIEW_PROFESSION = 'Data Analyst'

export default function Hero({ onStart, onDemo, demoLoading = false, error = '' }) {
  const { t, lang, link } = useApp()
  const text = t.shell.landing
  const market = useMarket('')
  const salaries = useMarketSalariesOverview('KZ')
  const preview = useVacancyMatches(PREVIEW_PROFESSION, DEMO_PROFILE.skills)
  const demoButton = <>
    <button className={`${styles.secondaryCta} ${styles.demoCta}`} onClick={onDemo} disabled={demoLoading}
      aria-busy={demoLoading || undefined}
      aria-label={demoLoading ? t.experience.preparingDemo : t.experience.liveDemo}>
      {demoLoading && <ButtonSpinner />}
      <span>{demoLoading ? t.experience.preparingDemo : t.experience.liveDemo}</span>
    </button>
    {error && <div className={styles.demoError}><p role="alert">{error}</p><button className={styles.secondaryCta} onClick={onDemo}>{t.product.retry}</button></div>}
  </>
  useEffect(() => {
    const section = document.getElementById(window.location.hash.slice(1))
    if (!section) return
    const frame = requestAnimationFrame(() => { section.focus({ preventScroll: true }); section.scrollIntoView({ block: 'start' }) })
    return () => cancelAnimationFrame(frame)
  }, [])
  const scrollToSection = event => {
    event.preventDefault()
    const target = document.getElementById(event.currentTarget.hash.slice(1))
    target?.focus({ preventScroll: true })
    target?.scrollIntoView({ block: 'start' })
  }

  const data = market.status === 'done' ? market.data : null
  const snapshot = data?.snapshot
  const count = value => formatCount(value, lang)
  const latestEverywhere = data?.everywhere?.length ? data.everywhere[data.everywhere.length - 1] : null
  const russiaCount = latestEverywhere?.russia > 0 ? count(latestEverywhere.russia) : ''
  const previewOpen = data?.professions?.find(row => row.profession === PREVIEW_PROFESSION)?.open ?? preview?.data?.total ?? null

  const openByProfession = new Map((data?.professions || []).map(row => [row.profession, row.open]))
  const salaryCurrency = salaries.status === 'done' ? salaries.data?.currency : null
  const salaryByProfession = new Map((salaries.status === 'done' ? salaries.data?.professions || [] : [])
    .map(row => [row.profession, row.salary]))
  const orderedTracks = data?.professions?.length
    ? [...tracks].sort((a, b) => (openByProfession.get(b) ?? -1) - (openByProfession.get(a) ?? -1))
    : tracks

  const links = [
    [t.shell.nav.market, [['/market', t.shell.marketOverview], ['/salaries', t.shell.salariesPage.nav], ['/cities', t.shell.cityPage.breadcrumb],
      ['/skills', t.shell.skillPage.breadcrumb], ['/juniors', t.shell.juniorsPage.nav], ['/market?country=ru', text.russiaLink(russiaCount)]]],
    [t.product.footerProduct, [['/learn', t.learn.title], ['/learn/python', t.learn.python.title], ['/tools', t.shell.toolsPage.nav]]],
  ]

  return <>
    <span className="visuallyHidden" role="status">{demoLoading ? t.experience.preparingDemo : ''}</span>
    <div className={styles.landing} aria-busy={demoLoading}>
    <section className={`${styles.container} ${styles.hero}`}>
      <div>
        <h1 className={styles.title}>{t.hero.title}</h1>
        <p className={styles.subtitle}>{snapshot ? text.subtitle(count(snapshot.open)) : text.subtitleFallback}</p>
        <div className={styles.ctaGroup}>
          <button className={styles.cta} onClick={onStart}>{t.review.start}</button>
          {demoButton}
        </div>
        <p className={styles.ctaNote}>{text.ctaNote} · <a href="#methodology" onClick={scrollToSection}>{t.hero.methodology}</a></p>
      </div>
      <aside className={styles.preview} id="interactive-preview" aria-label={text.previewTitle}>
        <p className={styles.previewHead}><strong>{t.professions[PREVIEW_PROFESSION]}</strong>
          {previewOpen != null ? <span>{count(previewOpen)} {t.shell.openVacancies(previewOpen)}</span>
            : market.status === 'loading' && <span className={styles.awaited} aria-hidden="true">000 {t.shell.openVacancies(0)}</span>}</p>
        <p className={styles.previewSkills}>{text.previewProfile}: {DEMO_PROFILE.skills.join(', ')}</p>
        <SkillDemand matches={preview} visible={5} compact />
      </aside>
    </section>

    <section className={`${styles.container} ${styles.marketFirst}`} id="market" aria-labelledby="market-title">
      <header className={styles.sectionHeader}><h2 id="market-title">{text.marketTitle}</h2><p>{text.marketIntro}</p></header>
      {(snapshot || market.status === 'loading') && <dl className={styles.marketStats}>
        <div><dt>{text.openForKz}</dt><dd>{snapshot ? count(snapshot.open) : '—'}</dd></div>
        <div><dt>{t.shell.marketPage.country}</dt><dd>{snapshot ? count(snapshot.country) : '—'}</dd></div>
        <div><dt>{t.shell.marketPage.remote}</dt><dd>{snapshot ? count(snapshot.remote) : '—'}</dd></div>
      </dl>}
      <div className={styles.marketChart} aria-busy={market.status === 'loading' || undefined}>{market.status === 'loading'
        ? <SkeletonLines lines={4} label={t.shell.loading} />
        : <MarketChart series={data?.series} title={t.shell.chartTitle} countedSince={data?.counted_since} comparedFrom={data?.compared_from} notes={data?.notes} failed={market.status === 'error' ? market.retry : null} />}</div>
      <dl className={styles.marketLinks}>{links.map(([label, items]) => <div key={label}><dt>{label}</dt>
        {items.map(([path, name]) => <dd key={path}><a className={styles.textLink} href={link(path)}>{name}</a></dd>)}</div>)}</dl>
    </section>

    <section className={`${styles.container} ${styles.section}`} id="how-it-works">
      <header className={styles.sectionHeader}><h2>{t.review.howTitle}</h2><p>{t.review.howIntro}</p></header>
      <ol className={styles.flow}>{t.review.steps.map(([title, body]) => <li key={title}><h3>{title}</h3><p>{body}</p></li>)}</ol>
    </section>

    <section className={`${styles.container} ${styles.section}`} id="career-tracks" tabIndex={-1}>
      <header className={styles.sectionHeader}><h2>{t.hero.tracksTitle}</h2><p>{t.review.tracksNote}</p></header>
      <div className={styles.trackGrid}>{orderedTracks.map(track => {
        const open = openByProfession.get(track)
        const salary = salaryByProfession.get(track)
        const showSalary = salary && salary.count >= FEW_SALARIES && salaryCurrency
        return <article key={track} className={styles.trackRow}>
          <h3><a className={styles.trackLink} href={link(professionPath(track))}>{t.professions[track]}</a></h3>
          <p className={styles.trackMeta}>
            <span>{open != null ? count(open) : '—'}</span>
            {showSalary && <span className={styles.trackSalary}>{money(salary.median, salaryCurrency, lang)}</span>}
          </p>
        </article>
      })}</div>
      {data?.updated && <p className={styles.note}>{text.tracksDate(formatDay(String(data.updated).slice(0, 10), lang))}</p>}
    </section>

    <section className={`${styles.container} ${styles.section}`} id="methodology" tabIndex={-1}>
      <header className={styles.sectionHeader}><h2>{t.review.dataTitle}</h2><p>{t.review.sourceNote}</p></header>
      <div className={styles.columns}>
        {t.review.signals.map(([title, body]) => <article key={title} data-signal><h3>{title}</h3><p>{body}</p></article>)}
        <article><h3>{t.review.jobsTitle}</h3><p>{t.review.jobsText}</p><a className={styles.textLink} href="https://freehire.me" target="_blank" rel="noopener noreferrer">freehire.me ↗</a></article>
        <article><h3>{t.hero.privacyTitle}</h3><p>{t.hero.privacyText}</p><a className={styles.textLink} href={link('/privacy')}>{t.beta.fullPrivacy}</a></article>
        <article><h3>{t.hero.noAiKey}</h3><p>{t.experience.byokText}</p></article>
      </div>
      <p className={styles.note}>{t.review.inspectNote}</p>
      <p className={styles.sources}>{text.sources}</p>
    </section>

    <section className={`${styles.container} ${styles.closing}`}>
      <h2>{t.review.ctaTitle}</h2><p>{t.review.ctaText}</p>
      <div className={styles.ctaGroup}>
        <button className={styles.cta} onClick={onStart}>{t.review.start}</button>
      </div>
      <p className={styles.ctaNote}>{text.ctaNote}</p>
    </section>
  </div></>
}
