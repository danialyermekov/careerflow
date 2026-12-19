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
  // Both markets together: open vacancies of each day in Kazakhstan, in Russia and remote.
  const everywhere = data?.everywhere?.length
    ? data.everywhere.map(point => ({ ...point, open: point.kazakhstan + point.russia + point.remote })) : null
  const latest = everywhere?.[everywhere.length - 1]
  const places = t.shell.chartPlaces
  const parts = ['kazakhstan', 'russia', 'remote'].map(key => ({ key, label: places[key] }))
  const firstRussia = everywhere?.findIndex(point => point.russia > 0) ?? -1
  const placeNotes = everywhere && [...(data.notes || []).filter(note => note.kind === 'source'),
    ...(firstRussia > 0 ? [{ day: everywhere[firstRussia].day, kind: 'russia', source: null }] : [])]
  const rebuiltUntil = everywhere?.find(point => !point.reconstructed)
  const previewOpen = data?.professions?.find(row => row.profession === PREVIEW_PROFESSION)?.open ?? preview?.data?.total ?? null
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

    <section className={`${styles.container} ${styles.marketFirst}`} id="market" aria-labelledby="market-title">
      <header className={styles.sectionHeader}><h2 id="market-title">{text.marketTitle}</h2><p>{text.marketIntro}</p></header>
      {latest ? <dl className={styles.marketStats}>
        <div><dt>{t.shell.marketPage.open}</dt><dd>{count(latest.open)}</dd></div>
        {parts.map(part => <div key={part.key}><dt>{part.label}</dt><dd>{count(latest[part.key])}</dd></div>)}
      </dl> : snapshot && <dl className={styles.marketStats}>
        <div><dt>{t.shell.marketPage.open}</dt><dd>{count(snapshot.open)}</dd></div>
        <div><dt>{t.shell.marketPage.country}</dt><dd>{count(snapshot.country)}</dd></div>
        <div><dt>{t.shell.marketPage.remote}</dt><dd>{count(snapshot.remote)}</dd></div>
        <div><dt>{text.professions}</dt><dd>{count(professionCount)}</dd></div>
      </dl>}
      <div className={styles.marketChart}>{everywhere
        ? <MarketChart series={everywhere} parts={parts} title={t.shell.chartPlacesTitle} countedSince={everywhere[0].day} notes={placeNotes}
          detail={everywhere[0].reconstructed && rebuiltUntil
            ? t.shell.chartPlacesDetail(formatDay(rebuiltUntil.day, lang, { day: 'numeric', month: 'short' })) : ''} />
        : <MarketChart series={data?.series} title={t.shell.chartTitle} countedSince={data?.counted_since} notes={data?.notes} />}</div>
      <p className={styles.marketLinks}><a className={styles.textLink} href="/market">{text.marketLink} →</a>
        <a className={styles.textLink} href="/juniors">{t.shell.juniorsPage.title} →</a>
        <a className={styles.textLink} href="/learn">{t.learn.title} →</a>
        <a className={styles.textLink} href="/learn/python">{t.learn.python.title} →</a></p>
    </section>

    <section className={`${styles.container} ${styles.section} ${styles.previewSection}`} id="interactive-preview" aria-labelledby="preview-title">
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
            {previewOpen != null && <strong>{count(previewOpen)} <small>{t.shell.openVacancies}</small></strong>}
          </div>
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
