import styles from './ShareBar.module.css'

export const percentOf = share => `${Math.round(share * 100)}%`

// A share as a bar and a number. `limit` is the full width of the bar, the same for the whole column; name it in the
// header with ShareScale, or two tables with different limits look alike. Green is only for what the reader has.
export default function ShareBar({ share, limit = 1, own = false }) {
  return <span className={styles.share}>
    <span className={styles.bar} aria-hidden="true"><i data-own={own || undefined} style={{ width: percentOf(Math.min(share / limit, 1)) }} /></span>
    <span className={styles.value}>{percentOf(share)}</span>
  </span>
}

export function ShareScale({ limit }) {
  return <span className={styles.scale} aria-hidden="true">0–{percentOf(limit)}</span>
}
