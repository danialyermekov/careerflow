import { useState } from 'react'
import { useApp } from '../context/AppContext'

const TRACKER = ['track_application', 'update_application']
const SKILLS = ['mark_skills_done', 'prioritize_skills']

// Actions the assistant proposed. Nothing runs until the user presses the button; onRun returns false
// when the action could not apply (for example, skills that are not in the open roadmap), or a promise
// of that for actions that call the API.
export default function AssistantActions({ actions, onRun, profLabel = name => name, formatSkill = skill => skill }) {
  const { t, link } = useApp()
  const text = t.experience.actions
  const [status, setStatus] = useState({})
  if (!actions?.length || !onRun) return null
  const describe = action => {
    const label = text[action.action]
    const name = action.profession ? profLabel(action.profession) : ''
    const vacancy = [action.title, action.company].filter(Boolean).join(' · ')
    const filters = Object.entries(action.filters || {}).map(([key, value]) => text.filterValues[key]?.[value]).filter(Boolean).join(', ')
    const reason = action.reason && t.applications.reasons[action.reason]
    const change = [action.status && t.applications.statuses[action.status], reason && `(${reason.toLowerCase()})`, action.note && `«${action.note}»`].filter(Boolean).join(' ')
    return label ? label(name, (action.skills || []).map(formatSkill).join(', '), { vacancy, filters, change }) : action.action
  }
  const run = async (action, index) => {
    setStatus(previous => ({ ...previous, [index]: 'running' }))
    let outcome
    try { outcome = await onRun(action) } catch { outcome = 'failed' }
    setStatus(previous => ({ ...previous, [index]: outcome === 'failed' ? 'failed' : outcome === false ? 'missing' : 'done' }))
  }
  const statusText = (action, value) => value === 'done' ? text.done : value === 'failed' ? text.failed
    : value === 'missing' ? (SKILLS.includes(action.action) ? text.notInRoadmap : text.notApplied) : text.dismissed
  return (
    <div className="assistantActions">
      {actions.map((action, index) => (
        <div key={index} className="assistantAction" role="group" aria-label={text.suggested}>
          <p><span>{text.suggested}</span>{describe(action)}</p>
          {status[index] && status[index] !== 'running'
            ? <p className="assistantActionStatus" role="status">{statusText(action, status[index])}
                {status[index] === 'done' && TRACKER.includes(action.action) && <> <a href={link('/#applications')}>{t.applications.planLink} →</a></>}</p>
            : <div className="assistantActionButtons">
                <button type="button" disabled={status[index] === 'running'} onClick={() => run(action, index)}>{status[index] === 'running' ? text.running : text.confirm}</button>
                <button type="button" className="assistantActionDismiss" onClick={() => setStatus(previous => ({ ...previous, [index]: 'dismissed' }))}>{text.dismiss}</button>
              </div>}
        </div>
      ))}
    </div>
  )
}
