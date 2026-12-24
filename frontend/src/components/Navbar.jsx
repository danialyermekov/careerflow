import { useEffect, useId, useRef, useState } from 'react'
import { useApp } from '../context/AppContext'
import { useAddressCountry } from '../data/marketText'
import styles from './Navbar.module.css'
import { useAuth } from '../context/AuthContext'
import BrandLogo from './BrandLogo'
import { SkeletonPill } from './Skeleton'
import { rememberReturn } from '../utils/authReturn'
import { getRecommendationHistory } from '../utils/api'
import { HISTORY_CLEARED_EVENT, LAST_RESULT_EVENT, readLastResult } from '../utils/lastResult'

const SunIcon = () => (
  <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
    <circle cx="12" cy="12" r="5"/>
    <path d="M12 1v2M12 21v2M4.22 4.22l1.42 1.42M18.36 18.36l1.42 1.42M1 12h2M21 12h2M4.22 19.78l1.42-1.42M18.36 5.64l1.42-1.42"/>
  </svg>
)

const MoonIcon = () => (
  <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
    <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>
  </svg>
)

export default function Navbar({ onLogoClick, lastResultId = null }) {
  const { theme, toggleTheme, lang, setLanguage, t, link } = useApp()
  const inMarket = useAddressCountry()
  const { user, loading } = useAuth()
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [sessionResultId, setSessionResultId] = useState(() => readLastResult())
  const [historyResultId, setHistoryResultId] = useState(null)
  const settingsButton = useRef(null)
  const settingsId = useId()
  const languages = [
    { key: 'ru', label: 'RU' },
    { key: 'en', label: 'EN' },
    { key: 'kk', label: 'KZ' },
  ]

  useEffect(() => {
    const sync = () => setSessionResultId(readLastResult())
    sync()
    window.addEventListener(LAST_RESULT_EVENT, sync)
    window.addEventListener('hashchange', sync)
    window.addEventListener('popstate', sync)
    return () => {
      window.removeEventListener(LAST_RESULT_EVENT, sync)
      window.removeEventListener('hashchange', sync)
      window.removeEventListener('popstate', sync)
    }
  }, [])

  useEffect(() => {
    if (!user?.id || loading) {
      setHistoryResultId(null)
      return undefined
    }
    let active = true
    const clear = () => { if (active) setHistoryResultId(null) }
    window.addEventListener(HISTORY_CLEARED_EVENT, clear)
    Promise.resolve(typeof getRecommendationHistory === 'function' ? getRecommendationHistory() : null)
      .then(data => {
        if (!active) return
        const latest = data?.items?.[0]?.results?.session_id || null
        setHistoryResultId(latest)
      })
      .catch(() => { if (active) setHistoryResultId(null) })
    return () => {
      active = false
      window.removeEventListener(HISTORY_CLEARED_EVENT, clear)
    }
  }, [user?.id, loading])

  const targetResultId = lastResultId || sessionResultId || (user ? historyResultId : null)

  return (
    <nav className={styles.nav} aria-label={t.nav.title} onKeyDown={event => {
      if (event.key === 'Escape' && settingsOpen) {
        event.preventDefault()
        setSettingsOpen(false)
        settingsButton.current?.focus()
      }
    }} onBlur={event => {
      if (!event.currentTarget.contains(event.relatedTarget)) setSettingsOpen(false)
    }}>
      <div className={styles.inner}>
        <a className={styles.logo} href={link('/')} onClick={event => { if (onLogoClick) { event.preventDefault(); onLogoClick() } }} aria-label={t.nav.title}>
          <BrandLogo />
        </a>
        <div className={styles.actions}>
          <a className={styles.accountLink} href={link(user ? '/#account' : '/#login')} aria-busy={loading || undefined} onClick={() => {
            if (!user) rememberReturn()
          }}>{loading ? <SkeletonPill width={56} label={t.beta.loading} /> : user ? t.beta.account : t.beta.login}</a>
          <button type="button" ref={settingsButton} className={`${styles.iconBtn} ${styles.settingsBtn}`}
            aria-label={t.nav.settings} aria-expanded={settingsOpen} aria-controls={settingsId}
            onClick={() => setSettingsOpen(open => !open)}>
            <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round">
              <path d="M4 6h16M4 12h16M4 18h16" />
            </svg>
          </button>
          <div className={styles.preferences} id={settingsId} data-open={settingsOpen}>
          {targetResultId && <a className={styles.resultsLink} href={link(`/#results/${targetResultId}`)}>{t.shell.myResults}</a>}
          {user && <a className={styles.feedbackLink} href={link('/#applications')}>{t.applications.nav}</a>}
          <a className={styles.feedbackLink} href={link(inMarket('/market'))}>{t.shell.nav.market}</a>
          {/* The phone menu has room for these; on wider screens the bar would not, and the footer links them. */}
          <a className={`${styles.feedbackLink} ${styles.menuOnly}`} href={link(inMarket('/juniors'))}>{t.shell.juniorsPage.nav}</a>
          <a className={`${styles.feedbackLink} ${styles.menuOnly}`} href={link(inMarket('/professions'))}>{t.shell.professionPage.breadcrumb}</a>
          <a className={styles.feedbackLink} href={link('/learn')}>{t.learn.nav}</a>
          <a className={styles.feedbackLink} href={link('/feedback')}>{t.product.feedbackNav}</a>
          <button className={styles.iconBtn} onClick={toggleTheme} title={t.nav.themeToggle || t.nav.theme} aria-label={t.nav.themeToggle || t.nav.theme} aria-pressed={theme === 'dark'}>
            {theme === 'dark' ? <SunIcon /> : <MoonIcon />}
          </button>
          <div className={styles.langGroup} role="group" aria-label={t.nav.language || 'Language'}>
            {languages.map(item => (
              <button
                key={item.key}
                className={`${styles.langBtn} ${lang === item.key ? styles.langBtnActive : ''}`}
                onClick={() => setLanguage(item.key)}
                aria-pressed={lang === item.key}
              >
                {item.label}
              </button>
            ))}
          </div>
          </div>
        </div>
      </div>
    </nav>
  )
}
