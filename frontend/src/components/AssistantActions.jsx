import { useState } from 'react'
import { useApp } from '../context/AppContext'

// Actions the assistant proposed. Nothing runs until the user presses the button; onRun returns false
// when the action could not apply (for example, skills that are not in the open roadmap).
export default function AssistantActions({ actions, onRun, profLabel = name => name, formatSkill = skill => skill }) {
  const { t } = useApp()
  const text = t.experience.actions
  const [status, setStatus] = useState({})
  if (!actions?.length || !onRun) return null
  const describe = action => {
    const label = text[action.action]
    const name = action.profession ? profLabel(action.profession) : ''
    return label ? label(name, (action.skills || []).map(formatSkill).join(', ')) : action.action
  }
  return (
    <div className="assistantActions">
      {actions.map((action, index) => (
        <div key={index} className="assistantAction" role="group" aria-label={text.suggested}>
          <p><span>{text.suggested}</span>{describe(action)}</p>
          {status[index]
            ? <p className="assistantActionStatus" role="status">{status[index] === 'done' ? text.done : status[index] === 'missing' ? text.notInRoadmap : text.dismissed}</p>
            : <div className="assistantActionButtons">
                <button type="button" onClick={() => setStatus(previous => ({ ...previous, [index]: onRun(action) === false ? 'missing' : 'done' }))}>{text.confirm}</button>
                <button type="button" className="assistantActionDismiss" onClick={() => setStatus(previous => ({ ...previous, [index]: 'dismissed' }))}>{text.dismiss}</button>
              </div>}
        </div>
      ))}
    </div>
  )
}
