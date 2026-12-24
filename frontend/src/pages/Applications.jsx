import { useEffect, useState } from 'react'
import { useApp } from '../context/AppContext'
import { useAuth } from '../context/AuthContext'
import { EmptyState, ErrorState } from '../components/DataState'
import { SkeletonLines } from '../components/Skeleton'
import { formatCount, formatDay } from '../components/MarketChart'
import { skillLabel } from '../components/VacancyMatches'
import { changeApplication, loadApplications, removeApplication, trackApplication, useApplications } from '../utils/useApplications'
import { deleteTelegramLink, getTelegramLink, importVacancy, startTelegramLink } from '../utils/api'
import { Login } from './Account'
import styles from './Applications.module.css'

const STATUSES = ['applied', 'interview', 'offer', 'rejected', 'no_response']
const REASONS = ['', 'skills', 'experience', 'english', 'other', 'unknown']
const SOURCE_NAMES = { hh: 'hh.kz', himalayas: 'Himalayas', remoteok: 'Remote OK', freehire: 'freehire.me' }
const siteOf = url => { try { return new URL(url).hostname.replace(/^www\./, '') } catch { return '' } }

const day = (value, lang) => value ? formatDay(value.slice(0, 10), lang, { day: 'numeric', month: 'short' }) : ''

export default function Applications() {
  const { t, lang } = useApp()
  const { user } = useAuth()
  const text = t.applications
  const { status, items, summary } = useApplications(user?.id)
  if (!user) return <Login />
  const percent = summary?.answer_rate == null ? '—' : `${Math.round(summary.answer_rate * 100)}%`
  return <main id="main" className={styles.page}>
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
    {!!items.length && <TelegramReminders text={text.telegram} />}
    <AddForm text={text} lang={lang} />
  </main>
}

// Links a Telegram chat to the account: the bot opens with a one-time code and the user presses Start there.
function TelegramReminders({ text }) {
  const [link, setLink] = useState(null)
  const [phase, setPhase] = useState('idle')
  // The bot link and the same command typed by hand: Telegram shows no Start button in a chat already started.
  const [manual, setManual] = useState(null)
  const [copied, setCopied] = useState(false)
  const check = async () => {
    try {
      const next = await getTelegramLink()
      setLink(next)
      return next
    } catch { return null }
  }
  useEffect(() => { check() }, [])
  useEffect(() => {
    if (phase !== 'waiting' && phase !== 'notYet') return undefined
    const onFocus = () => check().then(next => next?.linked && setPhase('idle'))
    window.addEventListener('focus', onFocus)
    return () => window.removeEventListener('focus', onFocus)
  }, [phase])
  if (!link?.available) return null
  const connect = async () => {
    // Opened before the request, so the browser treats it as the click's own window and does not block it.
    const tab = window.open('', '_blank')
    setPhase('opening')
    try {
      const { url } = await startTelegramLink()
      const start = new URL(url).searchParams.get('start')
      setManual(start ? { url, command: `/start ${start}` } : null)
      setCopied(false)
      if (tab) { tab.opener = null; tab.location.href = url } else window.location.href = url
      setPhase('waiting')
    } catch { tab?.close(); setPhase('error') }
  }
  const confirm = async () => {
    const next = await check()
    setPhase(next?.linked ? 'idle' : 'notYet')
  }
  const disconnect = async () => {
    try { await deleteTelegramLink(); setLink({ ...link, linked: false }); setPhase('idle') } catch { setPhase('error') }
  }
  return <section className={styles.card} aria-labelledby="applications-telegram">
    <h2 id="applications-telegram">{text.title}</h2>
    {link.linked
      ? <div className={styles.telegramRow}>
          <p>{text.linked}</p>
          <button type="button" className={styles.secondary} onClick={disconnect}>{text.disconnect}</button>
        </div>
      : <>
          <p className={styles.muted}>{text.note} {text.privacy}</p>
          <div className={styles.telegramRow}>
            {phase === 'waiting' || phase === 'notYet'
              ? <button type="button" className={styles.primary} onClick={confirm}>{text.check}</button>
              : <button type="button" className={styles.primary} disabled={phase === 'opening'} onClick={connect}>
                  {phase === 'opening' ? text.connecting : text.connect}</button>}
            {(phase === 'waiting' || phase === 'notYet') && <p className={styles.muted} role="status">{phase === 'waiting' ? text.waiting : text.notYet}</p>}
          </div>
          {manual && (phase === 'waiting' || phase === 'notYet') && <div className={styles.telegramManual}>
            <p className={styles.muted}>{text.manual}</p>
            <div className={styles.telegramRow}>
              <code>{manual.command}</code>
              <button type="button" className={styles.secondary} onClick={() => navigator.clipboard?.writeText(manual.command)
                .then(() => setCopied(true)).catch(() => {})}>{copied ? text.copied : text.copy}</button>
              <a href={manual.url} target="_blank" rel="noopener noreferrer">{text.openBot}</a>
            </div>
          </div>}
        </>}
    {phase === 'error' && <p className={styles.error} role="alert">{text.error}</p>}
  </section>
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
  const [noteOpen, setNoteOpen] = useState(Boolean(item.note))
  const [descOpen, setDescOpen] = useState(false)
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
  const origin = item.source ? SOURCE_NAMES[item.source] || item.source : siteOf(item.url) || text.manual
  const history = item.history.length > 1 ? item.history.map(event => `${text.statuses[event.status] || event.status} ${day(event.at, lang)}`).join(' → ') : ''
  const id = `application-${item.id}`
  return <li className={styles.row} aria-busy={busy || undefined}>
    <div className={styles.main}>
      {item.url
        ? <a className={styles.title} href={item.url} target="_blank" rel="noopener noreferrer">{item.title}</a>
        : <span className={styles.title}>{item.title}</span>}
      <p className={styles.meta}>{[item.company, origin, item.published_at && text.published(day(item.published_at, lang)),
        text.appliedOn(day(item.created_at, lang))].filter(Boolean).join(' · ')}</p>
      {item.skills.length > 0 && <ul className={styles.tags} aria-label={text.skillsLabel}>
        {item.skills.map(skill => <li key={skill}>{skillLabel(skill)}</li>)}</ul>}
      {history && <p className={styles.history}>{history}</p>}
      <div className={styles.rowToggleBar}>
        {item.description && <button type="button" className={styles.rowToggleBtn} aria-expanded={descOpen} onClick={() => setDescOpen(open => !open)}>
          {text.description}
        </button>}
        <button type="button" className={styles.rowToggleBtn} aria-expanded={noteOpen} onClick={() => setNoteOpen(open => !open)}>
          {text.note}
        </button>
      </div>
      {item.description && descOpen && <div className={styles.noteBox}>
        <p className={styles.description}>{item.description}</p>
      </div>}
      {noteOpen && <div className={styles.noteBox}>
        <label className={styles.visuallyHidden} htmlFor={`${id}-note`}>{text.note}</label>
        <textarea id={`${id}-note`} value={note} maxLength={2000} rows={2} placeholder={text.notePlaceholder}
          onChange={event => setNote(event.target.value)} />
        <button type="button" className={styles.secondary} disabled={busy || note === (item.note || '')}
          onClick={() => save({ note })}>{text.saveNote}</button>
      </div>}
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

const BLANK = { title: '', company: '', url: '' }
const LINK = /^https?:\/\/\S+$/

function AddForm({ text, lang }) {
  const [form, setForm] = useState(BLANK)
  // What the server read from the link; kept while the link in the form is the one it was read from.
  const [found, setFound] = useState(null)
  const [foundDescOpen, setFoundDescOpen] = useState(true)
  const [status, setStatus] = useState('idle')
  const read = async event => {
    event.preventDefault()
    const url = form.url.trim()
    if (!LINK.test(url)) return
    setStatus('reading')
    try {
      const data = await importVacancy(url)
      setFound(data)
      setForm({ title: data.title || '', company: data.company || '', url: data.url || url })
      setStatus('idle')
    } catch { setFound(null); setStatus('readError') }
  }
  const submit = async event => {
    event.preventDefault()
    const title = form.title.trim(), company = form.company.trim(), url = form.url.trim()
    if (!title) return
    const details = found && found.url === url ? found : null
    setStatus('saving')
    try {
      await trackApplication(details?.source && details.title === title
        ? { source: details.source, source_id: details.source_id, ...(details.description ? { description: details.description } : {}) }
        : { title, ...(company ? { company } : {}), ...(LINK.test(url) ? { url } : {}),
            ...(details ? { skills: details.skills, ...(details.description ? { description: details.description } : {}),
              ...(details.published_at ? { published_at: details.published_at } : {}) } : {}) })
      setForm(BLANK); setFound(null)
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
    <form className={styles.importForm} onSubmit={read}>
      {field('url', 'url')}
      <button type="submit" className={styles.secondary} disabled={status === 'reading' || !LINK.test(form.url.trim())}>
        {status === 'reading' ? text.importing : text.importButton}
      </button>
    </form>
    {status === 'readError' && <p className={styles.error} role="alert">{text.importError}</p>}
    {found && found.url === form.url.trim() && <div className={styles.found}>
      <p className={styles.muted}>{[text.importedFrom(found.site), found.published_at && text.published(day(found.published_at, lang))].filter(Boolean).join(' · ')}</p>
      {found.skills.length > 0 && <ul className={styles.tags} aria-label={text.skillsLabel}>
        {found.skills.map(skill => <li key={skill}>{skillLabel(skill)}</li>)}</ul>}
      {found.description && <div className={styles.noteBox}>
        <button type="button" className={styles.rowToggleBtn} aria-expanded={foundDescOpen} onClick={() => setFoundDescOpen(open => !open)}>
          {text.description}
        </button>
        {foundDescOpen && <p className={styles.description}>{found.description}</p>}
      </div>}
    </div>}
    <form className={styles.form} onSubmit={submit}>
      {field('title', 'text', true)}
      {field('company')}
      <button type="submit" className={styles.primary} disabled={status === 'saving' || !form.title.trim()}>
        {status === 'saving' ? text.adding : text.add}
      </button>
    </form>
    {status === 'error' && <p className={styles.error} role="alert">{text.saveError}</p>}
  </section>
}
