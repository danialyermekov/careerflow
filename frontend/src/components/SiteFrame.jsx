import { useApp } from '../context/AppContext'
import { useAddressCountry } from '../data/marketText'
import { cityFromPage, marketOfCity } from '../data/cityPages'
import AppShell from './AppShell'
import Footer from './Footer'
import Navbar from './Navbar'
import SiteNav from './SiteNav'
import { siteCrumbs } from './siteCrumbs'

// The home page sells the site and signing in is one step, so neither has a sidebar.
const WITHOUT_SIDEBAR = ['', 'hero', 'login', 'cli']

// What surrounds every page but a result, which has the same sidebar with its own tabs and actions (pages/Results.jsx).
// Narrow screens have the bar with its menu instead of the sidebar.
export default function SiteFrame({ page, onHome, lastResultId = null, editing = false, children }) {
  const { t, lang, link } = useApp()
  const inMarket = useAddressCountry()
  const framed = !WITHOUT_SIDEBAR.includes(page)
  const market = marketOfCity(cityFromPage(page))
  const to = route => link(market ? (market === 'RU' ? `${route}?country=ru` : route) : inMarket(route))
  return <>
    <Navbar onLogoClick={onHome} lastResultId={lastResultId} narrow={framed} />
    {framed ? <AppShell site onHome={onHome} nav={<SiteNav page={page} lastResultId={lastResultId} />} crumbs={siteCrumbs(page, t, lang, to, editing)}>
      {children}
      <Footer />
    </AppShell> : <>{children}<Footer /></>}
  </>
}
