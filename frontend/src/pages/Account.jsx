import { useEffect, useState } from 'react'
import { useAuth } from '../context/AuthContext'
import { useApp } from '../context/AppContext'
import { getRecommendationHistory, deleteAccount, clearRecommendationHistory, deleteRecommendationSession, getTelegramLink, startTelegramLink } from '../utils/api'
import { EmptyState, ErrorState } from '../components/DataState'
import { ButtonSpinner, SkeletonLines } from '../components/Skeleton'
import { clearLastResult, notifyHistoryCleared, readLastResult } from '../utils/lastResult'
import { formatDateTime, formatMatchScore } from '../utils/scoring'
import { CliDevicesSection } from './CliLogin'
import WeeklySummary from '../components/WeeklySummary'
import SavedSearches from '../components/SavedSearches'

function authProviderLabel(user, t) {
  const raw = user?.app_metadata?.provider || user?.identities?.[0]?.provider || (user?.email ? 'email' : '')
  const key = String(raw).toLowerCase()
  if (key === 'google') return 'Google'
  if (key === 'github') return 'GitHub'
  if (key === 'email') return t.beta.providerEmail
  return raw ? raw.charAt(0).toUpperCase() + raw.slice(1) : '—'
}

function GoogleIcon() {
  return (
    <svg className="loginProviderIcon" width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" />
      <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" />
      <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z" />
      <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z" />
    </svg>
  )
}

function GithubIcon() {
  return (
    <svg className="loginProviderIcon" width="20" height="20" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false">
      <path fillRule="evenodd" clipRule="evenodd" d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.53 1.032 1.53 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0112 6.844c.85.004 1.705.115 2.504.337 1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.019 10.019 0 0022 12.017C22 6.484 17.522 2 12 2z" />
    </svg>
  )
}

// `title`, `subtitle` and `other` ({ href, label }) say what a page needs the account for and where to go without one.
export function Login({ title, subtitle, other }) {
  const { t } = useApp()
  const { signIn, error, configured, loading } = useAuth()

  return (
    <main id="main" className="betaPage loginPage">
      <section className="loginCard" aria-label={t.beta.login}>
        <h1 className="loginTitle">{title || t.beta.welcome}</h1>
        <p className="loginSubtitle">{subtitle || t.beta.loginSubtitle}</p>

        <div className="loginOAuthGroup">
          <button
            type="button"
            className="loginBtn loginGoogleBtn"
            disabled={!configured || loading}
            onClick={() => signIn('google')}
            aria-label={t.beta.google}
          >
            <GoogleIcon />
            <span>{t.beta.google}</span>
          </button>

          <button
            type="button"
            className="loginBtn loginGithubBtn"
            disabled={!configured || loading}
            onClick={() => signIn('github')}
            aria-label={t.beta.github}
          >
            <GithubIcon />
            <span>{t.beta.github}</span>
          </button>
        </div>

        {(error || !configured) && (
          <div className="loginAlert" role="alert">
            <p>{configured ? t.beta.authError : t.beta.authUnavailable}</p>
          </div>
        )}

        <div className="loginDivider" role="separator">
          <span>{t.beta.or}</span>
        </div>

        <a href={other?.href || '#profile'} className="loginGuestBtn">
          {other?.label || t.beta.guest}
        </a>

        {!other && <p className="loginGuestMuted">{t.beta.guestShortNote}</p>}
      </section>
    </main>
  )
}

export default function Account() {
  const { t, lang, link } = useApp()
  const { user, signOut } = useAuth()
  const [items, setItems] = useState([])
  const [status, setStatus] = useState('loading')
  const [revision, setRevision] = useState(0)
  const [busy, setBusy] = useState(false)
  const [deletingId, setDeletingId] = useState('')
  const [telegram, setTelegram] = useState(null)
  const [telegramFailed, setTelegramFailed] = useState(false)
  const [historyVersion, setHistoryVersion] = useState(0) // the week's vacancies are counted from the latest result
  const [telegramConnecting, setTelegramConnecting] = useState(false)
  const [telegramUrl, setTelegramUrl] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    if (user) {
      setStatus('loading')
      getRecommendationHistory().then(data => { if (active) { setItems(data.items); setStatus('ready') } }).catch(() => { if (active) setStatus('error') })
      Promise.resolve(typeof getTelegramLink === 'function' ? getTelegramLink() : null)
        .then(data => { if (active && data) { setTelegram(data); setTelegramFailed(false) } })
        .catch(() => { if (active) setTelegramFailed(true) })
    }
    return () => { active = false }
  }, [user, revision])
  // The chat is linked in Telegram: the page asks again when the person comes back from it.
  useEffect(() => {
    if (!telegramUrl || telegram?.linked) return undefined
    const onFocus = () => getTelegramLink().then(setTelegram).catch(() => {})
    window.addEventListener('focus', onFocus)
    return () => window.removeEventListener('focus', onFocus)
  }, [telegramUrl, telegram?.linked])
  if (!user) return <Login />
  const remove = async () => {
    if (!window.confirm(t.beta.deleteConfirm)) return
    setBusy(true); setError('')
    try { await deleteAccount(); await signOut() } catch { setError(t.beta.deleteError) }
    finally { setBusy(false) }
  }
  const clear = async () => {
    if (!window.confirm(t.review.clearHistoryConfirm)) return
    setError('')
    try {
      await clearRecommendationHistory()
      setItems([]); clearLastResult(); notifyHistoryCleared(); setHistoryVersion(n => n + 1)
    } catch { setError(t.beta.clearHistoryError) }
  }
  const removeItem = async item => {
    if (!window.confirm(t.beta.deleteHistoryItemConfirm)) return
    setDeletingId(item.id); setError('')
    try {
      await deleteRecommendationSession(item.id)
      setItems(prev => {
        const next = prev.filter(entry => entry.id !== item.id)
        if (readLastResult() === item.results?.session_id) clearLastResult()
        if (!next.length) notifyHistoryCleared()
        return next
      })
      setHistoryVersion(n => n + 1)
    } catch { setError(t.beta.deleteHistoryError) }
    finally { setDeletingId('') }
  }
  const connectTelegram = async () => {
    const tab = window.open('', '_blank')
    setTelegramConnecting(true); setError('')
    try {
      const { url } = await startTelegramLink()
      setTelegramUrl(url)
      if (tab) { tab.opener = null; tab.location.href = url } else window.location.href = url
    } catch { tab?.close(); setError(t.applications?.telegram?.error || t.beta.loadError) }
    finally { setTelegramConnecting(false) }
  }
  const displayName = user.user_metadata?.full_name || user.user_metadata?.name || user.email
  const provider = authProviderLabel(user, t)
  return (
    <main id="main" className="betaPage productPage">
      <header className="publicHeading">
        <div>
          <h1>{t.beta.account}</h1>
          <p>{displayName}{user.email && displayName !== user.email ? ` · ${user.email}` : ''}</p>
        </div>
        <a href={link('/#profile')} className="v3PrimaryBtn">{t.results.newAnalysis}</a>
      </header>

      <WeeklySummary key={historyVersion} resultHref={items[0]?.results?.session_id ? link(`/#results/${items[0].results.session_id}`) : null} />

      <SavedSearches telegramLinked={Boolean(telegram?.linked)} telegramAvailable={Boolean(telegram?.available)} />

      <section className="betaCard" aria-label={t.beta.account}>
        <dl className="accountDetails">
          <div>
            <dt>{t.beta.signInMethod}</dt>
            <dd>{provider}</dd>
          </div>
          {(telegramFailed || telegram?.linked || telegram?.available) && <div>
            <dt>{t.beta.telegramStatus}</dt>
            <dd>
              {telegramFailed
                ? <>
                    <span>{t.beta.telegramUnknown}</span>
                    <button type="button" className="accountInlineBtn" onClick={() => setRevision(n => n + 1)}>{t.product.retry}</button>
                  </>
                : <>
                    <span>{telegram.linked ? t.beta.telegramLinked : t.beta.telegramNotLinked}</span>
                    {telegram.linked
                      ? <a href={link('/#applications')}>{t.beta.telegramManage}</a>
                      : <button type="button" className="accountInlineBtn" disabled={telegramConnecting} onClick={connectTelegram}>
                          {telegramConnecting ? t.beta.loading : t.beta.telegramConnect}
                        </button>}
                  </>}
            </dd>
          </div>}
        </dl>
        {telegramUrl && !telegram?.linked && (
          <p className="accountTelegramLink">
            <a href={telegramUrl} target="_blank" rel="noopener noreferrer">{t.applications?.telegram?.openBot || t.beta.telegramConnect} ↗</a>
          </p>
        )}
      </section>

      <section className="betaCard" aria-labelledby="account-history-title" aria-busy={status === 'loading' || undefined}>
        <h2 id="account-history-title">{t.results.historyTitle}</h2>
        <p className="publicNote">{t.beta.historyNote}</p>
        {status === 'loading' && <SkeletonLines lines={3} label={t.beta.loading} />}
        {status === 'error' && <ErrorState message={t.beta.loadError} retryLabel={t.product.retry} onRetry={() => setRevision(n => n + 1)} />}
        {status === 'ready' && !items.length && <EmptyState message={t.beta.emptyHistory} />}
        {items.length > 0 && (
          <ul className="accountHistoryList">
            {items.map(item => {
              const profession = item.top_profession || item.results?.top_profession || item.selectedProfession
              const score = item.results?.final_scores?.[profession]
              const doneCount = item.progress?.done?.length ?? 0
              const skillsCount = typeof item.skillsCount === 'number'
                ? item.skillsCount
                : Array.isArray(item.results?._formData?.skills) ? item.results._formData.skills.length : null
              const hasValidDate = item.createdAt && !Number.isNaN(new Date(item.createdAt).getTime())
              return (
                <li key={item.id} className="accountHistoryRow">
                  <div className="accountHistoryMain">
                    <a className="accountHistoryLink" href={link(`/#results/${item.results.session_id}`)}>
                      {t.professions[profession] || profession}
                    </a>
                    {hasValidDate && <time dateTime={item.createdAt}>{formatDateTime(item.createdAt, lang)}</time>}
                  </div>
                  <span className="accountHistoryMeta">
                    {skillsCount != null && <span>{t.shell.skillsCount(skillsCount)}</span>}
                    {item.results?._formData?.country === 'RU' && <span>{t.shell.marketPage.countries.RU}</span>}
                    {typeof score === 'number' && <strong>{formatMatchScore(score, lang)}</strong>}
                    <span>{t.beta.savedProgress(doneCount)}</span>
                    <button
                      type="button"
                      className="accountHistoryDelete"
                      disabled={deletingId === item.id}
                      aria-label={t.beta.deleteHistoryItem}
                      onClick={() => removeItem(item)}
                    >
                      {deletingId === item.id ? t.beta.loading : t.beta.deleteItem}
                    </button>
                  </span>
                </li>
              )
            })}
          </ul>
        )}
      </section>

      <CliDevicesSection />

      <div className="betaActions">
        <button type="button" onClick={signOut}>{t.beta.logout}</button>
        {items.length > 0 && <button type="button" onClick={clear}>{t.results.clearHistory}</button>}
        <button type="button" className="v3DangerBtn" disabled={busy} aria-busy={busy || undefined} onClick={remove}>
          {busy && <ButtonSpinner />}{busy ? t.beta.loading : t.beta.deleteAccount}
        </button>
      </div>
      {error && <p className="v3ErrorText" role="alert">{error}</p>}
    </main>
  )
}
