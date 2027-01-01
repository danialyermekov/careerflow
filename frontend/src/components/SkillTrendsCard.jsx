import { useMemo, useState } from 'react'
import { useApp } from '../context/AppContext'
import { useMarketSkillsHistory } from '../utils/useMarketData'
import { shareLimit, spreadLabels } from '../utils/chartScale'
import { formatDay } from './MarketChart'
import ShareBar, { ShareScale } from './ShareBar'
import { sourceName } from '../data/marketText'
import { skillLabel } from '../data/skillLabels'
import { skillPath } from '../data/skillPages'
import styles from '../pages/MarketPage.module.css'
import own from './SkillTrendsCard.module.css'

const WIDTH = 360
const HEIGHT = 200
const PAD = { top: 8, right: 6, bottom: 8, left: 6 }
const MAX_SELECTED = 5

// A small change is noise: a skill in 10% of 4,000 vacancies moves by a point from day to day.
const NOTABLE_POINTS = 2
const MIN_SPARK_RANGE = 0.05

const mean = values => values.reduce((sum, value) => sum + value, 0) / values.length
// The first and the last three days together, because a single day is noisy.
function shareEnds(shares) {
  const size = Math.max(1, Math.min(3, Math.floor(shares.length / 3)))
  return [mean(shares.slice(0, size)), mean(shares.slice(-size))]
}

// `range` is the height of every line in the column in share points, so a small move looks small.
function Sparkline({ shares, range, skillName, st, points: pointsText, showChange, onOpen }) {
  if (!Array.isArray(shares) || shares.length < 2) return <span className={styles.muted}>—</span>
  const middle = (Math.min(...shares) + Math.max(...shares)) / 2
  const points = shares.map((val, idx) => {
    const x = 2 + (idx * 60) / (shares.length - 1)
    const y = 10 - ((val - middle) / range) * 14
    return `${x.toFixed(1)},${y.toFixed(1)}`
  }).join(' ')
  const [startPct, endPct] = shareEnds(shares).map(value => Math.round(value * 100))
  const delta = endPct - startPct
  const trend = Math.abs(delta) < NOTABLE_POINTS ? undefined : delta > 0 ? 'up' : 'down'
  const summary = st.sparklineSummary(startPct, endPct)

  return (
    <button
      type="button"
      className={own.sparkBtn}
      aria-label={`${st.openTrendFor(skillName)}: ${summary}`}
      onClick={onOpen}
    >
      <svg className={own.sparkSvg} viewBox="0 0 64 20" aria-hidden="true" focusable="false">
        <polyline className={own.sparkLine} data-trend={trend} points={points} />
      </svg>
      {showChange && <span className={own.sparkChange} data-trend={trend} aria-hidden="true">{pointsText(delta)}</span>}
      <span className={own.srOnly}>{summary}</span>
    </button>
  )
}

function MultiSkillChart({ history, selected, slotOf, lang, t, country }) {
  const [active, setActive] = useState(null)
  const dates = history?.dates || []
  const bySkill = useMemo(
    () => Object.fromEntries((history?.skills || []).map(item => [item.skill.toLowerCase(), item])),
    [history],
  )
  const activeSeries = selected.map(s => bySkill[s.toLowerCase()]).filter(Boolean)

  if (dates.length < 2 || !activeSeries.length) {
    return <p className={styles.muted}>{t.shell.marketPage.skillTrends.empty}</p>
  }

  const allShares = activeSeries.flatMap(item => item.shares || [])
  const maxVal = shareLimit(allShares)
  const midVal = maxVal / 2
  const x = index => (dates.length === 1 ? WIDTH / 2 : PAD.left + (index * (WIDTH - PAD.left - PAD.right)) / (dates.length - 1))
  const y = value => PAD.top + (1 - Math.min(value, maxVal) / (maxVal || 1)) * (HEIGHT - PAD.top - PAD.bottom)
  const pathFor = shares => shares.map((val, idx) => `${idx ? 'L' : 'M'}${x(idx).toFixed(1)},${y(val).toFixed(1)}`).join(' ')

  const shown = active ?? dates.length - 1
  const ends = spreadLabels(activeSeries.map(item => y(item.shares[item.shares.length - 1] || 0) / HEIGHT * 100), 9, 4, 96)
  const yTop = PAD.top
  const yMid = (PAD.top + (HEIGHT - PAD.bottom)) / 2
  const yBot = HEIGHT - PAD.bottom
  const firstDay = formatDay(dates[0], lang, { day: 'numeric', month: 'short' })
  const midDay = dates.length >= 3 ? formatDay(dates[Math.floor(dates.length / 2)], lang, { day: 'numeric', month: 'short' }) : null
  const lastDay = formatDay(dates[dates.length - 1], lang, { day: 'numeric', month: 'short' })
  const marks = (history.notes || [])
    .map(note => ({ ...note, index: dates.findIndex(day => day === note.day) }))
    .filter(note => note.index > 0)
  const noteText = note => (note.kind === 'rules' ? t.shell.chartNoteRules(note.day) : t.shell.chartNoteSource(sourceName(note.source, country)))

  const pick = event => {
    const box = event.currentTarget.getBoundingClientRect()
    const ratio = (event.clientX - box.left) / box.width
    setActive(Math.max(0, Math.min(dates.length - 1, Math.round(ratio * (dates.length - 1)))))
  }
  const onKey = event => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return
    event.preventDefault()
    const current = active ?? dates.length - 1
    const next = { ArrowLeft: current - 1, ArrowRight: current + 1, Home: 0, End: dates.length - 1 }[event.key]
    setActive(Math.max(0, Math.min(dates.length - 1, next)))
  }

  return (
    <div className={own.trendWrap}>
      <div className={own.readoutBar} aria-live="polite">
        <span className={own.readoutDate}>{formatDay(dates[shown], lang, { day: 'numeric', month: 'short' })}</span>
        {activeSeries.map(item => (
          <span key={item.skill} className={own.readoutItem}>
            <span className={own.swatch} data-slot={slotOf(item.skill)} aria-hidden="true" />
            <span>{skillLabel(item.skill, lang)}: {Math.round((item.shares[shown] || 0) * 100)}%</span>
          </span>
        ))}
      </div>

      <div className={own.frame}>
        <div className={own.yAxis} aria-hidden="true">
          <span>{Math.round(maxVal * 100)}%</span>
          <span>{Math.round(midVal * 100)}%</span>
          <span>0%</span>
        </div>
        <div className={own.plotCol}>
          <div className={own.plot}>
            <svg
              viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
              preserveAspectRatio="none"
              role="img"
              tabIndex={0}
              aria-label={activeSeries.map(item => `${skillLabel(item.skill, lang)} ${Math.round((item.shares[shown] || 0) * 100)}%`).join(', ')}
              onMouseMove={pick}
              onMouseLeave={() => setActive(null)}
              onKeyDown={onKey}
              onBlur={() => setActive(null)}
            >
              <line className={own.grid} x1={PAD.left} x2={WIDTH - PAD.right} y1={yTop} y2={yTop} vectorEffect="non-scaling-stroke" />
              <line className={own.grid} x1={PAD.left} x2={WIDTH - PAD.right} y1={yMid} y2={yMid} vectorEffect="non-scaling-stroke" />
              <line className={own.base} x1={PAD.left} x2={WIDTH - PAD.right} y1={yBot} y2={yBot} vectorEffect="non-scaling-stroke" />
              {marks.map(note => (
                <line
                  key={`${note.day}-${note.kind}-${note.source}`}
                  className={own.noteLine}
                  x1={x(note.index)}
                  x2={x(note.index)}
                  y1={yTop}
                  y2={yBot}
                  vectorEffect="non-scaling-stroke"
                />
              ))}
              <line className={own.cursor} x1={x(shown)} x2={x(shown)} y1={yTop} y2={yBot} vectorEffect="non-scaling-stroke" />
              {activeSeries.map(item => (
                <path
                  key={item.skill}
                  className={own.seriesLine}
                  d={pathFor(item.shares)}
                  data-slot={slotOf(item.skill)}
                  vectorEffect="non-scaling-stroke"
                />
              ))}
            </svg>
          </div>
          <div className={own.axis} aria-hidden="true">
            <span>{firstDay}</span>
            {midDay && <span>{midDay}</span>}
            <span>{lastDay}</span>
          </div>
        </div>
        <div className={own.ends} aria-hidden="true">
          {/* The longest name holds the width of the column. */}
          <span className={own.widest}>{activeSeries.map(item => skillLabel(item.skill, lang)).sort((a, b) => b.length - a.length)[0]}</span>
          {activeSeries.map((item, index) => <span key={item.skill} className={own.end} style={{ top: `${ends[index]}%` }}>{skillLabel(item.skill, lang)}</span>)}
        </div>
      </div>

      {marks.length > 0 && (
        <ul className={own.notes}>
          {marks.map(note => (
            <li key={`${note.day}-${note.kind}-${note.source}`}>
              <span className={own.noteDay}>{formatDay(note.day, lang, { day: 'numeric', month: 'short' })}</span>
              {noteText(note)}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export default function SkillTrendsCard({
  id = 'market-skills',
  title,
  skills = [],
  showChange = false,
  days = 30,
  profession = null,
  place = '',
  level = '',
  country = 'KZ',
  collapsedPhone = false,
  collapsedDesktop = false,
  moreRows = null,
  changeNote = null,
  wide = false,
}) {
  const { t, lang, link } = useApp()
  const text = t.shell.marketPage
  const st = text.skillTrends
  const [mode, setMode] = useState('now')
  // One skill per place; the place is its colour, kept while the skill is on the chart.
  const [customSlots, setCustomSlots] = useState(null)

  const historyState = useMarketSkillsHistory(profession, days, { place, level, ...(country !== 'KZ' ? { country } : {}) }, 15)
  const history = historyState.status === 'done' ? historyState.data : null
  const historyBySkill = useMemo(
    () => Object.fromEntries((history?.skills || []).map(item => [item.skill.toLowerCase(), item])),
    [history],
  )
  const hasSparklines = Boolean(history && history.dates.length >= 2 && history.skills.length > 0)
  // The small lines and their changes start at the first comparable day: before it a source was missing or the rules were others.
  const comparable = Math.max(0, history?.dates.indexOf(history.compared_from) ?? 0)
  const hasLines = hasSparklines && history.dates.length - comparable >= 2
  const linesOf = row => historyBySkill[row.skill.toLowerCase()]?.shares?.slice(comparable)
  const availableSkills = useMemo(() => (history?.skills || []).map(item => item.skill), [history])

  const same = (left, right) => left?.toLowerCase() === right?.toLowerCase()
  const slots = useMemo(() => {
    const valid = (customSlots || []).map(skill => (skill && historyBySkill[skill.toLowerCase()] ? skill : null))
    const chosen = valid.some(Boolean) ? valid : availableSkills.slice(0, 3)
    return Array.from({ length: MAX_SELECTED }, (_, slot) => chosen[slot] || null)
  }, [customSlots, historyBySkill, availableSkills])
  const selected = slots.filter(Boolean)
  const slotOf = skill => slots.findIndex(item => same(item, skill))

  const toggleSkill = skill => {
    const slot = slotOf(skill)
    if (slot >= 0) {
      if (selected.length > 1) setCustomSlots(slots.map((item, index) => (index === slot ? null : item)))
    } else {
      const free = slots.indexOf(null)
      if (free >= 0) setCustomSlots(slots.map((item, index) => (index === free ? skill : item)))
    }
  }

  const openSkillTrend = skill => {
    setCustomSlots([skill])
    setMode('trend')
  }

  const limit = shareLimit(skills.map(row => row.share))
  const sparkRange = Math.max(MIN_SPARK_RANGE, ...skills.map(linesOf)
    .filter(shares => shares?.length).map(shares => Math.max(...shares) - Math.min(...shares)))
  const pointsOf = value => Math.round(value * 1000) / 10

  return (
    <section className={`${styles.card}${wide ? ` ${own.wide}` : ''}`} aria-labelledby={id}>
      <div className={own.head}>
        <h2 id={id}>{title}</h2>
        <div className={styles.periods} role="group" aria-label={st.viewLabel}>
          <button type="button" aria-pressed={mode === 'now'} onClick={() => setMode('now')}>{st.now}</button>
          <button type="button" aria-pressed={mode === 'trend'} onClick={() => setMode('trend')}>{st.trend}</button>
        </div>
      </div>

      {mode === 'now' ? (
        <>
          <table
            className={styles.table}
            data-collapsed={collapsedPhone || undefined}
            data-desktop-collapsed={collapsedDesktop ? 'true' : undefined}
          >
            <thead>
              <tr>
                <th scope="col">{text.columns.skill}</th>
                <th scope="col">{text.columns.share} <ShareScale limit={limit} /></th>
                {hasLines && <th scope="col" className={showChange ? own.withChange : undefined}>{comparable ? text.columns.trend : st.colDays(days)}</th>}
                {showChange && <th scope="col">{text.columns.change}</th>}
              </tr>
            </thead>
            <tbody>
              {skills.map(row => {
                const label = skillLabel(row.skill, lang)
                const path = skillPath(row.skill)
                return (
                  <tr key={row.skill}>
                    <th scope="row">{path ? <a className={styles.rowLink} href={link(`${path}${country === 'KZ' ? '' : '?country=ru'}`)}>{label}</a> : label}</th>
                    <td><ShareBar share={row.share} limit={limit} /></td>
                    {hasLines && (
                      <td className={`${own.sparkCell}${showChange ? ` ${own.withChange}` : ''}`}>
                        <Sparkline
                          shares={linesOf(row)}
                          skillName={label}
                          range={sparkRange}
                          points={text.points}
                          showChange={!showChange}
                          st={st}
                          onOpen={() => openSkillTrend(row.skill)}
                        />
                      </td>
                    )}
                    {showChange && (() => {
                      const pts = pointsOf(row.change)
                      return <td data-change={Math.abs(pts) < NOTABLE_POINTS ? 0 : Math.sign(pts)}>{text.points(pts)}</td>
                    })()}
                  </tr>
                )
              })}
            </tbody>
          </table>
          {moreRows}
          {changeNote || (hasLines && comparable > 0 && <p className={styles.muted}>{text.changeNote(formatDay(history.compared_from, lang))}</p>)}
        </>
      ) : (
        <div className={own.trendWrap}>
          {hasSparklines ? (
            <>
              <div className={own.picker} role="group" aria-label={st.selectHint}>
                {availableSkills.map(skill => {
                  const slot = slotOf(skill)
                  const active = slot >= 0
                  return (
                    <button
                      key={skill}
                      type="button"
                      className={own.skillPill}
                      aria-pressed={active}
                      disabled={!active && selected.length >= MAX_SELECTED}
                      onClick={() => toggleSkill(skill)}
                    >
                      <span className={own.swatch} data-slot={active ? slot : undefined} aria-hidden="true" />
                      <span>{skillLabel(skill, lang)}</span>
                    </button>
                  )
                })}
              </div>
              <MultiSkillChart history={history} selected={selected} slotOf={slotOf} lang={lang} t={t} country={country} />
              <p className={styles.muted}>{st.selectHint}</p>
            </>
          ) : (
            <p className={styles.muted}>{st.empty}</p>
          )}
        </div>
      )}
    </section>
  )
}
