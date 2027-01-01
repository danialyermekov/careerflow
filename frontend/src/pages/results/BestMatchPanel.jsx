import { useEffect, useRef, useState } from 'react'
import { useApp } from '../../context/AppContext'
import { formatMatchScore, formatNumber } from '../../utils/scoring'
import MarketChart, { formatDay } from '../../components/MarketChart'
import { SkeletonLines, SkeletonPill } from '../../components/Skeleton'
import SkillDemand from '../../components/SkillDemand'
import { skillLabel } from '../../data/skillLabels'
import { useMarketSalaries } from '../../utils/useMarketData'
import { money } from '../../utils/money'
import { FEW_SALARIES } from '../../components/SalaryBand'
import styles from './Overview.module.css'
import { placeLabels, sourceName } from '../../data/marketText'

const SENIORITY = ['junior', 'middle', 'senior', 'lead', 'unknown']

// For a result whose gaps are unknown. With a plan that has no open step nothing is named: the skills it leaves out (C++ beside
// Python) are not a next step.
function nextStep(matches, text, lang, instead = {}) {
  const skills = matches?.data?.market?.skills || []
  const missing = skills.filter(item => !item.known && !instead[item.skill])
  const unlocking = [...missing].sort((a, b) => b.unlocks - a.unlocks)[0]
  if (unlocking?.unlocks > 0) return text.nextUnlock(skillLabel(unlocking.skill, lang), unlocking.unlocks)
  if (missing.length) return text.nextLearn(skillLabel(missing[0].skill, lang))
  return text.nextDone
}

function Breakdown({ breakdown, total, text, lang, country }) {
  if (!breakdown || !total) return null
  const share = count => Math.round(count / total * 100)
  const seniority = SENIORITY.filter(key => breakdown.seniority?.[key])
  const sources = Object.entries(breakdown.sources || {}).sort((a, b) => b[1] - a[1])
  return <section className={`${styles.card} ${styles.breakdownStrip}`} aria-labelledby="breakdown-title">
    <h2 id="breakdown-title">{text.whoIsWanted}</h2>
    <div className={styles.breakdownCols}>
      <div className={styles.breakdownCol}>
        <ul className={styles.bars}>{seniority.map(key => <li key={key} data-unknown={key === 'unknown'}>
          <span>{text.seniority[key]}</span>
          <span className={styles.barTrack} aria-hidden="true"><i style={{ width: `${share(breakdown.seniority[key])}%` }} /></span>
          <span className={styles.num}>{formatNumber(breakdown.seniority[key], lang)}</span>
        </li>)}</ul>
        {breakdown.seniority?.unknown > 0 && <p className={styles.note}>{text.seniorityNote(share(breakdown.seniority.unknown))}</p>}
        {seniority.length > 0 && <p className={styles.note}>{text.seniorityJuniorNote}</p>}
      </div>
      <dl className={styles.pairs}>
        {['country', 'remote'].map(key => <div key={key}><dt>{placeLabels(text, country)[key]}</dt><dd>{formatNumber(breakdown.place?.[key] || 0, lang)}</dd></div>)}
      </dl>
      {!!sources.length && <div className={styles.breakdownSources}>
        <span className={styles.sourcesLabel}>{text.sources}</span>
        <ul>{sources.map(([source, count]) => <li key={source}>
          <span>{sourceName(source, country)}</span>
          <span className={styles.num}>{formatNumber(count, lang)}</span>
        </li>)}</ul>
      </div>}
    </div>
  </section>
}

function CloserCard({ impact, loading, text, lang }) {
  if (!impact && !loading) return null
  const c = text.closer
  const pct = value => `${Math.round(value * 100)}%`
  const rankImproved = impact?.rank_before != null && impact?.rank_after != null && impact.rank_after < impact.rank_before
  const rankChanged = impact?.rank_before != null && impact?.rank_after != null && impact.rank_after !== impact.rank_before
  const keysImproved = impact && impact.key_skills_after > impact.key_skills_before
  const covImproved = impact?.demand_coverage_before != null && impact?.demand_coverage_after != null && impact.demand_coverage_after > impact.demand_coverage_before
  const readyImproved = impact?.ready_vacancies_before != null && impact?.ready_vacancies_after != null && impact.ready_vacancies_after > impact.ready_vacancies_before

  return <section className={styles.card} aria-labelledby="closer-title" aria-busy={loading || undefined} data-closer-card>
    <h2 id="closer-title">{c.title}</h2>
    {!impact && loading ? <p className={styles.note}>{text.loading}</p> : <>
      <dl className={styles.deltaList}>
        {impact.key_skills_total > 0 && <div className={styles.deltaRow}>
          <dt>{c.keySkills}</dt>
          <dd>
            <span>{text.coverageOf(impact.key_skills_before, impact.key_skills_total)}</span>
            <span className={styles.deltaArrow} aria-hidden="true">→</span>
            <span className={keysImproved ? styles.deltaUp : styles.deltaAfter}>{text.coverageOf(impact.key_skills_after, impact.key_skills_total)}</span>
          </dd>
        </div>}
        {impact.demand_coverage_before != null && impact.demand_coverage_after != null && <div className={styles.deltaRow}>
          <dt>{c.demandCoverage}</dt>
          <dd>
            <span>{pct(impact.demand_coverage_before)}</span>
            <span className={styles.deltaArrow} aria-hidden="true">→</span>
            <span className={covImproved ? styles.deltaUp : styles.deltaAfter}>{pct(impact.demand_coverage_after)}</span>
          </dd>
        </div>}
        {impact.ready_vacancies_before != null && impact.ready_vacancies_after != null && <div className={styles.deltaRow}>
          <dt>{c.readyVacancies}</dt>
          <dd>
            <span>{formatNumber(impact.ready_vacancies_before, lang)}</span>
            <span className={styles.deltaArrow} aria-hidden="true">→</span>
            <span className={readyImproved ? styles.deltaUp : styles.deltaAfter}>{formatNumber(impact.ready_vacancies_after, lang)}</span>
          </dd>
        </div>}
        {impact.rank_before != null && impact.rank_after != null && impact.total_professions > 1 && <div className={styles.deltaRow}>
          <dt>{c.rank(impact.total_professions)}</dt>
          <dd className={rankImproved ? styles.deltaUp : styles.deltaAfter}>
            {rankChanged ? c.rankChange(impact.rank_before, impact.rank_after) : c.rankSame(impact.rank_after)}
          </dd>
        </div>}
      </dl>
      <p className={styles.note}>{c.note}</p>
    </>}
  </section>
}

function PreviousVisitCard({ previousVisit, text, lang }) {
  if (!previousVisit) return null
  // Rows that did not change are left out, and so is the card when nothing changed.
  const hasSkills = previousVisit.knownBefore != null && previousVisit.totalBefore != null && previousVisit.knownNow != null && previousVisit.totalNow != null
    && (previousVisit.knownBefore !== previousVisit.knownNow || previousVisit.totalBefore !== previousVisit.totalNow)
  const hasVacancies = previousVisit.vacanciesBefore != null && previousVisit.vacanciesNow != null
    && previousVisit.vacanciesBefore !== previousVisit.vacanciesNow
  if (!hasSkills && !hasVacancies) return null
  const day = String(previousVisit.date || '').slice(0, 10)
  const sameYear = day.slice(0, 4) === String(new Date().getFullYear())
  const dateLabel = formatDay(day, lang, sameYear ? undefined : { day: 'numeric', month: 'long', year: 'numeric' })
  const pv = text.previousVisit
  const skillsUp = hasSkills && previousVisit.knownNow > previousVisit.knownBefore
  const vacanciesUp = hasVacancies && previousVisit.vacanciesNow > previousVisit.vacanciesBefore

  return <section className={styles.card} aria-labelledby="previous-visit-title" data-previous-visit>
    <h2 id="previous-visit-title">{pv.title(dateLabel)}</h2>
    <dl className={styles.deltaList}>
      {hasSkills && <div className={styles.deltaRow}>
        <dt>{pv.keySkills}</dt>
        <dd>
          <span>{text.coverageOf(previousVisit.knownBefore, previousVisit.totalBefore)}</span>
          <span className={styles.deltaArrow} aria-hidden="true">→</span>
          <span className={skillsUp ? styles.deltaUp : styles.deltaAfter}>{text.coverageOf(previousVisit.knownNow, previousVisit.totalNow)}</span>
        </dd>
      </div>}
      {hasVacancies && <div className={styles.deltaRow}>
        <dt>{pv.vacancies}</dt>
        <dd>
          <span>{formatNumber(previousVisit.vacanciesBefore, lang)}</span>
          <span className={styles.deltaArrow} aria-hidden="true">→</span>
          <span className={vacanciesUp ? styles.deltaUp : styles.deltaAfter}>{formatNumber(previousVisit.vacanciesNow, lang)}</span>
        </dd>
      </div>}
    </dl>
  </section>
}

export default function BestMatchPanel({ profession, rank, total, isTop, byDemand = false, name, t, scoring, vacancies, matches, market,
  missingSkills, alternatives, ranks, profLabel, onSelect, onRoadmap, onCompare, onVacancies, incompleteProfile, targetNotice = null, headingRef, planNext, planNextPending = false,
  progressImpact, hasMarkedSkills = false, previousVisit = null, country = 'KZ' }) {
  const { lang, link } = useApp()
  const text = t.shell
  const [formulaOpen, setFormulaOpen] = useState(false)
  const formulaBtnRef = useRef(null)
  const formulaDialogRef = useRef(null)
  const formulaCloseRef = useRef(null)
  const closeFormula = () => {
    setFormulaOpen(false)
    formulaBtnRef.current?.focus()
  }
  useEffect(() => {
    if (!formulaOpen) return undefined
    const dialog = formulaDialogRef.current
    if (dialog) {
      if (typeof dialog.showModal === 'function') {
        if (!dialog.open) dialog.showModal()
      } else {
        dialog.setAttribute('open', '')
      }
    }
    formulaCloseRef.current?.focus()
    const onKey = event => {
      if (event.key === 'Escape' && typeof dialog?.showModal !== 'function') {
        event.preventDefault()
        setFormulaOpen(false)
        formulaBtnRef.current?.focus()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
      if (dialog) {
        if (typeof dialog.close === 'function' && dialog.open) dialog.close()
        else dialog.removeAttribute('open')
      }
    }
  }, [formulaOpen])

  const coverage = profession.skillCoverage
  // The median in the money of the market; the profession's page has the other currencies.
  const salaries = useMarketSalaries(profession.name, country)
  const salary = salaries.data?.groups.find(group => group.currency === (country === 'RU' ? 'RUB' : 'KZT'))
  const known = coverage?.known.length ?? 0
  // With nothing left to learn the plan is empty, so the main button leads to the vacancies.
  const nothingToLearn = !planNext && missingSkills != null
  const series = market?.data?.series || []
  // Vacancies missing at most one of the user's skills, as the plan counts them. Without skills there is nothing to count.
  const ready = matches?.status === 'done' && Array.isArray(matches.data?.ready) ? matches.data.ready : null
  const canApply = known > 0 && ready ? ready.length : null
  // Today's count first, the same one the chart beside it ends on; a saved result's own count is from its day.
  // The count saved with the result is of another day: it stands in for the live one only when that did not load.
  const openPending = market?.status === 'loading' || (market?.data?.snapshot?.open == null && matches?.status === 'loading')
  const openCount = market?.data?.snapshot?.open ?? matches?.data?.total ?? profession.vacancy_count ?? null

  return <div className={styles.bestPanel}>
    <header className={styles.head}>
      <p className={styles.bestRank}>{isTop ? (byDemand ? text.demandEyebrow : text.bestEyebrow)(total) : text.selectedEyebrow(rank, total)}</p>
      <h2 className="bestName" ref={headingRef} tabIndex={-1}>{name}</h2>
      <p className={styles.lede}>{canApply != null ? text.canApplyExact(ready.filter(job => !job.missing_skills?.length).length, canApply) : coverage ? text.coverageSentence(known, coverage.total) : text.coverageUnknown}</p>
      {/* Which skills are present or missing is shown once, in the skill demand table below. */}
      {missingSkills == null && <p className={`${styles.note} gapUnavailable`}>{t.review.gapUnavailable}</p>}
    </header>
    {incompleteProfile}
    {targetNotice}

    <section className={`${styles.card} ${styles.stats}`} aria-label={text.keySkills}>
      {canApply != null && <div className={styles.stat} data-main="true">
        <strong>{formatNumber(canApply, lang)}</strong>
        <span>{text.canApply(canApply)}</span>
      </div>}
      <div className={styles.stat} data-main={canApply == null || undefined}>
        <strong>{coverage ? text.coverageOf(known, coverage.total) : '—'}</strong>
        <span>{text.keySkills}</span>
      </div>
      <div className={styles.stat}>
        <strong>{openPending ? <SkeletonPill label={text.loading} /> : openCount != null ? formatNumber(openCount, lang) : '—'}</strong>
        <span>{text.openVacancies(openCount ?? 0)}</span>
      </div>
      {salary && <div className={styles.stat} data-salary title={text.scoring?.salaryMixNote}>
        <strong>{money(salary.median, salary.currency, lang)}</strong>
        <span>{text.medianSalary(salary.count, salary.count < FEW_SALARIES)}</span>
      </div>}
      <div className={styles.stat} data-rank-index>
        <div className={styles.rankValueRow}>
          {/* The index is a comparison with the other professions, so the place is what it says; the number is in the dialog. */}
          <strong>{rank ?? '—'}</strong>
          <button ref={formulaBtnRef} type="button" className={styles.formulaTrigger} aria-haspopup="dialog" aria-expanded={formulaOpen}
            onClick={() => setFormulaOpen(true)}>{text.howCalculated}</button>
        </div>
        <span>{text.rankPlace(total)}</span>
      </div>
      <div className={styles.chartCell}>
        <MarketChart series={series} title={text.chartTitle} countedSince={market?.data?.counted_since} comparedFrom={market?.data?.compared_from} notes={market?.data?.notes} country={country} failed={market?.status === 'error' ? market.retry : null} />
        <a className={styles.inlineLink} href={link(`/market?profession=${encodeURIComponent(profession.name)}${country === 'RU' ? '&country=ru' : ''}`)}>{text.marketFor(name)}</a>
      </div>
    </section>

    {formulaOpen && <dialog ref={formulaDialogRef} className={styles.formulaDialog} aria-labelledby="formula-dialog-title"
      onCancel={event => { event.preventDefault(); closeFormula() }}
      onClick={event => { if (event.target === event.currentTarget) closeFormula() }}>
      <div className={styles.formulaDialogInner}>
        <header className={styles.formulaDialogHead}>
          <h3 id="formula-dialog-title">{text.howCalculated}</h3>
          <button ref={formulaCloseRef} type="button" className={styles.formulaClose} onClick={closeFormula} aria-label={t.results.close}>×</button>
        </header>
        <p className={styles.formulaIndex}>{text.rankIndex}: <strong>{formatMatchScore(profession.final_score, lang)}</strong></p>
        <p className={styles.note}>{text.rankIndexNote}</p>
        {scoring}
        {text.scoring?.salaryMixNote && <p className={styles.note}>{text.scoring.salaryMixNote}</p>}
      </div>
    </dialog>}

    <div className={styles.grid}>
      <div className={styles.mainColumn}>
        <SkillDemand matches={matches} country={country} instead={coverage?.instead} />
      </div>
      <aside className={styles.sideColumn} aria-label={text.nextStep}>
        <section className={styles.card} aria-labelledby="next-step-title">
          <h2 id="next-step-title">{text.nextStep}</h2>
          {planNextPending && missingSkills?.length > 0 ? <SkeletonLines lines={2} label={text.loading} /> : planNext ? <div className={styles.nextText}>
            <p><strong>{planNext.skill}</strong>{planNext.meta && <> · {planNext.meta}</>}</p>
            {planNext.course && <p className={styles.note}>{planNext.course.title} · {planNext.course.platform}</p>}
          </div> : <p className={styles.nextText}>{nothingToLearn ? text.nextDone : nextStep(matches, text, lang, coverage?.instead)}</p>}
          <div className={styles.nextActions}>
            <button type="button" className={styles.primary} onClick={nothingToLearn ? onVacancies : onRoadmap}>{nothingToLearn ? text.seeVacancies : t.results.viewFullRoadmap}</button>
            {missingSkills?.some(item => String(item.skill).toLowerCase() === 'sql') && <a className={styles.inlineLink} href={link('/learn')}>{t.shell.practiceSql} →</a>}
            {missingSkills?.some(item => String(item.skill).toLowerCase() === 'python') && <a className={styles.inlineLink} href={link('/learn/python')}>{t.shell.practicePython} →</a>}
          </div>
        </section>
        {hasMarkedSkills && <CloserCard impact={progressImpact?.data} loading={progressImpact?.loading} text={text} lang={lang} />}
        <PreviousVisitCard previousVisit={previousVisit} text={text} lang={lang} />
        {!!alternatives.length && <section className={styles.card} aria-label={t.review.alternatives}>
          <header className={styles.cardHead}><h2>{text.otherProfessions}</h2>
            <button type="button" className={styles.inlineLink} onClick={onCompare}>{text.compareAll}</button></header>
          <ul className={styles.alternativeGrid}>{alternatives.map(p => <li key={p.name}>
            <button type="button" onClick={() => onSelect(p.name)}>
              <span className={styles.alternativeName}><span className={styles.alternativeRank}>#{ranks[p.name]}</span>{profLabel(p.name)}</span>
              <span className={styles.num}>{[p.skillCoverage && text.coverageOf(p.skillCoverage.known.length, p.skillCoverage.total),
                p.vacancy_count != null && text.vacanciesCount(p.vacancy_count, formatNumber(p.vacancy_count, lang))].filter(Boolean).join(' · ')}</span>
            </button>
          </li>)}</ul>
        </section>}
      </aside>
    </div>
    <Breakdown breakdown={matches?.data?.breakdown} total={matches?.data?.total} text={text} lang={lang} country={country} />
    {vacancies}
  </div>
}
