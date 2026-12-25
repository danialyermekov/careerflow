import { useEffect, useId, useRef, useState } from 'react'
import { useApp } from '../context/AppContext'
import { useAuth } from '../context/AuthContext'
import BrandLogo from './BrandLogo'
import { SkeletonPill } from './Skeleton'
import { rememberReturn } from '../utils/authReturn'
import { NAV_ICONS } from './navIcons'
import styles from './AppShell.module.css'

const LANGUAGES = [['ru', 'RU'], ['en', 'EN'], ['kk', 'KZ']]

const SunIcon = () => (
  <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
    <circle cx="12" cy="12" r="5" />
    <path d="M12 1v2M12 21v2M4.22 4.22l1.42 1.42M18.36 18.36l1.42 1.42M1 12h2M21 12h2M4.22 19.78l1.42-1.42M18.36 5.64l1.42-1.42" />
  </svg>
)

const MoonIcon = () => (
  <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
    <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
  </svg>
)

const UserIcon = () => (
  <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
    <circle cx="12" cy="8" r="4" />
    <path d="M4 21a8 8 0 0 1 16 0" />
  </svg>
)

// Application frame: a sidebar whose brand row shares one line with the 56px top bar.
// `nav` goes into the sidebar, `crumbs` and `actions` into the top bar, `profile` above the settings.
// `site`: a page with its own <main>; narrow screens leave it the bar of Navbar.
export default function AppShell({ nav, site = false, crumbs = [], actions, profile, onHome, children }) {
  const { theme, toggleTheme, lang, setLanguage, t, link } = useApp()
  const { user, loading } = useAuth()
  const text = t.shell
  const [menuOpen, setMenuOpen] = useState(false)
  const menuId = useId()
  const sections = useRef(null)
  useEffect(() => { // on a low screen the sections scroll: the open one is in sight
    const list = sections.current
    const open = list?.querySelector('[aria-current]')
    if (open && open.offsetTop + open.offsetHeight > list.offsetTop + list.clientHeight) list.scrollTop = open.offsetTop - list.offsetTop - list.clientHeight / 2
  }, [])
  return (
    <div className={`${styles.shell} ${site ? styles.site : ''}`} data-site={site || undefined}>
      <aside className={styles.sidebar} aria-label={t.nav.title} data-open={menuOpen}>
        <div className={styles.brand}>
          <a href={link('/')} aria-label={t.nav.title} onClick={event => { if (onHome) { event.preventDefault(); onHome() } }}><BrandLogo /></a>
        </div>
        <div className={styles.nav} ref={sections}>{nav}</div>
        <div className={styles.foot} id={menuId}>
          {profile && <section className={styles.profile} aria-label={text.profile}>
            <span className={styles.profileLabel}>{text.profile}</span>
            {profile}
          </section>}
          <a className={styles.footLink} href={link('/feedback')}>{NAV_ICONS.feedback}{t.product.feedbackNav}</a>
          <a className={styles.footLink} href={link(user ? '/#account' : '/#login')} aria-busy={loading || undefined} onClick={() => {
            if (!user) rememberReturn()
          }}><UserIcon />{loading ? <SkeletonPill width={56} label={t.beta.loading} /> : user ? t.beta.account : t.beta.login}</a>
          <div className={styles.settings}>
            <button type="button" className={styles.themeButton} onClick={toggleTheme} aria-pressed={theme === 'dark'}
              title={`${text.theme}: ${theme === 'dark' ? text.themeDark : text.themeLight}`}
              aria-label={`${text.theme}: ${theme === 'dark' ? text.themeDark : text.themeLight}`}>
              {theme === 'dark' ? <SunIcon /> : <MoonIcon />}
            </button>
            <div className={styles.languages} role="group" aria-label={text.language}>
              {LANGUAGES.map(([key, label]) => <button key={key} type="button" aria-pressed={lang === key}
                onClick={() => setLanguage(key)}>{label}</button>)}
            </div>
          </div>
        </div>
      </aside>
      <div className={styles.body}>
        <header className={styles.topbar}>
          <div className={styles.topbarInner}>
            <nav className={styles.crumbs} aria-label={text.crumbs}>
              <ol>{crumbs.filter(Boolean).map((crumb, index) => <li key={index} aria-current={index === crumbs.length - 1 ? 'page' : undefined}>{crumb}</li>)}</ol>
            </nav>
            <div className={styles.actions}>
              {actions}
              <button type="button" className={styles.menuButton} aria-expanded={menuOpen} aria-controls={menuId}
                aria-label={text.menu} onClick={() => setMenuOpen(open => !open)}>
                <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round">
                  <path d="M4 6h16M4 12h16M4 18h16" />
                </svg>
                <span className={styles.menuLabel}>{text.menu}</span>
              </button>
            </div>
          </div>
        </header>
        {site ? <div className={styles.content}>{children}</div> : <main id="main" className={styles.content}>{children}</main>}
      </div>
    </div>
  )
}
