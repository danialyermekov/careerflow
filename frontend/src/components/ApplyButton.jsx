import { useState } from 'react'
import { useApp } from '../context/AppContext'
import { useAuth } from '../context/AuthContext'
import { trackApplication, useApplications } from '../utils/useApplications'
import { hasSameJob } from '../utils/sameJob'
import { rememberReturn } from '../utils/authReturn'
import { track } from '../utils/usage'
import styles from './ApplyButton.module.css'

// "Mark as applied" on a collected vacancy: adds it to the user's application tracker, then links there.
export default function ApplyButton({ job, place }) {
  const { t, link } = useApp()
  const { user } = useAuth()
  const text = t.applications.button
  const { items } = useApplications(user?.id)
  const [status, setStatus] = useState('idle')
  if (!job?.source || !job?.source_id) return null
  // The list says once above it that marking needs an account; a row keeps only the bookmark.
  if (!user) return <a className={styles.signIn} href={link('/#login')} title={text.signIn} onClick={() => rememberReturn()}>
    <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinejoin="round"><path d="M6 4h12v16l-6-4.5L6 20z" /></svg>
    <span className="visuallyHidden">{text.signIn}</span>
  </a>
  const tracked = items.some(item => item.source === job.source && item.source_id === job.source_id)
  if (tracked) return <a className={styles.done} href={link('/#applications')}>{text.marked}</a>
  const mark = async () => {
    setStatus('saving')
    try {
      await trackApplication({ source: job.source, source_id: job.source_id })
      track('application_added', place, job.source)
      setStatus('idle')
    } catch { setStatus('error') }
  }
  const button = <button type="button" className={styles.button} disabled={status === 'saving'} aria-busy={status === 'saving' || undefined}
    onClick={mark}>{status === 'saving' ? text.saving : status === 'error' ? text.error : text.mark}</button>
  if (!hasSameJob(items, job)) return button
  return <span className={styles.pair}><a className={styles.before} href={link('/#applications')} title={text.beforeHint}>{text.before}</a>{button}</span>
}
