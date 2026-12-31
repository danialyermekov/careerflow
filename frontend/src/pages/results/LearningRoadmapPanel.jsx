import { useState } from 'react'
import { useAuth } from '../../context/AuthContext'
import { pageLink } from '../../data/seoLocalized'
import { track } from '../../utils/usage'
import { useApplications } from '../../utils/useApplications'
import { formatDay } from '../../components/MarketChart'
import { PRACTICE_PASS, PRACTICE_TASKS, solvedTasks } from '../../utils/practiceProgress'
import styles from '../Results.module.css'

// Plan steps and vacancy skills spell some names differently ("powerbi" / "power bi"), so compare without separators.
const skillKey = skill => String(skill).toLowerCase().replace(/[\s._-]+/g, '')

// The plan's steps in the order of the learning path; skills asked to come first lead, and steps the path does
// not know keep their group order after it.
export function orderSteps(entries, pathSteps, priority = []) {
  const items = entries.flatMap(([cat, skills]) => skills.map(item => ({ cat, item })))
  const first = new Map(priority.map((skill, index) => [skillKey(skill), index]))
  const position = new Map((pathSteps || []).map((step, index) => [skillKey(step.skill), index]))
  const stepOf = new Map((pathSteps || []).map(step => [skillKey(step.skill), step]))
  const rank = entry => [first.get(skillKey(entry.item.skill)) ?? Infinity, position.get(skillKey(entry.item.skill)) ?? Infinity, entry.index]
  return items
    .map((entry, index) => ({ ...entry, step: stepOf.get(skillKey(entry.item.skill)) || null, index }))
    .sort((a, b) => {
      const [x, y] = [rank(a), rank(b)]
      return (x[0] - y[0]) || (x[1] - y[1]) || (x[2] - y[2])
    })
}

// What a step gives, in one line: the vacancies it opens or, when it opens none, how often it is asked and is the last gap;
// then its hours. "+1" next to "the only gap in 2" reads as a contradiction: a gain counts vacancies with one skill missing at most.
export function stepMeta(step, demand, t, { first = false } = {}) {
  const parts = []
  if (step?.gain > 0) {
    parts.push(step.ready_after != null
      ? (first ? t.plan.readyAfterFirst : t.plan.readyAfterLater)(step.ready_after)
      : t.plan.gain(step.gain))
  }
  const share = step ? step.share : demand?.share
  if (!(step?.gain > 0) && share > 0) parts.push(t.plan.share(Math.round(share * 100)))
  const unlocks = step ? step.unlocks : demand?.unlocks
  if (!(step?.gain > 0) && unlocks > 0) parts.push(t.shell.onlyGap(unlocks))
  if (step?.hours) parts.push(t.plan.hours(step.hours, step.hours_estimated))
  return parts.join(' · ')
}

export const PACE_OPTIONS = [3, 5, 10]
const localDay = date => [date.getFullYear(), date.getMonth() + 1, date.getDate()].map(part => String(part).padStart(2, '0')).join('-')

// The day each open step should be done by when the learner studies `weeklyHours` a week from `today`; null when
// a step's hours are unknown (no learning path), since a date would then be a guess.
export function stepDates(open, weeklyHours, today = new Date()) {
  if (!weeklyHours || !open.length || open.some(entry => !entry.step?.hours)) return null
  let hours = 0
  return new Map(open.map(entry => {
    hours += entry.step.hours
    const day = new Date(today)
    day.setDate(day.getDate() + Math.ceil(hours / weeklyHours * 7))
    return [entry, localDay(day)]
  }))
}

// SQL and Python steps link the practice tasks; once most of them are solved here, the plan offers to mark the step.
function Practice({ skill, done, onMark, t, lang }) {
  const name = String(skill).toLowerCase()
  if (!PRACTICE_TASKS[name]) return null
  const total = PRACTICE_TASKS[name]
  const solved = Math.min(solvedTasks(name), total)
  const passed = solved >= Math.ceil(total * PRACTICE_PASS)
  return <div className={styles.practiceBlock}>
    <a className={styles.practiceRow} href={pageLink(name === 'sql' ? '/learn' : '/learn/python', lang)} onClick={() => track('course_opened', 'results', 'CareerFlow')}>
      <span className={styles.practiceTitle}>{name === 'sql' ? t.shell.practiceSql : t.shell.practicePython}</span>
      <span className={styles.courseMeta}>{solved > 0 ? t.plan.practiceSolved(solved, total) : t.shell.practiceMeta(total)}</span>
      <span className={styles.courseOpen}>{solved > 0 ? t.plan.practiceContinue : t.shell.practiceOpen} →</span>
    </a>
    {passed && !done && onMark && <p className={styles.practicePassed}>
      {t.plan.practicePassed}{' '}
      <button type="button" className={styles.inlineLink} onClick={onMark}>{t.plan.practiceMark}</button>
    </p>}
  </div>
}

export default function LearningRoadmapPanel({ profession, entries, total, completed, doneSkills, onToggleSkill, t, formatSkill,
  demand, fallbackNotice, dependencies, filters, renderCourses, advisor, showRejections = true, path, impact, onShowVacancies, covered = false, priority,
  lang = 'en', weeklyHours = null, onWeeklyHours, remind = null, project = null, onAddSkills = null }) {
  const [view, setView] = useState('steps')
  const percentage = total ? Math.round(completed / total * 100) : 0
  const demandOf = skill => (demand || []).find(row => skillKey(row.skill) === skillKey(skill))
  // Skills the user's rejected applications required and their latest analysis lacks (application tracker).
  const { user } = useAuth()
  // The demo is someone else's profile, so the user's rejections are not compared with it.
  const { summary } = useApplications(showRejections ? user?.id : undefined)
  const rejections = new Map((summary?.missing_in_rejections || []).map(row => [skillKey(row.skill), row.rejections]))
  const rejectionsOf = skill => rejections.get(skillKey(skill)) || 0

  const pathData = path?.data
  const steps = orderSteps(entries, pathData?.steps, priority)
  const isDone = ({ cat, item }) => doneSkills.has(`${cat}::${item.skill}`)
  const open = steps.filter(entry => !isDone(entry))
  const done = steps.filter(isDone)
  const [next, ...later] = open
  const numberOf = new Map(steps.map((entry, index) => [entry, index + 1]))
  const totalHours = steps.reduce((sum, entry) => sum + (entry.step?.hours || 0), 0)
  const lastReady = pathData?.steps?.length ? pathData.steps[pathData.steps.length - 1].ready_after : null
  const latestCourseCheck = steps.flatMap(entry => entry.item.courses || [])
    .map(course => course.checked_at)
    .filter(Boolean)
    .sort()
    .pop() || null
  const dates = stepDates(open, weeklyHours)
  const dueOf = entry => dates?.get(entry) ? t.plan.dueBy(formatDay(dates.get(entry), lang)) : null

  const fromRejections = open.filter(({ item }) => rejectionsOf(item.skill))
    .sort((a, b) => rejectionsOf(b.item.skill) - rejectionsOf(a.item.skill))
  const showSkill = skill => setTimeout(() => document.querySelector(`[data-skill="${CSS.escape(skill)}"]`)
    ?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 0)

  const checkbox = entry => <label className={styles.skillCompletion}>
    <input type="checkbox" aria-label={formatSkill(entry.item.skill)} checked={isDone(entry)}
      onChange={() => onToggleSkill(entry.cat, entry.item.skill)} />
    {/* The checkbox has the name already: a screen reader would read it twice. */}
    <span className={styles.skillName} aria-hidden="true">{formatSkill(entry.item.skill)}</span>
  </label>
  const badges = entry => <>
    {rejectionsOf(entry.item.skill) > 0 && <span className={styles.skillRejectionMeta}>{t.applications.planBadge(rejectionsOf(entry.item.skill))}</span>}
    {dueOf(entry) && <span className={styles.planDue}>{dueOf(entry)}</span>}
  </>

  const showDepsToggle = total > 0 && Boolean(dependencies)
  const activeView = showDepsToggle ? view : 'steps'

  return <section className={styles.learningPanel} aria-labelledby="learning-roadmap-title">
    <header className={styles.roadmapOverview}>
      <div className={styles.roadmapOverviewHead}>
        <div>
          <h2 id="learning-roadmap-title" className={styles.roadmapHint}>{onAddSkills ? t.plan.zeroTitle(profession) : t.plan.title(profession)}</h2>
          <p>{covered && !total ? t.plan.covered : <>{onAddSkills && `${t.plan.zeroText} `}{t.plan.method}</>}</p>
          {onAddSkills && <button type="button" className={styles.planAddSkills} onClick={onAddSkills}>{t.review.addSkills}</button>}
        </div>
        {showDepsToggle && <div className={styles.roadmapViewToggle} role="group" aria-label={t.plan.moreTools}>
          <button type="button" aria-pressed={activeView === 'steps'} onClick={() => setView('steps')}>{t.plan.viewSteps}</button>
          <button type="button" aria-pressed={activeView === 'dependencies'} onClick={() => setView('dependencies')}>{t.plan.viewDependencies}</button>
        </div>}
      </div>
    </header>
    {fallbackNotice && <p className={styles.methodNote}>{fallbackNotice}</p>}

    {total > 0 && <section className={styles.roadmapProgressPanel} aria-label={t.review.manualProgress}>
      <div className={styles.roadmapProgressHeading}>
        <strong>{t.results.roadmapProgress(completed, total)} · {t.plan.stepsLeft(total - completed)}</strong>
        <span>{percentage}%</span>
      </div>
      <div className={styles.roadmapProgressTrack} role="progressbar" aria-label={t.review.manualProgress} aria-valuemin="0" aria-valuemax="100" aria-valuenow={percentage} aria-valuetext={t.results.roadmapProgress(completed, total)}>
        <i style={{ width: `${percentage}%` }} />
      </div>
      {path?.loading && <p>{t.plan.loading}</p>}
      {pathData && pathData.total > 0 && lastReady != null && <p className={styles.planSummary}>
        {t.plan.summary(pathData.ready_before, lastReady, pathData.total)}{totalHours > 0 && ` ${t.plan.totalHours(totalHours)}`}
        <small>{t.plan.readyNote}</small>
      </p>}
      {path?.error && <p>{t.plan.unordered}</p>}
      {done.length > 0 && <p className={styles.planImpact} role="status">
        {impact?.loading && !impact?.data ? t.plan.impactLoading : impact?.data?.ready_vacancies_after != null && <>
          {t.plan.impact(impact.data.ready_vacancies_before, impact.data.ready_vacancies_after)}
          {impact.data.rank_before && impact.data.rank_after ? t.plan.impactRank(impact.data.rank_before, impact.data.rank_after, impact.data.total_professions) : ''}
          {onShowVacancies && <> <button type="button" className={styles.inlineLink} onClick={onShowVacancies}>{t.plan.seeVacancies} →</button></>}
        </>}
      </p>}
      {onWeeklyHours && open.length > 0 && <div className={styles.planPace}>
        <label>
          <span>{t.plan.paceLabel}</span>
          <select value={weeklyHours || ''} onChange={event => onWeeklyHours(event.target.value ? Number(event.target.value) : null)}>
            <option value="">{t.plan.paceNone}</option>
            {PACE_OPTIONS.map(hours => <option key={hours} value={hours}>{t.plan.paceOption(hours)}</option>)}
          </select>
        </label>
        {dates && <p>{t.plan.finishBy(formatDay(dates.get(open[open.length - 1]), lang))}</p>}
        {remind && <div className={styles.planRemind}>
          <label>
            <input type="checkbox" checked={remind.on} onChange={event => remind.set(event.target.checked)} />
            <span>{t.plan.remind}</span>
          </label>
          <small>{t.plan.remindNote} <a href={pageLink('/#applications', lang)}>{t.plan.remindLink} →</a></small>
        </div>}
      </div>}
    </section>}

    {activeView === 'dependencies' ? dependencies : <>
      {fromRejections.length > 0 && <section className={styles.rejectionPanel} aria-labelledby="learning-rejections-title">
        <h3 id="learning-rejections-title">{t.applications.planTitle}</h3>
        <p>{t.applications.planNote}</p>
        <ul>{fromRejections.map(({ cat, item }) => <li key={`${cat}::${item.skill}`}>
          <button type="button" onClick={() => showSkill(item.skill)}>{formatSkill(item.skill)}</button>
          <span>{t.applications.missingCount(rejectionsOf(item.skill))}</span>
        </li>)}</ul>
        <a href={pageLink('/#applications', lang)}>{t.applications.planLink} →</a>
      </section>}

      {total > 0 && filters}

      {!total && !covered && <p className={styles.courseEmptyState}>{t.review.learningEmpty}</p>}
      {!total && covered && onShowVacancies && <button type="button" className={styles.planVacancies} onClick={onShowVacancies}>{t.shell.seeVacancies}</button>}
      {total > 0 && !next && <p className={styles.planAllDone}>{t.plan.allDone}{onShowVacancies && <> <button type="button" className={styles.inlineLink} onClick={onShowVacancies}>{t.plan.seeVacancies} →</button></>}</p>}

      {next && <section className={styles.planNow} aria-labelledby="plan-now-title" data-skill={next.item.skill}>
        <p className={styles.planNowLabel}>{t.plan.now} · {t.plan.stepOf(numberOf.get(next), steps.length)}</p>
        <div className={styles.skillTopRow}>
          <h3 id="plan-now-title" className={styles.planNowTitle}>{checkbox(next)}</h3>
          {badges(next)}
        </div>
        <p className={styles.planStepMeta}>{stepMeta(next.step, demandOf(next.item.skill), t, { first: done.length === 0 })}</p>
        <Practice skill={next.item.skill} t={t} lang={lang} done={isDone(next)} onMark={() => onToggleSkill(next.cat, next.item.skill)} />
        {renderCourses(next.item, next.cat)}
      </section>}

      {later.length > 0 && <ol className={styles.planSteps}>
        {later.map(entry => <li key={`${entry.cat}::${entry.item.skill}`} data-skill={entry.item.skill} className={styles.planStep}>
          <span className={styles.planStepNumber} aria-hidden="true">{numberOf.get(entry)}</span>
          <div className={styles.planStepBody}>
            <div className={styles.skillTopRow}>{checkbox(entry)}{badges(entry)}</div>
            <p className={styles.planStepMeta}>{stepMeta(entry.step, demandOf(entry.item.skill), t, { first: false })}</p>
            <Practice skill={entry.item.skill} t={t} lang={lang} done={isDone(entry)} onMark={() => onToggleSkill(entry.cat, entry.item.skill)} />
            {renderCourses(entry.item, entry.cat)}
          </div>
        </li>)}
      </ol>}

      {project && total > 0 && <section className={styles.planProject} aria-labelledby="plan-project-title">
        <p className={styles.planNowLabel}>{t.plan.projectLabel}</p>
        <h3 id="plan-project-title">{project.title}</h3>
        <p>{project.brief}</p>
        <p className={styles.planStepMeta}>{t.plan.projectSkills}: {project.skills.map(formatSkill).join(', ')}</p>
        <small>{t.plan.projectNote}</small>
      </section>}

      {done.length > 0 && <section className={styles.planDone} aria-labelledby="plan-done-title">
        <h3 id="plan-done-title">{t.plan.completedTitle}</h3>
        <ul>{done.map(entry => <li key={`${entry.cat}::${entry.item.skill}`} data-skill={entry.item.skill} className={styles.roadmapSkillDone}>
          {checkbox(entry)}<span className={styles.roadmapStatus}>{t.review.selfMarked}</span>
        </li>)}</ul>
      </section>}
    </>}
    {(total > 0 || !covered) && <p className={styles.methodNote} data-course-links-footer>
      {t.review.roadmapNote}{latestCourseCheck && ` ${t.results.courseChecked(formatDay(latestCourseCheck, lang))}.`}
    </p>}
    {advisor}
  </section>
}
