import { useState, useRef, useLayoutEffect } from 'react'
import { useAuth } from '../../context/AuthContext'
import { track } from '../../utils/usage'
import { useApplications } from '../../utils/useApplications'
import styles from '../Results.module.css'

function ReorderControls({ name, previous, next, onMove, t }) {
  const controls = useRef(null)
  const movedButton = useRef(null)
  useLayoutEffect(() => {
    const button = movedButton.current
    if (button?.disabled && (document.activeElement === button || document.activeElement === document.body)) controls.current.querySelector('button:not(:disabled)')?.focus()
    movedButton.current = null
  })
  const move = (e, target) => {
    if (document.activeElement === e.currentTarget) movedButton.current = e.currentTarget
    onMove(target)
  }
  return <div ref={controls} className={styles.roadmapReorder}>
    <span className={styles.roadmapDragHandle} data-drag-handle title={t.results.dragHint} aria-hidden="true">
      <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
        <circle cx="9" cy="6" r="1.5"/><circle cx="15" cy="6" r="1.5"/>
        <circle cx="9" cy="12" r="1.5"/><circle cx="15" cy="12" r="1.5"/>
        <circle cx="9" cy="18" r="1.5"/><circle cx="15" cy="18" r="1.5"/>
      </svg>
    </span>
    <button type="button" disabled={!previous} aria-label={t.review.moveUp(name)} title={t.review.moveUp(name)} onClick={e => move(e, previous)}>
      <svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round"><path d="M12 19V5M5 12l7-7 7 7"/></svg>
    </button>
    <button type="button" disabled={!next} aria-label={t.review.moveDown(name)} title={t.review.moveDown(name)} onClick={e => move(e, next)}>
      <svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round"><path d="M12 5v14M5 12l7 7 7-7"/></svg>
    </button>
  </div>
}

export default function LearningRoadmapPanel({ profession, entries, total, completed, doneSkills, openCats, dragItem,
  onDragChange, onMoveCategory, onMoveSkill, onToggleCategory, onToggleSkill, catLabel, t, formatSkill, demand, fallbackNotice, dependencies, filters, renderCourses, advisor, showRejections = true }) {
  const [dropTarget, setDropTarget] = useState(null)
  // Reordering is rarely needed, so its handles and buttons appear only after asking for them.
  const [reorder, setReorder] = useState(false)
  const percentage = total ? Math.round(completed / total * 100) : 0
  const itemKey = item => `${item.type}::${item.cat}::${item.skill || ''}`
  const clearDrag = () => { onDragChange(null); setDropTarget(null) }
  const dragProps = item => !reorder ? {} : ({
    draggable: true,
    onDragStart: e => {
      e.stopPropagation()
      if (e.target.closest('button, input, a, select')) { e.preventDefault(); return }
      if (e.dataTransfer) { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', itemKey(item)) }
      onDragChange(item)
    },
    onDragOver: e => {
      e.stopPropagation()
      if (dragItem?.type !== item.type || (item.type === 'skill' && dragItem.cat !== item.cat)) return
      e.preventDefault()
      if (e.dataTransfer) e.dataTransfer.dropEffect = 'move'
      setDropTarget(itemKey(item))
    },
    onDrop: e => {
      e.preventDefault(); e.stopPropagation()
      if (item.type === 'category' && dragItem?.type === 'category') onMoveCategory(dragItem.cat, item.cat)
      if (item.type === 'skill' && dragItem?.type === 'skill' && dragItem.cat === item.cat) onMoveSkill(item.cat, dragItem.skill, item.skill)
      clearDrag()
    },
    onDragEnd: clearDrag,
  })
  const dragClass = item => `${dragItem && itemKey(dragItem) === itemKey(item) ? styles.roadmapDragging : ''} ${dropTarget === itemKey(item) ? styles.roadmapDropTarget : ''}`

  const demandOf = skill => (demand || []).find(row => row.skill.toLowerCase() === String(skill).toLowerCase())
  // Skills the user's rejected applications required and their latest analysis lacks (application tracker).
  const { user } = useAuth()
  // The demo is someone else's profile, so the user's rejections are not compared with it.
  const { summary } = useApplications(showRejections ? user?.id : undefined)
  // Plan steps and vacancy skills spell some names differently ("powerbi" / "power bi"), so compare without separators.
  const skillKey = skill => String(skill).toLowerCase().replace(/[\s._-]+/g, '')
  const rejections = new Map((summary?.missing_in_rejections || []).map(row => [skillKey(row.skill), row.rejections]))
  const rejectionsOf = skill => rejections.get(skillKey(skill)) || 0
  const fromRejections = entries.flatMap(([cat, skills]) => skills
    .filter(item => rejectionsOf(item.skill) && !doneSkills.has(`${cat}::${item.skill}`)).map(item => ({ cat, skill: item.skill })))
    .sort((a, b) => rejectionsOf(b.skill) - rejectionsOf(a.skill))
  const showSkill = ({ cat, skill }) => {
    if (!openCats.has(cat)) onToggleCategory(cat)
    setTimeout(() => document.querySelector(`[data-category="${CSS.escape(cat)}"] [data-skill="${CSS.escape(skill)}"]`)
      ?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 0)
  }
  return <section className={styles.learningPanel} aria-labelledby="learning-roadmap-title">
    <header className={styles.roadmapOverview}>
      <div><h2 id="learning-roadmap-title" className={styles.roadmapHint}>{t.review.learningTitle(profession)}</h2><p>{t.review.roadmapMethod}</p></div>
    </header>
    {fallbackNotice && <p className={styles.methodNote}>{fallbackNotice}</p>}
    <section className={styles.roadmapProgressPanel} aria-label={t.review.manualProgress}>
      <div className={styles.roadmapProgressHeading}><strong>{t.results.roadmapProgress(completed, total)} · {t.review.stepsRemaining(total - completed)}</strong><span>{percentage}%</span></div>
      <div className={styles.roadmapProgressTrack} role="progressbar" aria-label={t.review.manualProgress} aria-valuemin="0" aria-valuemax="100" aria-valuenow={percentage} aria-valuetext={t.results.roadmapProgress(completed, total)}>
        <i style={{ width: `${percentage}%` }} />
      </div>
      <p>{t.review.manualProgress}</p>
      {dependencies}
    </section>
    {fromRejections.length > 0 && <section className={styles.rejectionPanel} aria-labelledby="learning-rejections-title">
      <h3 id="learning-rejections-title">{t.applications.planTitle}</h3>
      <p>{t.applications.planNote}</p>
      <ul>{fromRejections.map(item => <li key={`${item.cat}::${item.skill}`}>
        <button type="button" onClick={() => showSkill(item)}>{formatSkill(item.skill)}</button>
        <span>{t.applications.missingCount(rejectionsOf(item.skill))}</span>
      </li>)}</ul>
      <a href="/#applications">{t.applications.planLink} →</a>
    </section>}
    <div className={styles.planToolbar}>
      {filters}
      <button type="button" className={styles.secondaryAction} aria-pressed={reorder} onClick={() => setReorder(on => !on)}>{reorder ? t.review.reorderDone : t.review.reorder}</button>
    </div>
    {reorder && <p className={styles.dragHint}>{t.results.dragHint} {t.review.keyboardReorder}</p>}
    {!total && <p className={styles.courseEmptyState}>{t.review.learningEmpty}</p>}
    <div className={styles.roadmap}>
      {entries.map(([cat, skills], categoryIndex) => {
        const isOpen = openCats.has(cat)
        const doneCount = skills.filter(item => doneSkills.has(`${cat}::${item.skill}`)).length
        const category = { type: 'category', cat }
        const contentId = `learning-category-${encodeURIComponent(cat)}`
        return <section key={cat} data-category={cat} className={`${styles.roadmapCat} ${dragClass(category)}`} {...dragProps(category)}>
          <div className={styles.roadmapCategoryHeader}>
            {reorder && <ReorderControls name={catLabel(cat)} previous={entries[categoryIndex - 1]?.[0]} next={entries[categoryIndex + 1]?.[0]} onMove={target => onMoveCategory(cat, target)} t={t} />}
            <h3><button type="button" className={styles.catHeader} onClick={() => onToggleCategory(cat)} aria-expanded={isOpen} aria-controls={contentId}>
              <span className={styles.catName}>{catLabel(cat)}</span>
              <span className={styles.catCount}>{doneCount} / {skills.length}</span>
              <svg className={styles.disclosureChevron} width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg>
            </button></h3>
          </div>
          {isOpen && <div id={contentId} className={styles.skillList}>
            {skills.map((item, index) => {
              const isDone = doneSkills.has(`${cat}::${item.skill}`)
              const skillDrag = { type: 'skill', cat, skill: item.skill }
              const sameStatus = neighbor => neighbor && doneSkills.has(`${cat}::${neighbor.skill}`) === isDone ? neighbor.skill : null
              return <div key={item.skill} data-skill={item.skill} className={`${styles.skillItemWrap} ${dragClass(skillDrag)}`} {...dragProps(skillDrag)}>
                {isDone && (index === 0 || !doneSkills.has(`${cat}::${skills[index - 1].skill}`)) && <div className={styles.completedDivider}>{t.results.completedSteps}</div>}
                <div className={`${styles.skillItem} ${isDone ? styles.roadmapSkillDone : ''}`}>
                  <div className={styles.skillTopRow}>
                    {reorder && <ReorderControls name={formatSkill(item.skill)} previous={sameStatus(skills[index - 1])} next={sameStatus(skills[index + 1])} onMove={target => onMoveSkill(cat, item.skill, target)} t={t} />}
                    <label className={styles.skillCompletion}><input type="checkbox" aria-label={formatSkill(item.skill)} checked={isDone} onChange={() => onToggleSkill(cat, item.skill)} /><span className={styles.skillName}>{formatSkill(item.skill)}</span></label>
                    {!isDone && demandOf(item.skill) && <span className={styles.skillDemandMeta}>{t.shell.planDemand(Math.round(demandOf(item.skill).share * 100))}{demandOf(item.skill).unlocks > 0 && ` · ${t.shell.onlyGap(demandOf(item.skill).unlocks)}`}</span>}
                    {!isDone && rejectionsOf(item.skill) > 0 && <span className={styles.skillRejectionMeta}>{t.applications.planBadge(rejectionsOf(item.skill))}</span>}
                    {isDone && <span className={styles.roadmapStatus}>{t.review.selfMarked}</span>}
                  </div>
                  {!isDone && String(item.skill).toLowerCase() === 'sql' && <a className={styles.practiceRow} href="/learn" onClick={() => track('course_opened', 'results', 'CareerFlow')}>
                    <span className={styles.practiceTitle}>{t.shell.practiceSql}</span>
                    <span className={styles.courseMeta}>{t.shell.practiceMeta}</span>
                    <span className={styles.courseOpen}>{t.shell.practiceOpen} →</span>
                  </a>}
                  {!isDone && String(item.skill).toLowerCase() === 'python' && <a className={styles.practiceRow} href="/learn/python" onClick={() => track('course_opened', 'results', 'CareerFlow')}>
                    <span className={styles.practiceTitle}>{t.shell.practicePython}</span>
                    <span className={styles.courseMeta}>{t.shell.practiceMeta}</span>
                    <span className={styles.courseOpen}>{t.shell.practiceOpen} →</span>
                  </a>}
                  {!isDone && renderCourses(item, cat)}
                </div>
              </div>
            })}
          </div>}
        </section>
      })}
    </div>
    <p className={styles.methodNote}>{t.review.roadmapNote}</p>
    {advisor}
  </section>
}
