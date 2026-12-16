import { useRef } from 'react'
import { useApp } from '../../context/AppContext'
import { formatMatchScore, formatNumber } from '../../utils/scoring'
import MarketChart, { formatDay } from '../../components/MarketChart'
import SkillDemand from '../../components/SkillDemand'
import { skillLabel } from '../../components/VacancyMatches'
import styles from './Overview.module.css'

const SENIORITY = ['junior', 'middle', 'senior', 'lead', 'unknown']
const SOURCE_NAMES = { himalayas: 'Himalayas', remoteok: 'Remote OK', freehire: 'freehire.me' }

function nextStep(matches, missingSkills, text, formatSkill) {
  const skills = matches?.data?.market?.skills || []
  const missing = skills.filter(item => !item.known)
  const unlocking = [...missing].sort((a, b) => b.unlocks - a.unlocks)[0]
  if (unlocking?.unlocks > 0) return text.nextUnlock(skillLabel(unlocking.skill), unlocking.unlocks)
  if (missing.length) return text.nextLearn(skillLabel(missing[0].skill))
  if (missingSkills?.length) return text.nextLearn(formatSkill(missingSkills[0].skill))
  return text.nextDone
}

function Breakdown({ breakdown, total, text, lang }) {
  if (!breakdown || !total) return null
  const share = count => Math.round(count / total * 100)
  const seniority = SENIORITY.filter(key => breakdown.seniority?.[key])
  return <section className={styles.card} aria-labelledby="breakdown-title">
    <h2 id="breakdown-title">{text.whoIsWanted}</h2>
    <ul className={styles.bars}>{seniority.map(key => <li key={key} data-unknown={key === 'unknown'}>
      <span>{text.seniority[key]}</span>
      <span className={styles.barTrack} aria-hidden="true"><i style={{ width: `${share(breakdown.seniority[key])}%` }} /></span>
      <span className={styles.num}>{formatNumber(breakdown.seniority[key], lang)}</span>
    </li>)}</ul>
    {breakdown.seniority?.unknown > 0 && <p className={styles.note}>{text.seniorityNote(share(breakdown.seniority.unknown))}</p>}
    <dl className={styles.pairs}>
      {['country', 'remote'].map(key => <div key={key}><dt>{text.place[key]}</dt><dd>{formatNumber(breakdown.place?.[key] || 0, lang)}</dd></div>)}
    </dl>
    {!!Object.keys(breakdown.sources || {}).length && <p className={styles.note}>{text.sources}: {Object.entries(breakdown.sources)
      .sort((a, b) => b[1] - a[1]).map(([source, count]) => `${SOURCE_NAMES[source] || source} ${formatNumber(count, lang)}`).join(' · ')}</p>}
  </section>
}

export default function BestMatchPanel({ profession, rank, total, isTop, name, t, scoring, vacancies, matches, market,
  missingSkills, formatSkill = skill => skill, alternatives, ranks, profLabel, onSelect, onRoadmap, onCompare, incompleteProfile, headingRef }) {
  const { lang } = useApp()
  const text = t.shell
  const formula = useRef(null)
  const coverage = profession.skillCoverage
  const known = coverage?.known.length ?? 0
  const percent = coverage?.total ? Math.round(known / coverage.total * 100) : null
  const series = market?.data?.series || []
  const counted = series.filter(point => !point.reconstructed)
  const openCount = profession.vacancy_count ?? matches?.data?.total ?? null
  const showFormula = () => {
    formula.current.open = true
    formula.current.scrollIntoView({ behavior: 'smooth', block: 'start' })
    formula.current.querySelector('summary')?.focus({ preventScroll: true })
  }

  return <div className={styles.bestPanel}>
    <header className={styles.head}>
      <p className={styles.bestRank}>{isTop ? text.bestEyebrow(total) : text.selectedEyebrow(rank, total)}</p>
      <h2 className="bestName" ref={headingRef} tabIndex={-1}>{name}</h2>
      <p className={styles.lede}>{coverage ? text.coverageSentence(known, coverage.total) : text.coverageUnknown}</p>
      <details className={styles.gapAssessment} aria-label={t.review.skillGaps}>
        <summary>{t.review.skillGapsToggle}</summary>
        {missingSkills == null ? <p className={styles.note}>{t.review.gapUnavailable}</p> : <div className={styles.skillGroups}>
          <div><h3>{t.review.knownSkills}</h3>
            {coverage?.known.length ? <div className={styles.gapChips}>{coverage.known.map(({ cat, skill }) => <span key={`${cat}-${skill}`}>{formatSkill(skill)}</span>)}</div> : <p className={styles.note}>{t.review.noSkills}</p>}</div>
          <div><h3>{t.review.missingSkills}</h3>
            {missingSkills.length ? <div className={styles.gapChips}>{missingSkills.map(({ cat, skill }) => <span key={`${cat}-${skill}`} data-missing="true">{formatSkill(skill)}</span>)}</div> : <p className={styles.note}>{t.review.gapEmpty}</p>}</div>
        </div>}
        <p className={styles.note}>{t.review.coverageNote}</p>
      </details>
    </header>
    {incompleteProfile}

    <section className={`${styles.card} ${styles.stats}`} aria-label={text.keySkills}>
      <div className={styles.stat} data-main="true">
        <strong>{coverage ? text.coverageOf(known, coverage.total) : '—'}</strong>
        <span>{text.keySkills}{percent != null && ` · ${percent}%`}</span>
      </div>
      <div className={styles.stat}>
        <strong>{openCount != null ? formatNumber(openCount, lang) : '—'}</strong>
        <span>{text.openVacancies}</span>
      </div>
      {market?.data?.counted_since && <div className={styles.stat}>
        <strong>{formatNumber(counted.reduce((sum, point) => sum + point.new, 0), lang)}</strong>
        <span>{text.newSince(formatDay(market.data.counted_since, lang))}</span>
      </div>}
      <div className={styles.stat} data-rank-index>
        <strong className={styles.index}>{formatMatchScore(profession.final_score, lang)}</strong>
        <span>{text.rankIndex} · <button type="button" className={styles.inlineLink} onClick={showFormula}>{text.howCalculated}</button></span>
      </div>
      <div className={styles.chartCell}>
        <MarketChart series={series} title={text.chartTitle} countedSince={market?.data?.counted_since} />
      </div>
    </section>
    <details className={`${styles.card} ${styles.formula}`} ref={formula}>
      <summary>{text.howCalculated}</summary>
      <p className={styles.note}>{text.rankIndexNote}</p>
      {scoring}
    </details>

    <div className={styles.grid}>
      <div className={styles.mainColumn}>
        <SkillDemand matches={matches} />
        {vacancies}
      </div>
      <aside className={styles.sideColumn} aria-label={text.nextStep}>
        <section className={styles.card} aria-labelledby="next-step-title">
          <h2 id="next-step-title">{text.nextStep}</h2>
          <p className={styles.nextText}>{nextStep(matches, missingSkills, text, formatSkill)}</p>
          <div className={styles.nextActions}>
            <button type="button" className={styles.primary} onClick={onRoadmap}>{t.results.viewFullRoadmap}</button>
            {missingSkills?.some(item => String(item.skill).toLowerCase() === 'sql') && <a className={styles.inlineLink} href="/learn">{t.shell.practiceSql} →</a>}
            {missingSkills?.some(item => String(item.skill).toLowerCase() === 'python') && <a className={styles.inlineLink} href="/learn/python">{t.shell.practicePython} →</a>}
          </div>
        </section>
        {!!alternatives.length && <section className={styles.card} aria-label={t.review.alternatives}>
          <header className={styles.cardHead}><h2>{text.otherProfessions}</h2>
            <button type="button" className={styles.inlineLink} onClick={onCompare}>{text.compareAll}</button></header>
          <ul className={styles.alternativeGrid}>{alternatives.map(p => <li key={p.name}>
            <button type="button" onClick={() => onSelect(p.name)}>
              <span className={styles.alternativeName}><span className={styles.alternativeRank}>#{ranks[p.name]}</span>{profLabel(p.name)}</span>
              <span className={styles.num}>{[p.skillCoverage && text.coverageOf(p.skillCoverage.known.length, p.skillCoverage.total),
                p.vacancy_count != null && text.vacanciesCount(p.vacancy_count)].filter(Boolean).join(' · ')}</span>
            </button>
          </li>)}</ul>
        </section>}
        <Breakdown breakdown={matches?.data?.breakdown} total={matches?.data?.total} text={text} lang={lang} />
      </aside>
    </div>
  </div>
}
