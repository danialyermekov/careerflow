import styles from './SalaryBand.module.css'

// Under so many salaries a median is a rough one.
export const FEW_SALARIES = 10

// The end of the scale: a round number just above the largest value, in halves of its order (1.5 million, 300 thousand).
export function salaryLimit(values) {
  const largest = Math.max(0, ...values)
  if (!largest) return 1
  const step = 10 ** Math.floor(Math.log10(largest)) / 2
  return Math.ceil(largest / step) * step
}

// The middle half of the stated salaries as a band and the median as a line on it. `mark`: a sum to compare, as a dot.
export function RangeBand({ salary, limit, mark = null }) {
  const at = value => `${(100 * Math.min(value / limit, 1)).toFixed(1)}%`
  return <span className={styles.band} aria-hidden="true">
    <i style={{ left: at(salary.p25), width: at(Math.max(salary.p75 - salary.p25, limit / 100)) }} />
    <b style={{ left: at(salary.median) }} />
    {mark != null && <em style={{ left: at(mark) }} />}
  </span>
}
