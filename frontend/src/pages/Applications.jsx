import { useEffect, useRef, useState } from 'react'
import { useApp } from '../context/AppContext'
import { useAuth } from '../context/AuthContext'
import { EmptyState, ErrorState } from '../components/DataState'
import { SkeletonLines } from '../components/Skeleton'
import { formatCount, formatDay } from '../components/MarketChart'
import { skillLabel } from '../data/skillLabels'
import { changeApplication, loadApplications, removeApplication, trackApplication, useApplications } from '../utils/useApplications'
import { deleteTelegramLink, getTelegramLink, importVacancy, startTelegramLink } from '../utils/api'
import { Login } from './Account'
import styles from './Applications.module.css'
import { SOURCE_NAMES, sourceSite } from '../data/marketText'

const STATUSES = ['applied', 'interview', 'offer', 'rejected', 'no_response']
const REASONS = ['', 'skills', 'experience', 'english', 'other', 'unknown']
const siteOf = url => { try { return new URL(url).hostname.replace(/^www\./, '') } catch { return '' } }

const day = (value, lang) => value ? formatDay(value.slice(0, 10), lang, { day: 'numeric', month: 'short' }) : ''

export default function Applications() {
  const { t, lang, link } = useApp()
  const { user } = useAuth()
  const text = t.applications
  const { status, items, summary } = useApplications(user?.id, { refresh: true })
  if (!user) return <Login title={text.signInTitle} subtitle={text.intro} other={{ href: link('/market'), label: text.openMarket }} />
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
    {summary?.rejections_compared > 0 && <MissingSkills summary={summary} text={text} lang={lang} />}
    {status === 'ready' && !items.length && <EmptyState message={text.empty} actionLabel={text.openMarket} actionHref="/market" />}
    {!!items.length && <section className={styles.card} aria-labelledby="applications-list">
      <h2 id="applications-list" className={styles.visuallyHidden}>{text.title}</h2>
      <ul className={styles.list}>{items.map(item => <ApplicationRow key={item.id} item={item} userId={user.id} text={text} lang={lang} />)}</ul>
    </section>}
    <AddForm items={items} text={text} lang={lang} />
    {/* Without applications too: the plan and saved searches send people here to connect the chat or turn it off. */}
    <TelegramReminders text={text.telegram} />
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

function MissingSkills({ summary, text, lang }) {
  const skills = summary.missing_in_rejections
  return <section className={styles.card} aria-labelledby="applications-missing">
    <h2 id="applications-missing">{text.missingTitle}</h2>
    {!summary.has_profile_skills
      ? <p className={styles.muted}>{text.missingNeedsProfile}</p>
      : skills.length
        ? <>
          <ul className={styles.skills}>{skills.map(item => <li key={item.skill}>
            <span>{skillLabel(item.skill, lang)}</span><span className={styles.muted}>{text.missingCount(item.rejections)}</span>
          </li>)}</ul>
          <p className={styles.muted}>{text.missingNote(summary.rejections_compared)}</p>
        </>
        : <p className={styles.muted}>{text.missingNone}</p>}
  </section>
}

// A note is saved when the person leaves the field, the page or the site, so it is not lost without the button.
// `base` is the note the draft was written over: one saved elsewhere since then is shown instead of being replaced.
function useNote(item, userId) {
  const [note, setNote] = useState(item.note || '')
  const [status, setStatus] = useState('idle')
  const [other, setOther] = useState(null)
  const saved = item.note || ''
  const base = useRef(saved)
  const draft = useRef(null)
  draft.current = { note, dirty: note.trim() !== base.current.trim() }
  const sending = useRef(null)
  useEffect(() => {
    if (saved === base.current) return
    if (sending.current !== null && saved.trim() === sending.current.trim()) { base.current = saved; return } // the answer to our own
    const mine = draft.current.note.trim()
    if (!draft.current.dirty || mine === saved.trim()) setNote(saved)
    else { setOther(saved); setStatus('conflict') }
    base.current = saved
  }, [saved])
  const waiting = useRef(false)
  const save = (options, confirmed = false) => {
    const { note: value } = draft.current
    // A note changed elsewhere is replaced only by the button, once the person has seen it.
    if (value.trim() === (sending.current ?? base.current).trim() || (other !== null && !confirmed)) return
    // What was typed while the previous text is on its way goes after it, unless the page is closing.
    if (sending.current !== null && !options?.keepalive) { waiting.current = true; return }
    const was = sending.current ?? base.current
    sending.current = value
    setStatus('saving')
    changeApplication(item.id, { note: value, note_was: was }, options)
      .then(answer => { base.current = answer.note || ''; setOther(null); setStatus('saved') })
      .catch(error => {
        if (error?.status !== 409) { setStatus('error'); return undefined }
        waiting.current = false // what was typed since then waits for the person, who has not seen the other note yet
        setStatus('conflict')
        return loadApplications(userId, { force: true })
      })
      .finally(() => {
        sending.current = null
        if (waiting.current) { waiting.current = false; leave.current() }
      })
  }
  const leave = useRef(save)
  leave.current = save
  useEffect(() => {
    const onHide = () => leave.current({ keepalive: true })
    window.addEventListener('pagehide', onHide)
    return () => { window.removeEventListener('pagehide', onHide); leave.current({ keepalive: true }) }
  }, [])
  const change = value => { setNote(value); setStatus(current => current === 'conflict' ? current : 'idle') }
  return { note, change, save, status, other, dirty: draft.current.dirty }
}

function ApplicationRow({ item, userId, text, lang }) {
  const { note, change: setNote, save: saveNote, status: noteStatus, other, dirty } = useNote(item, userId)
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
  const origin = item.source ? sourceSite(item, SOURCE_NAMES) : siteOf(item.url) || text.manual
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
        {item.skills.map(skill => <li key={skill}>{skillLabel(skill, lang)}</li>)}</ul>}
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
          onChange={event => setNote(event.target.value)} onBlur={() => saveNote()} />
        {noteStatus === 'conflict' && other !== null && <div className={styles.error} role="alert">
          <p>{other ? text.noteChanged : text.noteRemoved}</p>
          {other && <p className={styles.description}>{other}</p>}
        </div>}
        <div className={styles.telegramRow}>
          <button type="button" className={styles.secondary} disabled={busy || !dirty || noteStatus === 'saving'}
            onClick={() => saveNote(undefined, true)}>{other !== null ? text.replaceNote : text.saveNote}</button>
          <span className={noteStatus === 'error' ? styles.error : styles.muted} role="status">
            {noteStatus === 'saved' && !dirty && text.noteSaved}{noteStatus === 'error' && text.saveError}</span>
        </div>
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
// A link copied without its https:// is still a link; null is text that is not one.
const linkOf = value => {
  const url = value.trim()
  if (/^https?:\/\/\S+$/i.test(url)) return url
  return /^[^\s/:@]+\.[^\s/:@.]{2,}(:\d+)?([/?#]\S*)?$/.test(url) ? `https://${url}` : null
}

function AddForm({ items, text, lang }) {
  const [form, setForm] = useState(BLANK)
  // What the server read from the link; kept while the link in the form is the one it was read from.
  const [found, setFound] = useState(null)
  const [foundDescOpen, setFoundDescOpen] = useState(true)
  const [status, setStatus] = useState('idle')
  const read = async event => {
    event.preventDefault()
    const url = linkOf(form.url)
    if (!url) return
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
    const title = form.title.trim(), company = form.company.trim(), url = linkOf(form.url)
    if (!title) return
    if (form.url.trim() && !url) { setStatus('linkError'); return }
    const details = found && found.url === url ? found : null
    setStatus('saving')
    const known = new Set(items.map(item => item.id))
    try {
      const added = await trackApplication(details?.source && details.title === title
        ? { source: details.source, source_id: details.source_id, ...(details.description ? { description: details.description } : {}) }
        : { title, ...(company ? { company } : {}), ...(url ? { url } : {}),
            ...(details ? { skills: details.skills, ...(details.description ? { description: details.description } : {}),
              ...(details.published_at ? { published_at: details.published_at } : {}) } : {}) })
      setForm(BLANK); setFound(null)
      setStatus(known.has(added.id) ? 'known' : 'idle')
    } catch { setStatus('error') }
  }
  const field = (name, required = false) => <label>{text.fields[name]}
    <input type="text" inputMode={name === 'url' ? 'url' : undefined} value={form[name]} required={required} maxLength={name === 'url' ? 2000 : name === 'title' ? 300 : 200}
      onChange={event => setForm(previous => ({ ...previous, [name]: event.target.value }))} />
  </label>
  return <section className={styles.card} aria-labelledby="applications-add">
    <h2 id="applications-add">{text.addTitle}</h2>
    <p className={styles.muted}>{text.addNote}</p>
    <form className={styles.importForm} onSubmit={read}>
      {field('url')}
      <button type="submit" className={styles.secondary} disabled={status === 'reading' || !linkOf(form.url)}>
        {status === 'reading' ? text.importing : text.importButton}
      </button>
    </form>
    {status === 'readError' && <p className={styles.error} role="alert">{text.importError}</p>}
    {found && found.url === linkOf(form.url) && <div className={styles.found}>
      <p className={styles.muted}>{[text.importedFrom(found.site), found.published_at && text.published(day(found.published_at, lang))].filter(Boolean).join(' · ')}</p>
      {found.skills.length > 0 && <ul className={styles.tags} aria-label={text.skillsLabel}>
        {found.skills.map(skill => <li key={skill}>{skillLabel(skill, lang)}</li>)}</ul>}
      {found.description && <div className={styles.noteBox}>
        <button type="button" className={styles.rowToggleBtn} aria-expanded={foundDescOpen} onClick={() => setFoundDescOpen(open => !open)}>
          {text.description}
        </button>
        {foundDescOpen && <p className={styles.description}>{found.description}</p>}
      </div>}
    </div>}
    <form className={styles.form} onSubmit={submit}>
      {field('title', true)}
      {field('company')}
      <button type="submit" className={styles.primary} disabled={status === 'saving' || !form.title.trim()}>
        {status === 'saving' ? text.adding : text.add}
      </button>
    </form>
    {status === 'error' && <p className={styles.error} role="alert">{text.saveError}</p>}
    {status === 'linkError' && <p className={styles.error} role="alert">{text.linkError}</p>}
    {status === 'known' && <p className={styles.muted} role="status">{text.alreadyTracked}</p>}
  </section>
}
