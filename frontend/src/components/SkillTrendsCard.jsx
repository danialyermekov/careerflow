import { useMemo, useState } from 'react'
import { useApp } from '../context/AppContext'
import { useMarketSkillsHistory } from '../utils/useMarketData'
import { formatDay } from './MarketChart'
import { skillLabel } from './VacancyMatches'
import styles from '../pages/MarketPage.module.css'
import own from './SkillTrendsCard.module.css'

const WIDTH = 360
const HEIGHT = 128
const PAD = { top: 8, right: 6, bottom: 8, left: 6 }
const MAX_SELECTED = 5
const SOURCE_NAMES = { hh: 'hh.kz', freehire: 'freehire.me', himalayas: 'Himalayas', remoteok: 'Remote OK' }

// Fixed accessible palette: each skill keeps the same color regardless of selection order.
const PALETTE = ['#16A34A', '#38BDF8', '#D97706', '#A78BFA', '#FB7185', '#2DD4BF', '#FACC15', '#60A5FA']
const FIXED_COLORS = {
  python: PALETTE[0],
  sql: PALETTE[1],
  git: PALETTE[2],
  docker: PALETTE[3],
  aws: PALETTE[4],
  'ci/cd': PALETTE[5],
  excel: PALETTE[6],
  'power bi': PALETTE[7],
}

export function skillColor(skill) {
  const key = String(skill || '').toLowerCase()
  if (FIXED_COLORS[key]) return FIXED_COLORS[key]
  let hash = 0
  for (let i = 0; i < key.length; i += 1) {
    hash = ((hash * 31) + key.charCodeAt(i)) >>> 0
  }
  return PALETTE[hash % PALETTE.length]
}

function Sparkline({ shares, skillName, st, onOpen }) {
  if (!Array.isArray(shares) || shares.length < 2) return <span className={styles.muted}>—</span>
  const min = Math.min(...shares)
  const max = Math.max(...shares)
  const span = max - min || 0.01
  const points = shares.map((val, idx) => {
    const x = 2 + (idx * 60) / (shares.length - 1)
    const y = 18 - ((val - min) / span) * 14
    return `${x.toFixed(1)},${y.toFixed(1)}`
  }).join(' ')
  const startPct = Math.round(shares[0] * 100)
  const endPct = Math.round(shares[shares.length - 1] * 100)
  const delta = endPct - startPct
  const lineClass = delta > 0 ? own.sparkLine : delta < 0 ? `${own.sparkLine} ${own.sparkLineDown}` : `${own.sparkLine} ${own.sparkLineFlat}`
  const summary = st.sparklineSummary(startPct, endPct)

  return (
    <button
      type="button"
      className={own.sparkBtn}
      aria-label={`${st.openTrendFor(skillName)}: ${summary}`}
      onClick={onOpen}
    >
      <svg className={own.sparkSvg} viewBox="0 0 64 20" aria-hidden="true" focusable="false">
        <polyline className={lineClass} points={points} />
      </svg>
      <span className={own.srOnly}>{summary}</span>
    </button>
  )
}

function MultiSkillChart({ history, selected, lang, t }) {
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
  const rawMax = Math.max(...allShares, 0.05)
  const maxVal = Math.min(1, Math.ceil(rawMax * 20) / 20) // round up to nearest 5%
  const midVal = maxVal / 2
  const x = index => (dates.length === 1 ? WIDTH / 2 : PAD.left + (index * (WIDTH - PAD.left - PAD.right)) / (dates.length - 1))
  const y = value => PAD.top + (1 - Math.min(value, maxVal) / (maxVal || 1)) * (HEIGHT - PAD.top - PAD.bottom)
  const pathFor = shares => shares.map((val, idx) => `${idx ? 'L' : 'M'}${x(idx).toFixed(1)},${y(val).toFixed(1)}`).join(' ')

  const shown = active ?? dates.length - 1
  const yTop = PAD.top
  const yMid = (PAD.top + (HEIGHT - PAD.bottom)) / 2
  const yBot = HEIGHT - PAD.bottom
  const firstDay = formatDay(dates[0], lang, { day: 'numeric', month: 'short' })
  const midDay = dates.length >= 3 ? formatDay(dates[Math.floor(dates.length / 2)], lang, { day: 'numeric', month: 'short' }) : null
  const lastDay = formatDay(dates[dates.length - 1], lang, { day: 'numeric', month: 'short' })
  const marks = (history.notes || [])
    .map(note => ({ ...note, index: dates.findIndex(day => day === note.day) }))
    .filter(note => note.index > 0)
  const noteText = note => (note.kind === 'rules' ? t.shell.chartNoteRules : t.shell.chartNoteSource(SOURCE_NAMES[note.source] || note.source))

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
            <span className={own.swatch} style={{ background: skillColor(item.skill) }} aria-hidden="true" />
            <span>{skillLabel(item.skill)}: {Math.round((item.shares[shown] || 0) * 100)}%</span>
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
              aria-label={activeSeries.map(item => `${skillLabel(item.skill)} ${Math.round((item.shares[shown] || 0) * 100)}%`).join(', ')}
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
                  stroke={skillColor(item.skill)}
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
}) {
  const { t, lang } = useApp()
  const text = t.shell.marketPage
  const st = text.skillTrends
  const [mode, setMode] = useState('now')
  const [customSelected, setCustomSelected] = useState(null)

  const historyState = useMarketSkillsHistory(profession, days, { place, level, ...(country !== 'KZ' ? { country } : {}) }, 15)
  const history = historyState.status === 'done' ? historyState.data : null
  const historyBySkill = useMemo(
    () => Object.fromEntries((history?.skills || []).map(item => [item.skill.toLowerCase(), item])),
    [history],
  )
  const hasSparklines = Boolean(history && history.dates.length >= 2 && history.skills.length > 0)
  const availableSkills = useMemo(() => (history?.skills || []).map(item => item.skill), [history])

  const selected = useMemo(() => {
    if (customSelected !== null) {
      const valid = customSelected.filter(s => historyBySkill[s.toLowerCase()])
      if (valid.length > 0) return valid.slice(0, MAX_SELECTED)
    }
    return availableSkills.slice(0, 3)
  }, [customSelected, historyBySkill, availableSkills])

  const toggleSkill = skill => {
    const key = skill.toLowerCase()
    const exists = selected.some(item => item.toLowerCase() === key)
    if (exists) {
      if (selected.length <= 1) return
      setCustomSelected(selected.filter(item => item.toLowerCase() !== key))
    } else if (selected.length < MAX_SELECTED) {
      setCustomSelected([...selected, skill])
    }
  }

  const openSkillTrend = skill => {
    setCustomSelected([skill])
    setMode('trend')
  }

  const pointsOf = value => Math.round(value * 1000) / 10

  return (
    <section className={styles.card} aria-labelledby={id}>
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
                <th scope="col">{text.columns.share}</th>
                {hasSparklines && <th scope="col">{st.colDays(days)}</th>}
                {showChange && <th scope="col">{text.columns.change}</th>}
              </tr>
            </thead>
            <tbody>
              {skills.map(row => {
                const hist = historyBySkill[row.skill.toLowerCase()]
                const label = skillLabel(row.skill)
                return (
                  <tr key={row.skill}>
                    <th scope="row">{label}</th>
                    <td>
                      <span className={styles.bar} aria-hidden="true">
                        <i style={{ width: `${Math.round(row.share * 100)}%` }} />
                      </span>
                      {Math.round(row.share * 100)}%
                    </td>
                    {hasSparklines && (
                      <td className={own.sparkCell}>
                        <Sparkline
                          shares={hist?.shares}
                          skillName={label}
                          st={st}
                          onOpen={() => openSkillTrend(row.skill)}
                        />
                      </td>
                    )}
                    {showChange && <td data-change={Math.sign(pointsOf(row.change))}>{text.points(pointsOf(row.change))}</td>}
                  </tr>
                )
              })}
            </tbody>
          </table>
          {moreRows}
          {changeNote}
        </>
      ) : (
        <div className={own.trendWrap}>
          {hasSparklines ? (
            <>
              <div className={own.picker} role="group" aria-label={st.selectHint}>
                {availableSkills.map(skill => {
                  const active = selected.some(item => item.toLowerCase() === skill.toLowerCase())
                  return (
                    <button
                      key={skill}
                      type="button"
                      className={own.skillPill}
                      aria-pressed={active}
                      disabled={!active && selected.length >= MAX_SELECTED}
                      onClick={() => toggleSkill(skill)}
                    >
                      <span className={own.swatch} style={{ background: skillColor(skill) }} aria-hidden="true" />
                      <span>{skillLabel(skill)}</span>
                    </button>
                  )
                })}
              </div>
              <MultiSkillChart history={history} selected={selected} lang={lang} t={t} />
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
