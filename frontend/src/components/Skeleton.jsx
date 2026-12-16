import styles from './Skeleton.module.css'

const DEFAULT_WIDTHS = ['72%', '94%', '56%', '84%', '64%', '88%']

export function SkeletonLines({ lines = 3, widths = DEFAULT_WIDTHS, label, className = '' }) {
  return (
    <div className={`${styles.stack} ${className}`.trim()} role="status" aria-busy="true">
      {label && <span className="visuallyHidden">{label}</span>}
      <div className={styles.lines} aria-hidden="true">
        {Array.from({ length: lines }, (_, index) => (
          <span key={index} className={styles.bar} style={{ width: widths[index % widths.length] }} />
        ))}
      </div>
    </div>
  )
}

export function SkeletonCards({ count = 2, rows = 3, grid = false, label, className = '' }) {
  return (
    <div className={`${grid ? styles.cardGrid : styles.cardStack} ${className}`.trim()} role="status" aria-busy="true">
      {label && <span className="visuallyHidden">{label}</span>}
      {Array.from({ length: count }, (_, cardIndex) => (
        <div key={cardIndex} className={styles.card} aria-hidden="true">
          <span className={`${styles.bar} ${styles.barTitle}`} />
          {Array.from({ length: rows }, (_, rowIndex) => (
            <span key={rowIndex} className={styles.bar} style={{ width: DEFAULT_WIDTHS[(cardIndex + rowIndex + 1) % DEFAULT_WIDTHS.length] }} />
          ))}
        </div>
      ))}
    </div>
  )
}

export function SkeletonPill({ width = 64, label }) {
  return (
    <span className={styles.pillWrap} role="status" aria-busy="true">
      {label && <span className="visuallyHidden">{label}</span>}
      <span className={styles.pill} style={{ width }} aria-hidden="true" />
    </span>
  )
}

export function PageSkeleton({ label }) {
  return (
    <div className={styles.page} role="status" aria-busy="true">
      {label && <span className="visuallyHidden">{label}</span>}
      <div className={styles.pageHeader} aria-hidden="true">
        <span className={`${styles.bar} ${styles.pageHeading}`} />
        <span className={styles.bar} style={{ width: '86%' }} />
      </div>
      <div className={styles.cardStack} aria-hidden="true">
        {[0, 1].map(index => (
          <div key={index} className={styles.card}>
            <span className={`${styles.bar} ${styles.barTitle}`} />
            <span className={styles.bar} style={{ width: '92%' }} />
            <span className={styles.bar} style={{ width: '68%' }} />
          </div>
        ))}
      </div>
    </div>
  )
}

export function ButtonSpinner() {
  return <span className={styles.spinner} aria-hidden="true" />
}
