import { useState } from 'react'
import { useApp } from '../context/AppContext'
import { useAuth } from '../context/AuthContext'
import { trackApplication, useApplications } from '../utils/useApplications'
import { track } from '../utils/usage'
import styles from './ApplyButton.module.css'

const rememberReturn = () => {
  if (!['#login', '#account'].includes(window.location.hash)) {
    sessionStorage.setItem('careerflow-auth-return', window.location.hash || window.location.pathname)
  }
}

// "Mark as applied" on a collected vacancy: adds it to the user's application tracker, then links there.
export default function ApplyButton({ job, place }) {
  const { t } = useApp()
  const { user } = useAuth()
  const text = t.applications.button
  const { items } = useApplications(user?.id)
  const [status, setStatus] = useState('idle')
  if (!job?.source || !job?.source_id) return null
  if (!user) return <a className={styles.signIn} href="/#login" onClick={rememberReturn}>{text.signIn}</a>
  const tracked = items.some(item => item.source === job.source && item.source_id === job.source_id)
  if (tracked) return <a className={styles.done} href="/#applications">{text.marked}</a>
  const mark = async () => {
    setStatus('saving')
    try {
      await trackApplication({ source: job.source, source_id: job.source_id })
      track('application_added', place, job.source)
      setStatus('idle')
    } catch { setStatus('error') }
  }
  return <button type="button" className={styles.button} disabled={status === 'saving'} aria-busy={status === 'saving' || undefined}
    onClick={mark}>{status === 'saving' ? text.saving : status === 'error' ? text.error : text.mark}</button>
}
