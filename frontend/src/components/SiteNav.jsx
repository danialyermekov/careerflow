import { useApp } from '../context/AppContext'
import { useAuth } from '../context/AuthContext'
import { marketOfCity, cityFromPage } from '../data/cityPages'
import { useAddressCountry } from '../data/marketText'
import { rememberReturn } from '../utils/authReturn'
import { useLatestResult } from '../utils/useLatestResult'
import { NAV_ICONS } from './navIcons'
import styles from './SiteNav.module.css'

const RESULT_TABS = ['best', 'all', 'roadmap', 'history']
// The pages are built without a browser, where nobody knows whether the visitor has a result. The built page holds both
// lists and index.html marks which one to show before the first paint, so the sidebar does not jump on every page.
const BUILDING = typeof window === 'undefined'

// The sidebar's sections, the same on every page and in the same order. On the result page `results` holds its own tabs.
export default function SiteNav({ page = '', results, lastResultId = null, country }) {
  const { t, link } = useApp()
  const { user } = useAuth()
  const inMarket = useAddressCountry()
  const resultId = useLatestResult(lastResultId)
  const text = t.shell
  const market = country || marketOfCity(cityFromPage(page))
  const marketLink = route => link(market ? (market === 'RU' ? `${route}?country=ru` : route) : inMarket(route))
  const item = (name, label, href, { current, ...rest } = {}) => <li key={name}>
    <a className={styles.item} href={href} aria-current={current} {...rest}>{NAV_ICONS[name]}<span>{label}</span></a>
  </li>
  const here = route => (page === route ? 'page' : page.startsWith(`${route}/`) ? 'true' : undefined)
  const parts = [['market', text.marketOverview], ['professions', text.professionPage.breadcrumb], ['skills', text.skillPage.breadcrumb],
    ['cities', text.cityPage.breadcrumb], ['salaries', text.salariesPage.nav], ['juniors', text.juniorsPage.nav]]

  return <>
    <div className={styles.group}>
      <span className={styles.title}>{text.myResults}</span>
      {results || <nav aria-label={text.myResults}>
        {(BUILDING || resultId) && <ul className={BUILDING ? styles.withResult : undefined}>{RESULT_TABS.map(tab => item(tab, text.nav[tab],
          BUILDING ? undefined : link(`/#results/${resultId}${tab === 'best' ? '' : `/${tab}`}`)))}</ul>}
        {(BUILDING || !resultId) && <ul className={BUILDING ? styles.withoutResult : undefined}>
          {item('start', t.review.start, link(`${inMarket('/')}#profile`), { current: page === 'form' ? 'page' : undefined })}</ul>}
      </nav>}
      <ul className={styles.more}>{item('applications', t.applications.nav, link('/#applications'),
        { current: here('applications'), onClick: () => { if (!user) rememberReturn() } })}</ul>
    </div>
    <nav className={`${styles.group} ${styles.more}`} aria-label={text.marketParts}>
      <span className={styles.title}>{text.nav.market}</span>
      <ul>{parts.map(([name, label]) => item(name, label, marketLink(`/${name}`), { current: here(name) }))}</ul>
    </nav>
    <nav className={`${styles.group} ${styles.more}`} aria-label={t.learn.nav}>
      <span className={styles.title}>{t.learn.nav}</span>
      <ul>
        {item('sql', 'SQL', link('/learn'), { current: page === 'learn' ? 'page' : undefined })}
        {item('python', 'Python', link('/learn/python'), { current: here('learn/python') })}
      </ul>
    </nav>
  </>
}
