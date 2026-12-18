import { useEffect } from 'react'
import { useApp } from '../context/AppContext'
import MarketChart, { formatCount, formatDay } from '../components/MarketChart'
import SkillDemand from '../components/SkillDemand'
import { DEMO_PROFILE } from '../utils/demoProfile'
import { useMarket, useVacancyMatches } from '../utils/useMarketData'
import { ButtonSpinner } from '../components/Skeleton'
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
  const { t, lang } = useApp()
  const text = t.shell.landing
  const market = useMarket('')
  const previewMarket = useMarket(PREVIEW_PROFESSION)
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
  // The chart below starts at the first day of the series, so the line above it names that day too.
  const first = data?.series?.[0]?.day || data?.counted_since
  const since = first ? formatDay(first, lang) : null
  const previewData = previewMarket.status === 'done' ? previewMarket.data : null
  const professionCount = data?.professions?.length || tracks.length

  return <>
    <span className="visuallyHidden" role="status">{demoLoading ? t.experience.preparingDemo : ''}</span>
    <div className={styles.landing} aria-busy={demoLoading}>
    <section className={`${styles.container} ${styles.hero}`}>
      <h1 className={styles.title}>{t.hero.titleStart}<span>{t.hero.titleEnd}</span></h1>
      <p className={styles.subtitle}>{snapshot ? text.subtitle(count(snapshot.open), count(snapshot.country), count(snapshot.remote)) : text.subtitleFallback}</p>
      <div className={styles.ctaGroup}>
        <button className={styles.cta} onClick={onStart}>{t.review.start}</button>
        {demoButton}
      </div>
      <p className={styles.ctaNote}>{text.ctaNote} · <a href="#methodology" onClick={scrollToSection}>{t.hero.methodology}</a></p>
    </section>

    <section className={`${styles.container} ${styles.marketStrip}`} aria-label={text.marketTitle}>
      <div className={styles.marketStripHead}>
        <span className={styles.label}>{text.marketTitle}{since ? ` · ${t.shell.chartSince(since)}` : ''}</span>
        <div className={styles.marketStripLinks}>
          <a className={styles.textLink} href="/market">{text.marketLink} →</a>
          <a className={styles.textLink} href="/juniors">{t.shell.juniorsPage.title} →</a>
        </div>
      </div>
      {snapshot && <dl className={styles.marketStats}>
        <div><dt>{t.shell.marketPage.open}</dt><dd>{count(snapshot.open)}</dd></div>
        <div><dt>{t.shell.marketPage.country}</dt><dd>{count(snapshot.country)}</dd></div>
        <div><dt>{t.shell.marketPage.remote}</dt><dd>{count(snapshot.remote)}</dd></div>
        <div><dt>{text.professions}</dt><dd>{count(professionCount)}</dd></div>
      </dl>}
    </section>

    <section className={`${styles.container} ${styles.previewSection}`} id="interactive-preview" aria-labelledby="preview-title">
      <header className={styles.sectionHeader}><h2 id="preview-title">{text.previewTitle}</h2><p>{text.previewIntro}</p></header>
      <div className={styles.preview}>
        <aside className={styles.previewSide}>
          <span className={styles.label}>{text.previewProfile}</span>
          <ul className={styles.chips}>{DEMO_PROFILE.skills.map(skill => <li key={skill}>{skill}</li>)}</ul>
          <p className={styles.note}>{text.previewNote}</p>
        </aside>
        <div className={styles.previewMain}>
          <div className={styles.previewHead}>
            <span className={styles.label}>{t.professions[PREVIEW_PROFESSION]}</span>
            {previewData && <strong>{count(previewData.snapshot.open)} <small>{t.shell.openVacancies}</small></strong>}
          </div>
          <MarketChart series={previewData?.series} title={t.shell.chartTitle} countedSince={previewData?.counted_since} />
          <SkillDemand matches={preview} />
        </div>
      </div>
      <p className={styles.sources}>{text.sources}</p>
    </section>

    <section className={`${styles.container} ${styles.section}`} id="how-it-works">
      <header className={styles.sectionHeader}><h2>{t.review.howTitle}</h2><p>{t.review.howIntro}</p></header>
      <ol className={styles.flow}>{t.review.steps.map(([title, body], index) => <li key={title}>
        <span className={styles.stepNumber}>{String(index + 1).padStart(2, '0')}</span><h3>{title}</h3><p>{body}</p>
      </li>)}</ol>
    </section>

    <section className={`${styles.container} ${styles.section}`} id="market">
      <header className={styles.sectionHeader}><h2>{text.marketTitle}</h2><p>{text.marketIntro}</p></header>
      <div className={styles.marketChart}><MarketChart series={data?.series} title={t.shell.chartTitle} countedSince={data?.counted_since} /></div>
      <p className={styles.marketLinks}><a className={styles.textLink} href="/market">{text.marketLink} →</a>
        <a className={styles.textLink} href="/juniors">{t.shell.juniorsPage.title} →</a>
        <a className={styles.textLink} href="/learn">{t.learn.title} →</a>
        <a className={styles.textLink} href="/learn/python">{t.learn.python.title} →</a></p>
    </section>

    <section className={`${styles.container} ${styles.section}`} id="scoring-engine">
      <header className={styles.sectionHeader}><h2>{t.review.inspectTitle}</h2><p>{t.review.inspectIntro}</p></header>
      <div className={styles.columns}>{t.review.signals.map(([title, body], index) => <article key={title}>
        <span className={styles.stepNumber}>0{index + 1}</span><h3>{title}</h3><p>{body}</p>
      </article>)}</div>
      <p className={styles.note}>{t.review.inspectNote}</p>
    </section>

    <section className={`${styles.container} ${styles.section}`} id="career-tracks" tabIndex={-1}>
      <header className={styles.sectionHeader}><h2>{t.hero.tracksTitle}</h2><p>{t.review.tracksNote}</p></header>
      <div className={styles.trackGrid}>{tracks.map(track => <article key={track}>
        <h3><a className={styles.trackLink} href={professionPath(track)}>{t.professions[track]}</a></h3>
        <p>{t.hero.professionDescriptions[track]}</p>
      </article>)}</div>
    </section>

    <section className={`${styles.container} ${styles.section}`} id="methodology" tabIndex={-1}>
      <header className={styles.sectionHeader}><h2>{t.review.dataTitle}</h2><p>{t.review.sourceNote}</p></header>
      <div className={styles.columns}>
        <article><h3>{t.review.jobsTitle}</h3><p>{t.review.jobsText}</p><a className={styles.textLink} href="https://freehire.me" target="_blank" rel="noopener noreferrer">freehire.me ↗</a></article>
        <article><h3>{t.hero.privacyTitle}</h3><p>{t.hero.privacyText}</p><a className={styles.textLink} href="/privacy">{t.beta.fullPrivacy}</a></article>
        <article><h3>{t.hero.noAiKey}</h3><p>{t.experience.byokText}</p></article>
      </div>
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
