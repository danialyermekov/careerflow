// Each page is its own file for the browser, loaded when it is opened: a visitor from a search result does not wait for
// the pages they came past.
import { lazy, useState } from 'react'
import { loadChunk } from './utils/loadChunk'

function page(load, name = 'default') {
  let Loaded = null
  const loadWith = async loader => {
    Loaded = (await loader())[name]
    return { default: Loaded }
  }
  const Lazy = lazy(() => loadWith(() => loadChunk(load)))
  // Once loaded, a page renders at once, without a frame of the skeleton. The choice holds while it is mounted:
  // another component type in the same place would lose the page's state.
  function Page(props) {
    const [Component] = useState(() => Loaded || Lazy)
    return <Component {...props} />
  }
  // Ahead of time: a failure waits until the page is opened, it does not reload the one being read.
  Page.preload = () => loadWith(load)
  return Page
}

const publicPage = page(() => import('./pages/PublicPage'))
const learn = page(() => import('./pages/LearnPage'))
export const PAGES = {
  hero: page(() => import('./pages/Hero')),
  form: page(() => import('./pages/Form')),
  results: page(() => import('./pages/Results')),
  market: page(() => import('./pages/MarketPage')),
  juniors: page(() => import('./pages/JuniorsPage')),
  professions: page(() => import('./pages/ProfessionPage')),
  skills: page(() => import('./pages/SkillPage')),
  cities: page(() => import('./pages/CityPage')),
  salaries: page(() => import('./pages/SalariesPage')),
  tools: page(() => import('./pages/ToolsPage')),
  learn,
  'learn/python': learn,
  login: page(() => import('./pages/Account'), 'Login'),
  account: page(() => import('./pages/Account')),
  applications: page(() => import('./pages/Applications')),
  cli: page(() => import('./pages/CliLogin')),
  about: page(() => import('./pages/About')),
  changelog: page(() => import('./pages/Changelog')),
  roadmap: page(() => import('./pages/ProductRoadmap')),
  feedback: page(() => import('./pages/FeedbackPage')),
  contact: publicPage, privacy: publicPage, terms: publicPage, disclaimer: publicPage,
}

export const preloadPage = name => {
  const target = PAGES[name.startsWith('professions') ? 'professions' : name.startsWith('skills') ? 'skills' : name.startsWith('cities') ? 'cities' : name]
  return target ? target.preload() : Promise.resolve()
}
export const preloadAllPages = () => Promise.all(Object.values(PAGES).map(item => item.preload()))
