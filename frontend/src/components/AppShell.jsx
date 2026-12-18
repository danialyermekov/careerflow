import { useId, useState } from 'react'
import { useApp } from '../context/AppContext'
import { useAuth } from '../context/AuthContext'
import BrandLogo from './BrandLogo'
import { SkeletonPill } from './Skeleton'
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
export default function AppShell({ nav, links = [], crumbs = [], actions, profile, onHome, children }) {
  const { theme, toggleTheme, lang, setLanguage, t } = useApp()
  const { user, loading } = useAuth()
  const text = t.shell
  const [menuOpen, setMenuOpen] = useState(false)
  const menuId = useId()
  return (
    <div className={styles.shell}>
      <aside className={styles.sidebar} aria-label={t.nav.title} data-open={menuOpen}>
        <div className={styles.brand}>
          <a href="/" aria-label={t.nav.title} onClick={event => { if (onHome) { event.preventDefault(); onHome() } }}><BrandLogo /></a>
        </div>
        <div className={styles.nav}>{nav}
          {!!links.length && <nav className={styles.siteLinks} aria-label={text.siteLinks}>
            <span className={styles.profileLabel}>{text.siteLinks}</span>
            {links.map(link => <a key={link.href} className={styles.footLink} href={link.href}>{link.label}</a>)}
          </nav>}
        </div>
        <div className={styles.foot} id={menuId}>
          {profile && <section className={styles.profile} aria-label={text.profile}>
            <span className={styles.profileLabel}>{text.profile}</span>
            {profile}
          </section>}
          <a className={styles.footLink} href={user ? '/#account' : '/#login'} aria-busy={loading || undefined} onClick={() => {
            if (!user && !['#login', '#account'].includes(window.location.hash)) sessionStorage.setItem('careerflow-auth-return', window.location.hash || window.location.pathname)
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
            <nav className={styles.crumbs} aria-label={text.results}>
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
        <main className={styles.content}>{children}</main>
      </div>
    </div>
  )
}
