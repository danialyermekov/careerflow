import { useId, useState } from 'react'
import { useApp } from '../context/AppContext'
import { useAuth } from '../context/AuthContext'
import BrandLogo from './BrandLogo'
import { SkeletonPill } from './Skeleton'
import styles from './AppShell.module.css'

const LANGUAGES = [['ru', 'RU'], ['en', 'EN'], ['kk', 'KZ']]

// Application frame: a sidebar whose brand row shares one line with the 56px top bar.
// `nav` goes into the sidebar, `crumbs` and `actions` into the top bar, `profile` above the settings.
export default function AppShell({ nav, crumbs = [], actions, profile, onHome, children }) {
  const { theme, toggleTheme, lang, setLanguage, t } = useApp()
  const { user, loading } = useAuth()
  const text = t.shell
  const [menuOpen, setMenuOpen] = useState(false)
  const menuId = useId()
  return (
    <div className={styles.shell}>
      <aside className={styles.sidebar} data-open={menuOpen}>
        <div className={styles.brand}>
          <a href="/" aria-label={t.nav.title} onClick={event => { if (onHome) { event.preventDefault(); onHome() } }}><BrandLogo /></a>
          <button type="button" className={styles.menuButton} aria-expanded={menuOpen} aria-controls={menuId}
            onClick={() => setMenuOpen(open => !open)}>{text.menu}</button>
        </div>
        <div className={styles.nav}>{nav}</div>
        <div className={styles.foot} id={menuId}>
          {profile && <section className={styles.profile} aria-label={text.profile}>
            <h2>{text.profile}</h2>
            {profile}
          </section>}
          <a className={styles.footLink} href={user ? '/#account' : '/#login'} aria-busy={loading || undefined} onClick={() => {
            if (!user && !['#login', '#account'].includes(window.location.hash)) sessionStorage.setItem('careerflow-auth-return', window.location.hash || window.location.pathname)
          }}>{loading ? <SkeletonPill width={56} label={t.beta.loading} /> : user ? t.beta.account : t.beta.login}</a>
          <a className={styles.footLink} href="/feedback">{t.product.feedbackNav}</a>
          <div className={styles.settings}>
            <button type="button" className={styles.themeButton} onClick={toggleTheme} aria-pressed={theme === 'dark'}
              aria-label={`${text.theme}: ${theme === 'dark' ? text.themeDark : text.themeLight}`}>
              {theme === 'dark' ? text.themeDark : text.themeLight}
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
          <nav className={styles.crumbs} aria-label={text.results}>
            <ol>{crumbs.filter(Boolean).map((crumb, index) => <li key={index} aria-current={index === crumbs.length - 1 ? 'page' : undefined}>{crumb}</li>)}</ol>
          </nav>
          <div className={styles.actions}>{actions}</div>
        </header>
        <div className={styles.content}>{children}</div>
      </div>
    </div>
  )
}
