import { useState } from 'react'
import { useApp } from '../context/AppContext'
import { KK_MONTHS_LONG, KK_MONTHS_SHORT, formatNumber } from '../utils/scoring'
import styles from './MarketChart.module.css'

const WIDTH = 320
const HEIGHT = 72
const PAD = { top: 8, right: 8, bottom: 8, left: 8 }

export const formatDay = (day, lang, options = { day: 'numeric', month: 'long' }) => {
  const date = new Date(`${day}T00:00:00`)
  if (Number.isNaN(date.getTime())) return day
  if (lang === 'kk') {
    const monthNames = options?.month === 'short' ? KK_MONTHS_SHORT : KK_MONTHS_LONG
    return `${date.getDate()} ${monthNames[date.getMonth()]}`
  }
  const locale = lang === 'ru' ? 'ru-RU' : 'en-US'
  try { return new Intl.DateTimeFormat(locale, options).format(date) } catch { return day }
}

export const formatCount = (value, lang) => formatNumber(value, lang, { maximumFractionDigits: 0 })

// Open vacancies per day. Reconstructed days are drawn dashed; hover, focus and arrow keys show each day.
export default function MarketChart({ series, title, countedSince }) {
  const { lang, t } = useApp()
  const text = t.shell
  const [active, setActive] = useState(null)
  if (!series?.length) return <figure className={styles.chart}><figcaption>{title}</figcaption><p className={styles.empty}>{text.chartEmpty}</p></figure>
  const values = series.map(point => point.open)
  const max = Math.max(...values)
  const min = Math.min(...values)
  const span = max - min || 1
  const x = index => series.length === 1 ? WIDTH / 2 : PAD.left + index * (WIDTH - PAD.left - PAD.right) / (series.length - 1)
  const y = value => max === min ? HEIGHT / 2 : PAD.top + (1 - (value - min) / span) * (HEIGHT - PAD.top - PAD.bottom)
  const path = points => points.map(([index, value], order) => `${order ? 'L' : 'M'}${x(index).toFixed(1)},${y(value).toFixed(1)}`).join(' ')
  const firstCounted = series.findIndex(point => !point.reconstructed)
  const split = firstCounted === -1 ? series.length - 1 : firstCounted
  const rebuilt = series.slice(0, split + 1).map((point, index) => [index, point.open])
  const counted = series.slice(split).map((point, index) => [index + split, point.open])
  const shown = active ?? series.length - 1
  const point = series[shown]
  const last = series[series.length - 1]
  const pick = event => {
    const box = event.currentTarget.getBoundingClientRect()
    const ratio = (event.clientX - box.left) / box.width
    setActive(Math.max(0, Math.min(series.length - 1, Math.round(ratio * (series.length - 1)))))
  }
  const onKey = event => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return
    event.preventDefault()
    const current = active ?? series.length - 1
    const next = { ArrowLeft: current - 1, ArrowRight: current + 1, Home: 0, End: series.length - 1 }[event.key]
    setActive(Math.max(0, Math.min(series.length - 1, next)))
  }
  const firstDay = formatDay(series[0].day, lang, { day: 'numeric', month: 'short' })
  const lastDay = formatDay(last.day, lang, { day: 'numeric', month: 'short' })
  return (
    <figure className={styles.chart}>
      <figcaption>
        <span>{title}</span>
        <strong aria-live="polite">{text.chartPoint(formatDay(point.day, lang, { day: 'numeric', month: 'short' }), formatCount(point.open, lang))}</strong>
      </figcaption>
      <div className={styles.plot}>
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} preserveAspectRatio="none" role="img" tabIndex={0}
        aria-label={`${title}. ${series.map(item => text.chartPoint(formatDay(item.day, lang), item.open)).join('; ')}`}
        onMouseMove={pick} onMouseLeave={() => setActive(null)} onKeyDown={onKey} onBlur={() => setActive(null)}>
        <line className={styles.base} x1={PAD.left} x2={WIDTH - PAD.right} y1={HEIGHT - 1} y2={HEIGHT - 1} />
        {rebuilt.length > 1 && <path className={styles.rebuilt} d={path(rebuilt)} vectorEffect="non-scaling-stroke" />}
        {counted.length > 1 && <path className={styles.line} d={path(counted)} vectorEffect="non-scaling-stroke" />}
        <line className={styles.cursor} x1={x(shown)} x2={x(shown)} y1={PAD.top} y2={HEIGHT - PAD.bottom} vectorEffect="non-scaling-stroke" />
      </svg>
      <span className={styles.dot} style={{ left: `${x(shown) / WIDTH * 100}%`, top: `${y(point.open) / HEIGHT * 100}%` }} aria-hidden="true" />
      </div>
      <div className={styles.axis} aria-hidden="true"><span>{firstDay}</span><span>{lastDay}</span></div>
      {countedSince && <p className={styles.note}>{[text.chartSince(firstDay), series.some(item => item.reconstructed) && text.chartReconstructed].filter(Boolean).join(' · ')}</p>}
    </figure>
  )
}
