import { useState } from 'react'
import { useApp } from '../context/AppContext'
import { ErrorState } from './DataState'
import { sourceName } from '../data/marketText'
import { axisTicks } from '../utils/chartScale'
import { KK_MONTHS_LONG, KK_MONTHS_SHORT, formatNumber } from '../utils/scoring'
import styles from './MarketChart.module.css'

const WIDTH = 360
const HEIGHT = 200
// The collection of the Russian market began on this day: before it the chart holds only remote vacancies open to everyone.
const RUSSIA_ADDED = '2026-12-19'
const PAD = { top: 8, right: 6, bottom: 8, left: 6 }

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
// `notes` mark days when counts jump for a reason other than the market (a new source, new counting rules).
// With `parts` ([{ key, label }], bottom first) the chart stacks point[key] of each part up to `open`, from zero, and a
// legend gives every part's number for the day shown. `detail` replaces the note on how the history was counted;
// `controls` stand in the header beside the day's number. `failed`: how to load again when the numbers did not come, which
// is not the same as having no history yet.
const MIN_COMPARABLE = 5 // a line through fewer days says nothing

export default function MarketChart({ series: allDays, comparedFrom = null, title, countedSince, notes = [], parts = null, detail = '', controls = null, country = 'KZ', failed = null }) {
  const { lang, t } = useApp()
  const text = t.shell
  const [active, setActive] = useState(null)
  const [whole, setWhole] = useState(false)
  // Days before `comparedFrom` were counted by other rules: a line through them shows a fall the market did not have.
  const from = comparedFrom ? allDays?.findIndex(point => point.day >= comparedFrom) ?? -1 : -1
  const cut = from > 0
  const comparableCount = from >= 0 ? allDays.length - from : 0
  const few = from >= 0 && !whole && comparableCount < MIN_COMPARABLE
  const series = cut && !whole ? allDays.slice(from) : allDays
  if (failed) return <figure className={styles.chart}><figcaption>{title}{controls}</figcaption><ErrorState message={text.marketPage.error} retryLabel={t.product.retry} onRetry={failed} /></figure>
  if (!series?.length) return <figure className={styles.chart}><figcaption>{title}{controls}</figcaption><p className={styles.empty}>{text.chartEmpty}</p></figure>
  const toggle = cut && <button type="button" className={styles.history} aria-expanded={whole} onClick={() => { setWhole(!whole); setActive(null) }}>
    {whole ? text.chartComparable(formatDay(comparedFrom, lang)) : text.chartWhole(formatDay(comparedFrom, lang))}</button>
  if (few) {
    const today = series[series.length - 1]
    return <figure className={styles.chart}>
      <figcaption><span className={styles.title}>{title}</span>
        <strong className={styles.readout}>{text.chartPoint(formatDay(today.day, lang, { day: 'numeric', month: 'short' }), formatCount(today.open, lang))}</strong></figcaption>
      <p className={styles.note}>{cut ? text.chartFewDays : `${text.chartSince(formatDay(comparedFrom, lang))} · ${text.chartFewDays}`}</p>
      {toggle}
    </figure>
  }
  const values = series.map(point => point.open)
  const ticks = axisTicks(Math.min(...values), Math.max(...values), { zero: !!parts })
  const low = ticks[0]
  const span = ticks[ticks.length - 1] - low
  const x = index => series.length === 1 ? WIDTH / 2 : PAD.left + index * (WIDTH - PAD.left - PAD.right) / (series.length - 1)
  const y = value => PAD.top + (1 - (value - low) / span) * (HEIGHT - PAD.top - PAD.bottom)
  const path = points => points.map(([index, value], order) => `${order ? 'L' : 'M'}${x(index).toFixed(1)},${y(value).toFixed(1)}`).join(' ')
  const areaPath = points => {
    if (points.length < 2) return ''
    const first = points[0][0]
    const last = points[points.length - 1][0]
    const bottom = HEIGHT - PAD.bottom
    return `${path(points)} L${x(last).toFixed(1)},${bottom} L${x(first).toFixed(1)},${bottom} Z`
  }
  const bands = (parts || []).map((part, order) => {
    const upTo = (item, count) => parts.slice(0, count).reduce((sum, { key }) => sum + item[key], 0)
    const top = series.map((item, index) => [index, upTo(item, order + 1)])
    const bottom = series.map((item, index) => [index, upTo(item, order)]).reverse()
    return { ...part, d: `${path(top)} ${path(bottom).replace('M', 'L')} Z` }
  })
  const firstCounted = series.findIndex(point => !point.reconstructed)
  const split = firstCounted === -1 ? series.length - 1 : firstCounted
  const rebuilt = series.slice(0, split + 1).map((point, index) => [index, point.open])
  const counted = series.slice(split).map((point, index) => [index + split, point.open])
  const shown = Math.min(active ?? series.length - 1, series.length - 1)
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
    const current = Math.min(active ?? series.length - 1, series.length - 1)
    const next = { ArrowLeft: current - 1, ArrowRight: current + 1, Home: 0, End: series.length - 1 }[event.key]
    setActive(Math.max(0, Math.min(series.length - 1, next)))
  }
  const firstDay = formatDay(series[0].day, lang, { day: 'numeric', month: 'short' })
  const midDay = series.length >= 3 ? formatDay(series[Math.floor(series.length / 2)].day, lang, { day: 'numeric', month: 'short' }) : null
  const lastDay = formatDay(last.day, lang, { day: 'numeric', month: 'short' })
  const yTop = PAD.top
  const yBot = HEIGHT - PAD.bottom
  const marks = [...(notes || []).filter(note => !(country === 'RU' && note.day === RUSSIA_ADDED && note.kind === 'rules')),
    ...(country === 'RU' ? [{ day: RUSSIA_ADDED, kind: 'russia', source: null }] : [])]
    .sort((a, b) => a.day.localeCompare(b.day)).map(note => ({ ...note, index: series.findIndex(item => item.day === note.day) }))
    .filter(note => note.index > 0)
  const noteText = note => note.kind === 'rules' ? text.chartNoteRules(note.day) : note.kind === 'russia' ? text.chartNoteRussia : text.chartNoteSource(sourceName(note.source, country))
  const notesList = <ul className={styles.notes}>{marks.map(note =>
    <li key={`${note.day}-${note.kind}-${note.source}`}>
      <span className={styles.noteDay}>{formatDay(note.day, lang, { day: 'numeric', month: 'short' })}</span> {noteText(note)}
    </li>)}</ul>

  return (
    <figure className={styles.chart}>
      <figcaption>
        <span className={styles.title}>{title}</span>
        <strong className={styles.readout} aria-live="polite">{text.chartPoint(formatDay(point.day, lang, { day: 'numeric', month: 'short' }), formatCount(point.open, lang))}</strong>
        {controls}
      </figcaption>
      <div className={styles.frame}>
        <div className={styles.yAxis} aria-hidden="true">
          {/* The widest number holds the width of the column; the marks stand at their lines. */}
          <span className={styles.widest}>{formatCount(ticks[ticks.length - 1], lang)}</span>
          {(series.length > 1 ? ticks : []).map(tick => <span key={tick} className={styles.tick} style={{ top: `${y(tick) / HEIGHT * 100}%` }}>{formatCount(tick, lang)}</span>)}
        </div>
        <div className={styles.plotCol}>
          <div className={styles.plot}>
            <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} preserveAspectRatio="none" role="img" tabIndex={0}
              aria-label={`${title}. ${series.map(item => [text.chartPoint(formatDay(item.day, lang), item.open),
                ...(parts || []).map(part => `${part.label} ${item[part.key]}`)].join(', ')).join('; ')}`}
              onMouseMove={pick} onMouseLeave={() => setActive(null)} onKeyDown={onKey} onBlur={() => setActive(null)}>
              {ticks.slice(1).map(tick => <line key={tick} className={styles.grid} x1={PAD.left} x2={WIDTH - PAD.right} y1={y(tick)} y2={y(tick)} vectorEffect="non-scaling-stroke" />)}
              <line className={styles.base} x1={PAD.left} x2={WIDTH - PAD.right} y1={yBot} y2={yBot} vectorEffect="non-scaling-stroke" />
              {bands.map(band => <path key={band.key} className={`${styles.band} ${styles[band.key]}`} d={band.d} vectorEffect="non-scaling-stroke" />)}
              {/* A filled area reads as an amount, so it needs an axis from zero. */}
              {!parts && low === 0 && counted.length > 1 && <path className={styles.area} d={areaPath(counted)} />}
              {!parts && rebuilt.length > 1 && <path className={styles.rebuilt} d={path(rebuilt)} vectorEffect="non-scaling-stroke" />}
              {!parts && counted.length > 1 && <path className={styles.line} d={path(counted)} vectorEffect="non-scaling-stroke" />}
              {marks.map(note => <line key={`${note.day}-${note.kind}-${note.source}`} className={styles.noteLine}
                x1={x(note.index)} x2={x(note.index)} y1={yTop} y2={yBot} vectorEffect="non-scaling-stroke" />)}
              <line className={styles.cursor} x1={x(shown)} x2={x(shown)} y1={yTop} y2={yBot} vectorEffect="non-scaling-stroke" />
            </svg>
            <span className={styles.dot} style={{ left: `${x(shown) / WIDTH * 100}%`, top: `${y(point.open) / HEIGHT * 100}%` }} aria-hidden="true" />
          </div>
          <div className={styles.axis} aria-hidden="true">
            <span>{firstDay}</span>
            {midDay && <span>{midDay}</span>}
            {series.length > 1 && <span>{lastDay}</span>}
          </div>
        </div>
      </div>
      {parts && <ul className={styles.legend}>{parts.map(part => <li key={part.key}>
        <span className={`${styles.swatch} ${styles[part.key]}`} aria-hidden="true" />{part.label} <strong>{formatCount(point[part.key], lang)}</strong>
      </li>)}</ul>}
      {toggle}
      {marks.length > 0 && (whole ? notesList : <details className={styles.why}><summary>{text.chartWhy(marks.length)}</summary>{notesList}</details>)}
      {countedSince && !(cut && !whole) && <p className={styles.note}>{[text.chartSince(firstDay), detail || (series.some(item => item.reconstructed) && text.chartReconstructed)].filter(Boolean).join(' · ')}</p>}
    </figure>
  )
}
