import { useEffect, useRef, useState } from 'react'
import { useApp } from '../context/AppContext'
import { useAuth } from '../context/AuthContext'
import { getTrialStatus, sendTrialMessage } from '../utils/api'
import AdvisorComposer from './AdvisorComposer'
import AssistantActions from './AssistantActions'
import { SkeletonLines } from './Skeleton'
import { rememberReturn } from '../utils/authReturn'

export default function FreePreview({ sessionId, careerContext, onByok, onAction, profLabel, formatSkill }) {
  const { user, loading } = useAuth()
  const { t, link } = useApp()
  if (loading) return <section className="freePreview" aria-busy="true"><SkeletonLines lines={3} label={t.beta.loading} /></section>
  if (!user) return (
    <section className="freePreview" aria-label={t.experience.free}>
      <p>{t.experience.signInRequired}</p>
      {t.experience.guestHint && <p>{t.experience.guestHint}</p>}
      <div className="betaActions">
        <a href={link('/#login')} className="v3PrimaryBtn" onClick={() => rememberReturn()}>{t.beta.login}</a>
        {onByok && <button type="button" onClick={onByok}>{t.experience.connectKey}</button>}
      </div>
    </section>
  )
  return <SignedInPreview key={`${user.id}:${sessionId}`} sessionId={sessionId} careerContext={careerContext} onByok={onByok}
    onAction={onAction} profLabel={profLabel} formatSkill={formatSkill} />
}

function SignedInPreview({ sessionId, careerContext, onByok, onAction, profLabel, formatSkill }) {
  const { t, lang, link } = useApp()
  const text = t.experience
  const [quota, setQuota] = useState(null)
  const [consent, setConsent] = useState(() => {
    if (typeof window === 'undefined' || import.meta.env.MODE === 'test') return false
    try {
      return sessionStorage.getItem('careerflow-ai-consent') === 'true'
    } catch {
      return false
    }
  })
  const [input, setInput] = useState('')
  const [messages, setMessages] = useState([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const active = useRef(false)

  useEffect(() => {
    let active = true
    getTrialStatus().then(value => { if (active) setQuota(value) }).catch(() => { if (active) setError('unavailable') })
    return () => { active = false }
  }, [sessionId])

  useEffect(() => {
    active.current = true
    return () => { active.current = false }
  }, [])

  const handleConsentChange = event => {
    const checked = event.target.checked
    setConsent(checked)
    try {
      sessionStorage.setItem('careerflow-ai-consent', String(checked))
    } catch {}
  }

  const send = async question => {
    const message = (question ?? input).trim()
    if (!consent || busy || !quota?.available || !quota.remaining || !message || message.length > 1000) return
    setBusy(true); setError('')
    try {
      const turns = messages.map(({ role, content }) => ({ role, content }))
      const history = careerContext ? [...turns.slice(-3), { role: 'user', content: careerContext }] : turns
      const reply = await sendTrialMessage(sessionId, history, message, lang)
      if (!active.current) return
      setMessages(previous => [...previous, { role: 'user', content: message }, { role: 'assistant', content: reply.response, actions: reply.actions || [] }])
      setQuota(previous => ({ ...previous, remaining: reply.remaining }))
      setInput('')
    } catch (failure) {
      if (!active.current) return
      setError(failure.code === 'trial_exhausted' ? 'exhausted' : ['trial_busy', 'trial_rate_limited'].includes(failure.code) ? 'busy' : failure.code === 'trial_provider_failed' ? 'failed' : 'unavailable')
      try {
        const status = await getTrialStatus()
        if (active.current) setQuota(status)
      } catch { if (active.current) setQuota(null) }
    } finally { if (active.current) setBusy(false) }
  }

  const enabled = quota?.available && quota.remaining > 0 && consent && !busy
  const unavailable = quota?.available === false || error === 'unavailable'
  const exhausted = error === 'exhausted' || (quota?.available && quota.remaining === 0)

  return (
    <section className="freePreview" aria-label={text.free}>
      <div className="previewHeader">
        {!unavailable && !exhausted && <p className="previewSubtitle">{text.freeText}</p>}
        {!unavailable && !exhausted && quota && <p className="previewQuota" role="status">{text.remaining(quota.remaining, quota.total)}</p>}
        {!unavailable && !exhausted && quota?.total > 0 && <div className="previewQuotaTrack" role="progressbar" aria-label={text.free} aria-valuemin={0} aria-valuemax={quota.total} aria-valuenow={quota.remaining}><i style={{ width: `${Math.max(0, Math.min(100, quota.remaining / quota.total * 100))}%` }} /></div>}
        {!quota && !error && <SkeletonLines lines={2} label={t.beta.loading} />}
        {unavailable && <p className="previewStatus previewUnavailable" role="status"><strong>{text.unavailable}</strong></p>}
        {unavailable && <p>{text.unavailableHelp}</p>}
        {!unavailable && exhausted && <p className="previewStatus previewExhausted" role="status">{text.exhausted}</p>}
      </div>
      {(unavailable || exhausted) && onByok && <button type="button" onClick={onByok}>{text.connectKey}</button>}
      {error && !['unavailable', 'exhausted'].includes(error) && <p className="previewAlert" role="alert">{text[error] || text.failed}</p>}
      {!unavailable && quota && !exhausted && <>
      <div className="previewMessages" role="log" aria-label={t.review.advisorConversation} aria-live="polite">
        {!messages.length && <p className="previewEmpty">{t.results.askAnything}</p>}
        {messages.map((message, index) => (
          <div key={index} className={`previewMessage ${message.role === 'assistant' ? 'previewAssistant' : 'previewUser'}`}>
            <p>
              {message.role === 'assistant' && <strong>Gemini: </strong>}
              {message.content}
            </p>
            {message.actions?.length > 0 && <AssistantActions actions={message.actions} onRun={onAction} profLabel={profLabel} formatSkill={formatSkill} />}
          </div>
        ))}
      </div>

      <div role="group" className="previewSuggestions" aria-label={t.review.advisorSuggestions}>
        {text.suggestions.map(question => (
          <button
            key={question}
            type="button"
            className="suggestionChip"
            disabled={!enabled}
            onClick={() => send(question)}
          >
            {question}
          </button>
        ))}
      </div>

      <AdvisorComposer className="previewForm" onSend={() => send()} sendDisabled={!enabled || !input.trim()}
        sendBusy={busy} sendLabel={busy ? t.beta.loading : t.results.chatSend}
        consent={<label className="previewConsentCompact">
          <input
            type="checkbox"
            checked={consent}
            onChange={handleConsentChange}
          />
          <span>{text.ageConfirm}</span>
        </label>}
        textareaProps={{ 'aria-label': t.results.chatPlaceholder, maxLength: 1000, value: input,
          onChange: event => setInput(event.target.value), disabled: !enabled, placeholder: t.results.chatPlaceholder }}
        privacy={<p className="previewDisclosure">
          {text.disclosure} <a href={link('/privacy')}>{text.privacyLink}</a>
        </p>} />
      </>}
    </section>
  )
}
