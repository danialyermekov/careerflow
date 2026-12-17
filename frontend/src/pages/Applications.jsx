import { useState } from 'react'
import { useApp } from '../context/AppContext'
import { useAuth } from '../context/AuthContext'
import { EmptyState, ErrorState } from '../components/DataState'
import { SkeletonLines } from '../components/Skeleton'
import { formatCount, formatDay } from '../components/MarketChart'
import { skillLabel } from '../components/VacancyMatches'
import { changeApplication, loadApplications, removeApplication, trackApplication, useApplications } from '../utils/useApplications'
import { Login } from './Account'
import styles from './Applications.module.css'

const STATUSES = ['applied', 'interview', 'offer', 'rejected', 'no_response']
const REASONS = ['', 'skills', 'experience', 'english', 'other', 'unknown']
const SOURCE_NAMES = { hh: 'hh.kz', himalayas: 'Himalayas', remoteok: 'Remote OK', freehire: 'freehire.me' }

const day = (value, lang) => value ? formatDay(value.slice(0, 10), lang, { day: 'numeric', month: 'short' }) : ''

export default function Applications() {
  const { t, lang } = useApp()
  const { user } = useAuth()
  const text = t.applications
  const { status, items, summary } = useApplications(user?.id)
  if (!user) return <Login />
  const percent = summary?.answer_rate == null ? '—' : `${Math.round(summary.answer_rate * 100)}%`
  return <main className={styles.page}>
    <header className={styles.header}>
      <h1>{text.title}</h1>
      <p>{text.intro}</p>
    </header>
    {status === 'error' && !items.length && <ErrorState message={text.loadError} retryLabel={t.product.retry}
      onRetry={() => loadApplications(user.id, { force: true })} />}
    {status === 'loading' && !items.length && <SkeletonLines lines={4} label={t.shell.loading} />}
    {!!items.length && summary && <dl className={styles.stats}>
      <div><dt>{text.stats.total}</dt><dd>{formatCount(summary.total, lang)}</dd></div>
      <div><dt>{text.stats.answered}</dt><dd>{percent}</dd></div>
      <div><dt>{text.stats.interviews}</dt><dd>{formatCount(summary.reached.interview, lang)}</dd></div>
      <div><dt>{text.stats.offers}</dt><dd>{formatCount(summary.reached.offer, lang)}</dd></div>
    </dl>}
    {summary?.rejections_compared > 0 && <MissingSkills summary={summary} text={text} />}
    {status === 'ready' && !items.length && <EmptyState message={text.empty} actionLabel={text.openMarket} actionHref="/market" />}
    {!!items.length && <section className={styles.card} aria-labelledby="applications-list">
      <h2 id="applications-list" className={styles.visuallyHidden}>{text.title}</h2>
      <ul className={styles.list}>{items.map(item => <ApplicationRow key={item.id} item={item} text={text} lang={lang} />)}</ul>
    </section>}
    <AddForm text={text} />
  </main>
}

function MissingSkills({ summary, text }) {
  const skills = summary.missing_in_rejections
  return <section className={styles.card} aria-labelledby="applications-missing">
    <h2 id="applications-missing">{text.missingTitle}</h2>
    {!summary.has_profile_skills
      ? <p className={styles.muted}>{text.missingNeedsProfile}</p>
      : skills.length
        ? <>
          <ul className={styles.skills}>{skills.map(item => <li key={item.skill}>
            <span>{skillLabel(item.skill)}</span><span className={styles.muted}>{text.missingCount(item.rejections)}</span>
          </li>)}</ul>
          <p className={styles.muted}>{text.missingNote(summary.rejections_compared)}</p>
        </>
        : <p className={styles.muted}>{text.missingNone}</p>}
  </section>
}

function ApplicationRow({ item, text, lang }) {
  const [note, setNote] = useState(item.note || '')
  const [error, setError] = useState(false)
  const [busy, setBusy] = useState(false)
  const save = async changes => {
    setBusy(true); setError(false)
    try { await changeApplication(item.id, changes) } catch { setError(true) } finally { setBusy(false) }
  }
  const remove = async () => {
    if (!window.confirm(text.removeConfirm)) return
    setBusy(true); setError(false)
    try { await removeApplication(item.id) } catch { setError(true); setBusy(false) }
  }
  const origin = item.source ? SOURCE_NAMES[item.source] || item.source : text.manual
  const history = item.history.length > 1 ? item.history.map(event => `${text.statuses[event.status] || event.status} ${day(event.at, lang)}`).join(' → ') : ''
  const id = `application-${item.id}`
  return <li className={styles.row} aria-busy={busy || undefined}>
    <div className={styles.main}>
      {item.url
        ? <a className={styles.title} href={item.url} target="_blank" rel="noopener noreferrer">{item.title}</a>
        : <span className={styles.title}>{item.title}</span>}
      <p className={styles.meta}>{[item.company, origin, text.appliedOn(day(item.created_at, lang))].filter(Boolean).join(' · ')}</p>
      {history && <p className={styles.history}>{history}</p>}
      <details className={styles.noteBox} open={!!item.note || undefined}>
        <summary>{text.note}</summary>
        <label className={styles.visuallyHidden} htmlFor={`${id}-note`}>{text.note}</label>
        <textarea id={`${id}-note`} value={note} maxLength={2000} rows={2} placeholder={text.notePlaceholder}
          onChange={event => setNote(event.target.value)} />
        <button type="button" className={styles.secondary} disabled={busy || note === (item.note || '')}
          onClick={() => save({ note })}>{text.saveNote}</button>
      </details>
      {error && <p className={styles.error} role="alert">{text.saveError}</p>}
    </div>
    <div className={styles.controls}>
      <label>{text.statusLabel}
        <select value={item.status} disabled={busy} onChange={event => save({ status: event.target.value })}>
          {STATUSES.map(value => <option key={value} value={value}>{text.statuses[value]}</option>)}
        </select>
      </label>
      {item.status === 'rejected' && <label>{text.reasonLabel}
        <select value={item.reason || ''} disabled={busy} onChange={event => save({ reason: event.target.value || null })}>
          {REASONS.map(value => <option key={value} value={value}>{text.reasons[value]}</option>)}
        </select>
      </label>}
      <button type="button" className={styles.remove} disabled={busy} onClick={remove}>{text.remove}</button>
    </div>
  </li>
}

function AddForm({ text }) {
  const [form, setForm] = useState({ title: '', company: '', url: '' })
  const [status, setStatus] = useState('idle')
  const submit = async event => {
    event.preventDefault()
    if (!form.title.trim()) return
    setStatus('saving')
    try {
      await trackApplication({ title: form.title.trim(), ...(form.company.trim() ? { company: form.company.trim() } : {}),
        ...(form.url.trim() ? { url: form.url.trim() } : {}) })
      setForm({ title: '', company: '', url: '' })
      setStatus('idle')
    } catch { setStatus('error') }
  }
  const field = (name, type = 'text', required = false) => <label>{text.fields[name]}
    <input type={type} value={form[name]} required={required} maxLength={name === 'url' ? 2000 : name === 'title' ? 300 : 200}
      onChange={event => setForm(previous => ({ ...previous, [name]: event.target.value }))} />
  </label>
  return <section className={styles.card} aria-labelledby="applications-add">
    <h2 id="applications-add">{text.addTitle}</h2>
    <p className={styles.muted}>{text.addNote}</p>
    <form className={styles.form} onSubmit={submit}>
      {field('title', 'text', true)}
      {field('company')}
      {field('url', 'url')}
      <button type="submit" className={styles.primary} disabled={status === 'saving' || !form.title.trim()}>
        {status === 'saving' ? text.adding : text.add}
      </button>
    </form>
    {status === 'error' && <p className={styles.error} role="alert">{text.saveError}</p>}
  </section>
}
