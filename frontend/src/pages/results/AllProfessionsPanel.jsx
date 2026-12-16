import { useApp } from '../../context/AppContext'
import styles from '../Results.module.css'
import { formatMatchScore, formatNumber } from '../../utils/scoring'

export default function AllProfessionsPanel({ professions, selected, ranks, topName, profLabel, t,
  sortOptions, sortBy, onSort, onSelect, onOpenDetails, marketTrackCount, formatSkill = skill => skill }) {
  const { lang } = useApp()
  const criterion = { skill: 'skill_match', profile: 'profile_match', trend: 'trend_score', market: 'market_share' }[sortBy]
  const sortLabel = sortOptions.find(option => option.key === sortBy)?.label
  const secondary = profession => {
    // The row already shows "3 of 8"; name the first missing skills instead of repeating the count.
    if (!criterion) {
      const missing = profession.skillCoverage?.missing
      if (!missing) return t.review.gapUnavailable
      return missing.length ? `${t.review.skillGaps}: ${missing.slice(0, 3).map(item => formatSkill(item.skill)).join(', ')}${missing.length > 3 ? '…' : ''}`
        : t.review.gapEmpty
    }
    const signal = profession.breakdown.find(item => item.key === criterion)
    if (!signal.available) return `${sortLabel}: —`
    return sortBy === 'market' ? `${t.review.demandShare}: ${t.review.marketPercentage(signal.raw)}`
      : `${sortLabel} · ${t.review.index}: ${formatNumber(signal.value * 100, lang, { minimumFractionDigits: 1, maximumFractionDigits: 1 })} / 100`
  }
  return <section className={styles.allPanel} aria-label={t.results.tabs.all}>
    <header className={styles.careerHeading}>
      <h2>{t.review.rankingTitle}</h2><p>{t.review.rankingIntro}</p>
    </header>
    <div className={styles.careerToolbar}>
      <div className={styles.careerSort} role="group" aria-label={t.results.sortBy}>
        <span>{t.results.sortBy}</span>
        {sortOptions.map(({ key, label }) => <button key={key} type="button" data-sort={key}
          aria-pressed={sortBy === key} onClick={() => onSort(key)}>{label}</button>)}
      </div>
      {sortBy !== 'score' && <span>{t.review.rankNote}</span>}
    </div>
    {sortBy === 'market' && <p className={styles.marketQualifier}>{t.review.marketScope(marketTrackCount)}</p>}
    {!professions.length ? <p className={styles.methodNote}>{t.review.rankingEmpty}</p> :
      <ol className={styles.careerRanking} aria-label={t.review.rankingTitle}>
        {professions.map(profession => <li key={profession.name} className={`${styles.careerRow} ${selected?.name === profession.name ? styles.careerRowSelected : ''}`}>
          <button type="button" className={styles.careerSelect} data-profession={profession.name}
            aria-pressed={selected?.name === profession.name} onClick={() => onSelect(profession.name)}>
            <span className={styles.careerRowHeading}>
              <span className={styles.careerRank} aria-label={`${t.results.overallRank} ${ranks[profession.name]}`}>#{ranks[profession.name]}</span>
              <span className={styles.careerName}>{profLabel(profession.name)} {profession.name === topName && <span className={styles.careerTopBadge}>{t.results.bestMatch}</span>}</span>
              <span className={styles.careerKeySkills}>
                <strong>{profession.skillCoverage ? t.shell.coverageOf(profession.skillCoverage.known.length, profession.skillCoverage.total) : '—'}</strong>
                <small>{t.shell.keySkills}</small>
              </span>
              <span className={styles.careerScore}>
                <strong>{profession.final_score == null ? '—' : formatMatchScore(profession.final_score, lang)}</strong>
                <small>{t.shell.rankIndex}</small>
              </span>
            </span>
            <span className={styles.careerRowMeta}>{secondary(profession)}</span>
          </button>
          {selected?.name === profession.name && <button type="button" className={styles.careerOpen} onClick={onOpenDetails}><span aria-hidden="true">✓ </span>{t.review.openCareer(profLabel(profession.name))}</button>}
        </li>)}
      </ol>}
  </section>
}
