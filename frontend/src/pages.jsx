// Each page is its own file for the browser, loaded when it is opened: a visitor from a search result does not wait for
// the pages they came past.
import { lazy, useState } from 'react'
import { loadChunk } from './utils/loadChunk'

function page(load, name = 'default') {
  let Loaded = null
  const preload = async () => {
    Loaded = (await loadChunk(load))[name]
    return { default: Loaded }
  }
  const Lazy = lazy(preload)
  // Once loaded, a page renders at once, without a frame of the skeleton. The choice holds while it is mounted:
  // another component type in the same place would lose the page's state.
  function Page(props) {
    const [Component] = useState(() => Loaded || Lazy)
    return <Component {...props} />
  }
  Page.preload = preload
  return Page
}

const publicPage = page(() => import(/* webpackChunkName: "page-text" */ './pages/PublicPage'))
const learn = page(() => import(/* webpackChunkName: "page-learn" */ './pages/LearnPage'))
export const PAGES = {
  hero: page(() => import(/* webpackChunkName: "page-hero" */ './pages/Hero')),
  form: page(() => import(/* webpackChunkName: "page-form" */ './pages/Form')),
  results: page(() => import(/* webpackChunkName: "page-results" */ './pages/Results')),
  market: page(() => import(/* webpackChunkName: "page-market" */ './pages/MarketPage')),
  juniors: page(() => import(/* webpackChunkName: "page-juniors" */ './pages/JuniorsPage')),
  professions: page(() => import(/* webpackChunkName: "page-professions" */ './pages/ProfessionPage')),
  learn,
  'learn/python': learn,
  login: page(() => import(/* webpackChunkName: "page-account" */ './pages/Account'), 'Login'),
  account: page(() => import(/* webpackChunkName: "page-account" */ './pages/Account')),
  applications: page(() => import(/* webpackChunkName: "page-applications" */ './pages/Applications')),
  cli: page(() => import(/* webpackChunkName: "page-cli" */ './pages/CliLogin')),
  about: page(() => import(/* webpackChunkName: "page-about" */ './pages/About')),
  changelog: page(() => import(/* webpackChunkName: "page-changelog" */ './pages/Changelog')),
  roadmap: page(() => import(/* webpackChunkName: "page-roadmap" */ './pages/ProductRoadmap')),
  feedback: page(() => import(/* webpackChunkName: "page-feedback" */ './pages/FeedbackPage')),
  contact: publicPage, privacy: publicPage, terms: publicPage, disclaimer: publicPage,
}

export const preloadPage = name => {
  const target = PAGES[name.startsWith('professions') ? 'professions' : name]
  return target ? target.preload() : Promise.resolve()
}
export const preloadAllPages = () => Promise.all(Object.values(PAGES).map(item => item.preload()))
