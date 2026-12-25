import { useEffect, useState } from 'react'
import { useApp } from '../context/AppContext'
import { useAuth } from '../context/AuthContext'
import { ErrorState } from '../components/DataState'
import { cliAuthRequest } from '../utils/api'
import { CLI_RETURN_KEY } from '../utils/authReturn'
import { formatDate } from '../utils/scoring'
import styles from './CliLogin.module.css'

const COPY = {
  en: {
    title: 'Sign in to CareerFlow CLI',
    subtitle: 'Confirm that this code matches the one shown in your terminal.',
    signInPrompt: 'Sign in to your CareerFlow account to authorize the terminal. You will return right back to this code.',
    codeLabel: 'Device code',
    codePlaceholder: 'XXXX-XXXX',
    deviceLabel: 'Device:',
    scopeNote: 'Access covers your application tracker, saved history, learning roadmap progress, and Telegram link for 90 days. You can disconnect this device anytime in Account.',
    approve: 'Approve sign-in to CareerFlow CLI',
    approving: 'Approving…',
    deny: 'Deny',
    approvedTitle: 'CareerFlow CLI is signed in',
    approvedNote: 'You can close this tab and return to your terminal.',
    deniedTitle: 'Sign-in request declined',
    deniedNote: 'No CLI token was issued. If this was a mistake, run careerflow login again.',
    notFound: 'Code not found. Check the characters in your terminal or run careerflow login again.',
    expired: 'This code has expired. Start login again from the terminal.',
    alreadyUsed: 'This code has already been used.',
    loadError: 'Could not verify the code right now. Try again shortly.',
    openAccount: 'Open Account',
    devicesTitle: 'Connected CLI devices',
    devicesNote: 'Devices signed in through careerflow login. Tokens expire after 90 days or immediately when disconnected.',
    devicesEmpty: 'No CLI devices connected. Run careerflow login in your terminal to link this account.',
    devicesError: 'Could not load connected CLI devices.',
    disconnectError: 'Could not disconnect this device. Try again.',
    disconnect: 'Disconnect',
    disconnecting: 'Disconnecting…',
    added: 'Added',
    lastUsed: 'Last used',
    expires: 'Expires',
  },
  ru: {
    title: 'Вход в CareerFlow CLI',
    subtitle: 'Проверьте, что код совпадает с тем, который показан в терминале.',
    signInPrompt: 'Войдите в аккаунт CareerFlow, чтобы подтвердить доступ из терминала. После входа вы вернётесь прямо к этому коду.',
    codeLabel: 'Код устройства',
    codePlaceholder: 'XXXX-XXXX',
    deviceLabel: 'Устройство:',
    scopeNote: 'Доступ действует 90 дней и даёт работу с откликами, историей подборов, прогрессом плана обучения и привязкой Telegram. Устройство можно отключить в любой момент в «Аккаунте».',
    approve: 'Разрешить вход в CareerFlow CLI',
    approving: 'Подтверждение…',
    deny: 'Отклонить',
    approvedTitle: 'Вход в CareerFlow CLI подтверждён',
    approvedNote: 'Можете закрыть эту вкладку и вернуться в терминал.',
    deniedTitle: 'Запрос входа отклонён',
    deniedNote: 'Токен не выдан. Если это произошло случайно, запустите careerflow login ещё раз.',
    notFound: 'Код не найден. Проверьте символы в терминале или запустите careerflow login заново.',
    expired: 'Срок действия кода истёк. Запустите вход в терминале ещё раз.',
    alreadyUsed: 'Этот код уже использован.',
    loadError: 'Не удалось проверить код. Повторите попытку чуть позже.',
    openAccount: 'Перейти в Аккаунт',
    devicesTitle: 'Подключённые устройства CLI',
    devicesNote: 'Устройства, подключённые через careerflow login. Токен действует 90 дней или до отключения.',
    devicesEmpty: 'Подключённых устройств CLI нет. Запустите careerflow login в терминале, чтобы привязать аккаунт.',
    devicesError: 'Не удалось загрузить список подключённых CLI-устройств.',
    disconnectError: 'Не удалось отключить устройство. Попробуйте ещё раз.',
    disconnect: 'Отключить',
    disconnecting: 'Отключение…',
    added: 'Подключено',
    lastUsed: 'Последний вход',
    expires: 'Действует до',
  },
  kk: {
    title: 'CareerFlow CLI жүйесіне кіру',
    subtitle: 'Бұл код терминалда көрсетілген кодпен сәйкес келетінін тексеріңіз.',
    signInPrompt: 'Терминалдан кіруді растау үшін CareerFlow аккаунтына кіріңіз. Кіргеннен кейін осы кодқа қайта ораласыз.',
    codeLabel: 'Құрылғы коды',
    codePlaceholder: 'XXXX-XXXX',
    deviceLabel: 'Құрылғы:',
    scopeNote: 'Қолжетімділік 90 күнге беріледі: өтінімдер, іріктеу тарихы, оқу жоспарының барысы және Telegram байланысы. Құрылғыны «Аккаунт» бетінде кез келген уақытта ажырата аласыз.',
    approve: 'CareerFlow CLI кіруіне рұқсат беру',
    approving: 'Расталуда…',
    deny: 'Бас тарту',
    approvedTitle: 'CareerFlow CLI кіруі расталды',
    approvedNote: 'Бұл қойындыны жауып, терминалға орала аласыз.',
    deniedTitle: 'Кіру сұрауы қабылданбады',
    deniedNote: 'Токен берілген жоқ. Қателессеңіз, careerflow login командасын қайта іске қосыңыз.',
    notFound: 'Код табылмады. Терминалдағы таңбаларды тексеріңіз немесе careerflow login командасын қайта іске қосыңыз.',
    expired: 'Кодтың мерзімі өтіп кетті. Терминалда кіруді қайта бастаңыз.',
    alreadyUsed: 'Бұл код бұрын қолданылған.',
    loadError: 'Кодты тексеру мүмкін болмады. Сәл кейін қайталаңыз.',
    openAccount: 'Аккаунтқа өту',
    devicesTitle: 'Қосылған CLI құрылғылары',
    devicesNote: 'careerflow login арқылы қосылған құрылғылар. Токен 90 күн немесе ажыратылғанға дейін жарамды.',
    devicesEmpty: 'Қосылған CLI құрылғылары жоқ. Аккаунтты байланыстыру үшін терминалда careerflow login іске қосыңыз.',
    devicesError: 'Қосылған CLI құрылғыларын жүктеу мүмкін болмады.',
    disconnectError: 'Құрылғыны ажырату мүмкін болмады. Қайталап көріңіз.',
    disconnect: 'Ажырату',
    disconnecting: 'Ажыратылуда…',
    added: 'Қосылған',
    lastUsed: 'Соңғы кіру',
    expires: 'Жарамды',
  },
}

function formatUserCode(raw) {
  const clean = String(raw || '').toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 8)
  return clean.length > 4 ? `${clean.slice(0, 4)}-${clean.slice(4)}` : clean
}

export default function CliLogin() {
  const { t, lang, link } = useApp()
  const { user, signIn, error: authError, configured, loading: authLoading } = useAuth()
  const copy = COPY[lang] || COPY.en

  const initialCode = typeof window !== 'undefined'
    ? formatUserCode(new URLSearchParams(window.location.search).get('code') || '')
    : ''
  const [code, setCode] = useState(initialCode)
  const [info, setInfo] = useState(null)
  const [phase, setPhase] = useState('idle') // idle | loading | ready | approving | approved | denied | error
  const [errorMsg, setErrorMsg] = useState('')
  const [wrongCode, setWrongCode] = useState(false) // the code itself is refused, so it can be typed again
  const [typed, setTyped] = useState(false)
  const [attempt, setAttempt] = useState(0)

  const rememberReturnPath = currentCode => {
    try {
      const target = currentCode ? `/cli?code=${encodeURIComponent(currentCode)}` : '/cli'
      sessionStorage.setItem(CLI_RETURN_KEY, target)
    } catch {}
  }

  useEffect(() => {
    if (!authLoading && !user) {
      rememberReturnPath(code)
    }
  }, [authLoading, user, code])

  useEffect(() => {
    let active = true
    if (!user) return undefined
    const clean = formatUserCode(code)
    if (clean.length !== 9) {
      setInfo(null)
      setErrorMsg('')
      setPhase('idle')
      return undefined
    }
    setPhase('loading')
    setErrorMsg('')
    cliAuthRequest(`/code/${encodeURIComponent(clean)}`)
      .then(data => {
        if (!active) return
        setInfo(data)
        setWrongCode(data.status !== 'pending')
        if (data.status === 'expired') {
          setErrorMsg(copy.expired)
          setPhase('error')
        } else if (data.status !== 'pending') {
          setErrorMsg(copy.alreadyUsed)
          setPhase('error')
        } else {
          setPhase('ready')
        }
      })
      .catch(err => {
        if (!active) return
        setInfo(null)
        setWrongCode(err?.status === 404)
        setErrorMsg(err?.status === 404 ? copy.notFound : copy.loadError)
        setPhase('error')
      })
    return () => { active = false }
  }, [user, code, attempt, copy.expired, copy.alreadyUsed, copy.notFound, copy.loadError])

  const handleSignIn = provider => {
    rememberReturnPath(formatUserCode(code))
    signIn(provider)
  }

  const handleDecision = async action => {
    const clean = formatUserCode(code)
    if (clean.length !== 9) return
    setPhase('approving')
    setErrorMsg('')
    try {
      await cliAuthRequest(`/${action}`, {
        method: 'POST',
        body: JSON.stringify({ user_code: clean }),
      })
      try { sessionStorage.removeItem(CLI_RETURN_KEY) } catch {}
      setPhase(action === 'approve' ? 'approved' : 'denied')
    } catch (err) {
      setWrongCode([404, 409, 410].includes(err?.status))
      if (err?.status === 410) setErrorMsg(copy.expired)
      else if (err?.status === 409) setErrorMsg(copy.alreadyUsed)
      else if (err?.status === 404) setErrorMsg(copy.notFound)
      else setErrorMsg(copy.loadError)
      setPhase('error')
    }
  }

  if (!user) {
    return (
      <main id="main" className="betaPage productPage">
        <header className="publicHeading">
          <div>
            <h1>{copy.title}</h1>
            <p>{copy.signInPrompt}</p>
          </div>
        </header>
        <section className={`betaCard ${styles.codeCard}`}>
          {code && <div role="group" className={styles.codeBox} aria-label={copy.codeLabel}>{code}</div>}
          <div className="loginOAuthGroup">
            <button
              type="button"
              className="loginBtn loginGoogleBtn"
              disabled={!configured || authLoading}
              onClick={() => handleSignIn('google')}
            >
              <span>{t.beta.google}</span>
            </button>
            <button
              type="button"
              className="loginBtn loginGithubBtn"
              disabled={!configured || authLoading}
              onClick={() => handleSignIn('github')}
            >
              <span>{t.beta.github}</span>
            </button>
          </div>
          {(authError || !configured) && (
            <p className="v3ErrorText" role="alert">
              {configured ? t.beta.authError : t.beta.authUnavailable}
            </p>
          )}
        </section>
      </main>
    )
  }

  return (
    <main id="main" className="betaPage productPage">
      <header className="publicHeading">
        <div>
          <h1>{copy.title}</h1>
          <p>{copy.subtitle}</p>
        </div>
      </header>

      {phase === 'approved' && (
        <section className={`betaCard ${styles.codeCard}`} role="status">
          <h2 className={styles.statusOk}>{copy.approvedTitle}</h2>
          <p>{copy.approvedNote}</p>
          <div className="betaActions">
            <a href={link('/#account')}>{copy.openAccount}</a>
          </div>
        </section>
      )}

      {phase === 'denied' && (
        <section className={`betaCard ${styles.codeCard}`} role="status">
          <h2>{copy.deniedTitle}</h2>
          <p>{copy.deniedNote}</p>
        </section>
      )}

      {phase !== 'approved' && phase !== 'denied' && (
        <section className={`betaCard ${styles.codeCard}`}>
          {initialCode && !wrongCode && !typed ? (
            <div role="group" className={styles.codeBox} aria-label={copy.codeLabel}>{code}</div>
          ) : (
            <label>
              <span>{copy.codeLabel}</span>
              <input
                type="text"
                className={styles.codeInput}
                value={code}
                placeholder={copy.codePlaceholder}
                maxLength={9}
                onChange={event => { setCode(formatUserCode(event.target.value)); setTyped(true) }}
              />
            </label>
          )}

          {info?.device_name && (
            <p className={styles.deviceMeta}>
              <strong>{copy.deviceLabel}</strong> {info.device_name}
            </p>
          )}

          <p className="publicNote">{copy.scopeNote}</p>

          {errorMsg && <p className="v3ErrorText" role="alert">{errorMsg}</p>}

          <div className="betaActions">
            {phase === 'error' && !wrongCode && (
              <button type="button" onClick={() => setAttempt(n => n + 1)}>{t.product.retry}</button>
            )}
            <button
              type="button"
              className="v3PrimaryBtn"
              disabled={phase !== 'ready'}
              onClick={() => handleDecision('approve')}
            >
              {phase === 'approving' ? copy.approving : copy.approve}
            </button>
            <button
              type="button"
              disabled={phase !== 'ready'}
              onClick={() => handleDecision('deny')}
            >
              {copy.deny}
            </button>
          </div>
        </section>
      )}
    </main>
  )
}

export function CliDevicesSection() {
  const { t, lang } = useApp()
  const { user } = useAuth()
  const copy = COPY[lang] || COPY.en
  const [devices, setDevices] = useState([])
  const [status, setStatus] = useState('idle') // idle | loading | ready | error
  const [revokingId, setRevokingId] = useState('')
  const [failed, setFailed] = useState(false) // to disconnect a device
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let active = true
    if (!user || typeof fetch !== 'function') return undefined
    setStatus('loading')
    cliAuthRequest('/tokens')
      .then(data => {
        if (!active) return
        setDevices(Array.isArray(data?.items) ? data.items : [])
        setStatus('ready')
      })
      .catch(() => {
        if (active) setStatus('error')
      })
    return () => { active = false }
  }, [user, attempt])

  if (!user) return null

  const disconnect = async id => {
    setRevokingId(id); setFailed(false)
    try {
      await cliAuthRequest(`/tokens/${encodeURIComponent(id)}`, { method: 'DELETE' })
      setDevices(prev => prev.filter(item => item.id !== id))
    } catch {
      setFailed(true)
    } finally {
      setRevokingId('')
    }
  }

  return (
    <section className="betaCard" aria-labelledby="account-cli-devices-title">
      <h2 id="account-cli-devices-title">{copy.devicesTitle}</h2>
      <p className="publicNote">{copy.devicesNote}</p>
      {status === 'error' && <ErrorState message={copy.devicesError} retryLabel={t.product.retry} onRetry={() => setAttempt(n => n + 1)} />}
      {failed && <p className="v3ErrorText" role="alert">{copy.disconnectError}</p>}
      {status === 'ready' && devices.length === 0 && <p className="publicNote">{copy.devicesEmpty}</p>}
      {devices.length > 0 && (
        <ul className={styles.deviceList}>
          {devices.map(device => (
            <li key={device.id} className={styles.deviceRow}>
              <div className={styles.deviceInfo}>
                <span className={styles.deviceName}>{device.device_name}</span>
                <span className={styles.deviceDates}>
                  {device.created_at && `${copy.added}: ${formatDate(device.created_at, lang)}`}
                  {device.last_used_at && ` · ${copy.lastUsed}: ${formatDate(device.last_used_at, lang)}`}
                  {device.expires_at && ` · ${copy.expires}: ${formatDate(device.expires_at, lang)}`}
                </span>
              </div>
              <button
                type="button"
                disabled={revokingId === device.id}
                onClick={() => disconnect(device.id)}
              >
                {revokingId === device.id ? copy.disconnecting : copy.disconnect}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
