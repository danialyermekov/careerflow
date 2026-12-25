import styles from './ShareBar.module.css'

export const percentOf = share => `${Math.round(share * 100)}%`
// Something too small for a whole percent is not nothing.
export const percentOrLess = share => (share > 0 && share < .005 ? '<1%' : percentOf(share))

// A share as a bar and a number. `limit` is the full width of the bar, the same for the whole column; name it in the
// header with ShareScale, or two tables with different limits look alike. Green is only for what the reader has.
export default function ShareBar({ share, limit = 1, own = false }) {
  return <span className={styles.share}>
    <span className={styles.bar} aria-hidden="true"><i data-own={own || undefined} style={{ width: `${+(Math.min(share / limit, 1) * 100).toFixed(1)}%` }} /></span>
    <span className={styles.value}>{percentOrLess(share)}</span>
  </span>
}

export function ShareScale({ limit }) {
  return <span className={styles.scale} aria-hidden="true">0–{percentOf(limit)}</span>
}
