import { useEffect, useRef } from 'react'
import { useApp } from '../context/AppContext'
import { useAddressCountry } from '../data/marketText'
import styles from './MarketNav.module.css'

// The parts of the market side by side, on each of them: who came to salaries sees that there are cities too.
// `inside` is a page within a part (one profession), so its link still leads somewhere. A city's page gives its own `withCountry`: its
// market is the city's, whatever the address says.
export default function MarketNav({ current, inside = false, withCountry }) {
  const { t, link } = useApp()
  const inMarket = useAddressCountry()
  const text = t.shell
  const list = useRef(null)
  useEffect(() => { // on a phone the row is wider than the screen
    const active = list.current?.querySelector('[aria-current]')
    if (active) list.current.scrollLeft = active.offsetLeft - (list.current.clientWidth - active.offsetWidth) / 2
  }, [current])
  const parts = [['market', text.nav.market], ['professions', text.professionPage.breadcrumb], ['skills', text.skillPage.breadcrumb],
    ['cities', text.cityPage.breadcrumb], ['salaries', text.salariesPage.nav], ['juniors', text.juniorsPage.nav]]
  return <nav className={styles.nav} aria-label={text.marketParts}>
    <ul ref={list}>{parts.map(([name, label]) => <li key={name}>
      <a href={(withCountry || inMarket)(link(`/${name}`))} aria-current={name === current ? (inside ? 'true' : 'page') : undefined}>{label}</a>
    </li>)}</ul>
  </nav>
}
