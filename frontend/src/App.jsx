import { Component, Suspense, useEffect, useRef, useState } from 'react'
import { AppProvider, useApp } from './context/AppContext'
import AppShell from './components/AppShell'
import { PageSkeleton, ResultsSkeleton } from './components/Skeleton'
import { ErrorState } from './components/DataState'
import { PAGES, preloadPage } from './pages'
import { claimGuestResult, getRecommendation, getRecommendationState, saveRoadmapProgress } from './utils/api'
import { DEMO_PROFILE, rememberDemoSession, isDemoSession } from './utils/demoProfile'
import { clearLastResult, readLastResult, rememberLastResult } from './utils/lastResult'
import { forgetGuestProfile, readGuestProfile, rememberGuestProfile } from './utils/guestResults'
import { forgetDraft, rememberDraft } from './utils/profileDraft'
import { readTarget, rememberTarget } from './utils/targetProfession'
import './fonts.css'
import './index.css'
import './beta.css'
import { AuthProvider, useAuth } from './context/AuthContext'
import { PROFESSION_PAGES } from './data/professionPages'
import { SKILL_ROUTES } from './data/skillPages'
import { CITY_ROUTES } from './data/cityPages'
import { pageName, track } from './utils/usage'
import { CLI_RETURN_KEY, rememberReturn } from './utils/authReturn'
import SiteFrame from './components/SiteFrame'
import SiteNav from './components/SiteNav'
import { updatePageMetadata } from './utils/seo'
import { focusMain, focusPage } from './utils/pageFocus'
import { COUNTRY_EVENT, countryParam } from './data/marketText'
import { localizedPath, splitLangPath } from './data/seoLocalized'

// The server answered and does not have it. A session it does not accept, too many requests or an error on its side
// says nothing about the result.
const isRefusal = error => error?.status >= 400 && error.status < 500 && ![401, 408, 429].includes(error.status)
const publicPages = ['about', 'contact', 'privacy', 'terms', 'disclaimer', 'feedback', 'changelog', 'roadmap', 'market', 'juniors', 'learn', 'learn/python', 'professions', ...PROFESSION_PAGES, 'skills', ...SKILL_ROUTES, 'cities', ...CITY_ROUTES, 'salaries', 'tools']
const resolvePathPage = pathname => {
  const path = splitLangPath(String(pathname || '')).route.replace(/^\/|\/$/g, '')
  if (!path || path === 'auth/callback') return 'hero'
  if (path === 'cli') return 'cli'
  if (path === 'professions/compare') return 'professions/compare'
  if (path === 'learn/sql') return 'learn'
  return publicPages.includes(path) ? path : 'notFound'
}
// Where the user is, ignoring the language prefix: switching language (/ -> /ru) is not leaving the page.
const currentRoute = () => splitLangPath(window.location.pathname).route + window.location.search + window.location.hash
// The page the address asks for, before the app has started (index.js loads it first).
export const firstPage = () => {
  const hash = window.location.hash.slice(1)
  if (hash.startsWith('results/')) return 'results'
  if (hash === 'profile') return 'form'
  return [...publicPages, 'login', 'account', 'applications'].includes(hash) ? hash : resolvePathPage(window.location.pathname)
}
// The sidebar of other pages leads to a tab of the result (#results/<id>/roadmap). The result keeps its tab in the browser's history.
const openResultTab = () => {
  const [, address, resultsTab] = window.location.hash.match(/^(#results\/[a-zA-Z0-9-]+)\/(all|roadmap|history)$/) || []
  if (address) window.history.replaceState({ ...window.history.state, resultsTab }, '', window.location.pathname + window.location.search + address)
}
// Loaded while the visitor reads this page: what the main button leads to.
const NEXT_PAGE = { hero: 'form', form: 'results' }
const { hero: Hero, form: Form, results: Results, market: MarketPage, juniors: JuniorsPage, professions: ProfessionPage, skills: SkillPage, cities: CityPage, salaries: SalariesPage, tools: ToolsPage, learn: LearnPage,
  login: Login, account: Account, applications: Applications, cli: CliLogin, about: About, changelog: Changelog,
  roadmap: ProductRoadmap, feedback: FeedbackPage, contact: PublicPage } = PAGES

// A page that could not be loaded (no connection) must not take the navigation away with it.
class PageBoundary extends Component {
  state = { failed: false, page: this.props.page }
  static getDerivedStateFromError() { return { failed: true } }
  static getDerivedStateFromProps({ page }, state) { return page === state.page ? null : { failed: false, page } }
  render() {
    const { text, children } = this.props
    return this.state.failed
      ? <main id="main" className="betaPage"><ErrorState message={text.beta.pageError} retryLabel={text.product.retry} onRetry={() => window.location.reload()} /></main>
      : children
  }
}

function AppInner() {
  const { t, lang, link } = useApp()
  const { user, loading: authLoading } = useAuth()
  const [page, setPage] = useState(() => {
    const hash = window.location.hash.slice(1)
    if (publicPages.includes(hash)) return hash
    if (hash.startsWith('results/')) return 'results'
    return ['profile', 'login', 'account', 'applications'].includes(hash) ? 'hero' : resolvePathPage(window.location.pathname)
  })
  const [loading, setLoading] = useState(false)
  const [results, setResults] = useState(null)
  const [error, setError] = useState('')
  const [demo, setDemo] = useState(false)
  const [profileDraft, setProfileDraft] = useState(null)
  const [advisorRequested, setAdvisorRequested] = useState(false)
  const pendingRequest = useRef(null)
  const claims = useRef({})
  const [attempt, setAttempt] = useState(0) // of loading the result in the address
  // Changing language updates request errors without restarting routing.
  const requestText = useRef(t)
  requestText.current = t
  const cancelPendingRequest = () => { pendingRequest.current = null; setLoading(false) }
  useEffect(() => () => { pendingRequest.current = null }, [])

  useEffect(() => {
    let cancelled = false
    const route = async () => {
      cancelPendingRequest()
      openResultTab()
      const hash = window.location.hash
      // The form is the same for a guest and an account, so it does not wait for the account service.
      if (authLoading) { if (hash === '#profile') setPage('form'); return }
      if (user) {
        const cliReturn = sessionStorage.getItem(CLI_RETURN_KEY)
        if (cliReturn && /^\/cli(\?code=[A-Za-z0-9-]+)?$/.test(cliReturn)) {
          sessionStorage.removeItem(CLI_RETURN_KEY)
          window.history.replaceState({}, '', cliReturn)
          setPage('cli'); return
        }
      }
      const publicPage = hash.slice(1)
      if ([...publicPages, 'login', 'account', 'applications'].includes(publicPage)) { setPage(publicPage); return }
      if (hash === '#profile') { setPage('form'); return }
      const sessionId = hash.match(/^#results\/([a-zA-Z0-9-]+)$/)?.[1]
      if (!sessionId) {
        setPage(resolvePathPage(window.location.pathname)); return
      }
      if (results?.session_id === sessionId) { rememberLastResult(sessionId); setPage('results'); return }
      const request = {}
      pendingRequest.current = request
      setLoading(true)
      try {
        const demoSession = isDemoSession(sessionId)
        const state = await getRecommendationState(sessionId).catch(async error => {
          if (!isRefusal(error)) throw error
          // Calculated in this tab before signing in: the account takes the result over from the guest store.
          // The session refresh can run this route twice, so both runs wait for one claim.
          if (!claims.current[sessionId]) {
            if (!user || demoSession || !readGuestProfile(sessionId)) throw error
            claims.current[sessionId] = claimGuestResult(sessionId).catch(failure => { delete claims.current[sessionId]; throw failure })
          }
          const claimed = await claims.current[sessionId]
          forgetGuestProfile(sessionId)
          return claimed
        })
        if (!cancelled && pendingRequest.current === request && window.location.hash === hash) {
          rememberLastResult(sessionId)
          setResults({ ...state.results, _isDemo: demoSession })
          setPage('results')
        }
      } catch (error) {
        // The server forgot this guest result (it restarted): calculate it again from the profile kept in this tab.
        // Signed in since then, the new result is saved to the account.
        let refused = isRefusal(error)
        const saved = refused ? readGuestProfile(sessionId) : null
        if (saved && !cancelled && pendingRequest.current === request && window.location.hash === hash) {
          try {
            const data = await getRecommendation(saved.profile, { demo: saved.demo })
            if (!cancelled && pendingRequest.current === request && window.location.hash === hash) {
              forgetGuestProfile(sessionId)
              if (!user || saved.demo) rememberGuestProfile(data.session_id, saved.profile, saved.demo, saved.progress)
              if (saved.demo) rememberDemoSession(data.session_id)
              rememberTarget(data.session_id, readTarget(sessionId))
              if (saved.progress && typeof saved.progress === 'object') {
                await saveRoadmapProgress(data.session_id, saved.progress).catch(() => {})
              }
              rememberLastResult(data.session_id)
              window.history.replaceState(window.history.state, '', link(`/#results/${data.session_id}`)) // the open tab stays
              setResults({ ...data, _formData: saved.profile, _isDemo: saved.demo })
              setPage('results')
              return
            }
          } catch (failure) { refused = isRefusal(failure) }
        }
        if (!cancelled && pendingRequest.current === request && window.location.hash === hash) {
          // No answer, or a server in trouble: the result may well be there, so nothing is forgotten.
          if (!refused) { setError(''); setPage('resultWaiting'); return }
          forgetGuestProfile(sessionId)
          if (readLastResult() === sessionId) clearLastResult()
          setError('')
          setPage('resultUnavailable')
        }
      } finally {
        if (!cancelled && pendingRequest.current === request) cancelPendingRequest()
      }
    }
    route()
    window.addEventListener('hashchange', route)
    window.addEventListener('popstate', route)
    return () => { cancelled = true; window.removeEventListener('hashchange', route); window.removeEventListener('popstate', route) }
  }, [results, authLoading, user, attempt])

  // A public page's address carries its language (/ru/market): switching language moves to that page's address.
  useEffect(() => {
    const { route, lang: addressLang } = splitLangPath(window.location.pathname)
    if (window.location.hash) {
      // A private view opened on /ru: the language in the address wins on the next load, so it follows the choice too.
      if (addressLang && addressLang !== lang) window.history.replaceState(window.history.state, '', localizedPath(route, lang) + window.location.search + window.location.hash)
      return
    }
    const path = page === 'hero' ? '/' : `/${page}`
    if (route !== path || !(page === 'hero' || page === 'professions/compare' || publicPages.includes(page))) return
    const target = localizedPath(path, lang)
    if (target !== window.location.pathname) window.history.replaceState({}, '', target + window.location.search)
  }, [page, lang])

  useEffect(() => {
    // Editing an earlier profile is not "Create your profile".
    const update = () => updatePageMetadata(page, t, lang, page === 'form' && profileDraft ? t.shell.editSkills : undefined)
    if (page !== 'results' || !results) update()
    window.addEventListener(COUNTRY_EVENT, update) // the title of a market page names the market
    return () => window.removeEventListener(COUNTRY_EVENT, update)
  }, [page, results, t, lang, profileDraft])

  useEffect(() => { window.scrollTo(0, 0) }, [page])
  const shownPage = useRef(page)
  useEffect(() => {
    if (shownPage.current === page) return undefined
    shownPage.current = page
    return page === 'results' ? undefined : focusPage(page) // the result moves the focus to its own heading
  }, [page])
  useEffect(() => { if (NEXT_PAGE[page]) preloadPage(NEXT_PAGE[page]).catch(() => {}) }, [page])

  const handleStart = () => { cancelPendingRequest(); forgetDraft(); setProfileDraft(null); setDemo(false); setError(''); window.history.pushState({}, '', link('/#profile')); setPage('form'); track('form_started', 'landing') }
  useEffect(() => { track('page_view', pageName(page)) }, [page])
  const handleEditProfile = profile => {
    const draft = { ...profile, target: readTarget(results?.session_id) }
    handleStart(); rememberDraft(draft); setProfileDraft(draft)
  }
  const handleDemo = () => { if (pendingRequest.current) return; setDemo(true); handleSubmit({ ...DEMO_PROFILE, lang }, true) }
  const handleBack = () => { cancelPendingRequest(); setError(''); window.history.pushState({}, '', link('/')); setPage('hero') }
  const showResult = (data, tab) => {
    cancelPendingRequest()
    if (data?.session_id) rememberLastResult(data.session_id)
    setResults(data)
    window.history.pushState(tab ? { resultsTab: tab } : {}, '', link(`/#results/${data.session_id}`))
    setPage('results')
  }
  const exploreAdvisor = () => {
    setAdvisorRequested(true)
    if (results) showResult(results)
    else handleStart()
  }

  const handleSubmit = async (profile, isDemo = false, target = '', tab) => {
    if (pendingRequest.current) return
    const request = {}
    const routeUrl = currentRoute()
    pendingRequest.current = request
    setLoading(true)
    setError('')
    try {
      const data = await getRecommendation(profile, { demo: isDemo })
      if (pendingRequest.current !== request || currentRoute() !== routeUrl) return
      if (isDemo) rememberDemoSession(data.session_id)
      if (!user) rememberGuestProfile(data.session_id, profile, isDemo)
      rememberTarget(data.session_id, target)
      // A plan of a profession the result does not have would be another one's: the overview says why it is missing.
      showResult({ ...data, _formData: profile, _isDemo: isDemo }, !target || data.roadmaps_by_profession?.[target] ? tab : undefined)
    } catch (e) {
      if (pendingRequest.current === request && currentRoute() === routeUrl) {
        const text = requestText.current
        const reason = e.status === 429 ? 'busy' : e.status ? 'api' : 'offline'
        setError(isDemo ? e.status === 429 ? text.experience.demoBusy : text.experience.demoFailed : text.errors[reason])
      }
    } finally {
      if (pendingRequest.current === request) cancelPendingRequest()
    }
  }

  const hashTarget = typeof window !== 'undefined' ? window.location.hash : ''
  // A result that did not open leaves the menu and the footer: there is nothing else to go on with.
  const isResultsTarget = page === 'results' || (hashTarget.startsWith('#results/') && !['resultWaiting', 'resultUnavailable'].includes(page))
  const waitingForPrivateRoute = authLoading && (['#account', '#applications', '#login'].includes(hashTarget) || hashTarget.startsWith('#results/') || page === 'cli' || window.location.pathname === '/cli')
  const loadingResultRoute = loading && page !== 'hero' && page !== 'form'
  const showResultsSkeleton = (waitingForPrivateRoute || loadingResultRoute) && isResultsTarget
  const showPageSkeleton = (waitingForPrivateRoute || loadingResultRoute) && !isResultsTarget
  const resultsFallback = (
    <AppShell onHome={handleBack} crumbs={[t.shell.results]} nav={<SiteNav results={<div aria-hidden="true" />} />}>
      <ResultsSkeleton label={t.beta.loading} />
    </AppShell>
  )

  const framePage = waitingForPrivateRoute ? hashTarget.slice(1) || 'cli' : page
  const content = <>
      {showResultsSkeleton && resultsFallback}
      {showPageSkeleton && <main id="main" className="betaPage"><PageSkeleton label={t.beta.loading} /></main>}
      {!showResultsSkeleton && !showPageSkeleton && <PageBoundary page={page} text={t}><Suspense fallback={isResultsTarget ? resultsFallback : <main id="main" className="betaPage"><PageSkeleton label={t.beta.loading} /></main>}>
      {['contact', 'privacy', 'terms', 'disclaimer'].includes(page) && <PublicPage page={page} />}
      {page === 'about' && <About onExploreAdvisor={exploreAdvisor} />}
      {page === 'feedback' && <FeedbackPage />}
      {page === 'changelog' && <Changelog />}
      {page === 'roadmap' && <ProductRoadmap />}
      {page === 'market' && <MarketPage />}
      {page === 'juniors' && <JuniorsPage />}
      {(page === 'professions' || page.startsWith('professions/')) && <ProfessionPage page={page} planLoading={loading} planError={error}
        onPlanFromZero={(profession, country) => handleSubmit({ skills: [], lang, ...countryParam(country) }, false, profession, 'roadmap')} />}
      {(page === 'skills' || page.startsWith('skills/')) && <SkillPage page={page} />}
      {(page === 'cities' || page.startsWith('cities/')) && <CityPage page={page} />}
      {page === 'salaries' && <SalariesPage />}
      {page === 'tools' && <ToolsPage />}
      {(page === 'learn' || page === 'learn/python') && <LearnPage page={page} skill={page === 'learn/python' ? 'python' : 'sql'} />}
      {page === 'login' && <Login />}
      {page === 'cli' && <CliLogin />}
      {page === 'account' && <Account />}
      {page === 'applications' && <Applications />}

      {page === 'notFound' && <main id="main" className="betaPage productPage">
        <header className="publicHeading">
          <div><p className="publicNote">404</p><h1>{t.beta.notFoundTitle}</h1></div>
        </header>
        <section className="betaCard">
          <p>{t.beta.notFoundNote}</p>
          <div className="betaActions">
            <a href={link('/')} className="v3PrimaryBtn" onClick={event => { event.preventDefault(); handleBack() }}>{t.beta.backHome}</a>
            <button type="button" onClick={handleStart}>{t.results.newAnalysis}</button>
          </div>
        </section>
      </main>}

      {page === 'resultWaiting' && <main id="main" className="betaPage productPage">
        <div className="betaPageStack" role="alert">
          <header className="publicHeading"><h1>{t.review.resultWaitingTitle}</h1></header>
          <section className="betaCard">
            <p>{t.review.resultWaitingNote}</p>
            <button type="button" className="v3PrimaryBtn" onClick={() => setAttempt(n => n + 1)}>{t.product.retry}</button>
          </section>
        </div>
      </main>}
      {page === 'resultUnavailable' && <main id="main" className="betaPage productPage">
        <div className="betaPageStack" role="alert">
          <header className="publicHeading"><h1>{t.review.resultUnavailableTitle}</h1></header>
          <section className="betaCard">
            <p>{t.review.resultUnavailableNote}{!user && ` ${t.review.resultSignInNote}`}</p>
            <div className="betaActions">
              <button type="button" className="v3PrimaryBtn" onClick={handleStart}>{t.results.newAnalysis}</button>
              {!user && <a href={link('/#login')} onClick={() => rememberReturn()}>{t.beta.login}</a>}
            </div>
          </section>
        </div>
      </main>}
      {page === 'hero' && (
        <main id="main" data-page="hero">
          <Hero onStart={handleStart} onDemo={handleDemo} demoLoading={loading} error={error} />
        </main>
      )}

      {page === 'form' && (
        <main id="main" data-page="form" className="pageEnter">
          {advisorRequested && <p className="advisorFlowNote" role="status">{t.product.aiNext}</p>}
          <Form onSubmit={handleSubmit} loading={loading} error={error} initialDemo={demo} initialProfile={profileDraft} />
        </main>
      )}

      {page === 'results' && results && (
        <div className="pageEnter">
          <Results results={results} onBack={handleBack} onRetry={handleStart} onEditProfile={handleEditProfile} onRecalculate={profile => handleSubmit(profile, false, readTarget(results.session_id))} onHistorySelect={data => showResult(data)} openAdvisor={advisorRequested} />
        </div>
      )}
      </Suspense></PageBoundary>}
  </>

  return (
    <div className="appShell">
      <a className="skipLink" href="#main" onClick={event => { event.preventDefault(); focusMain() }}>{t.shell.skipToContent}</a>
      {isResultsTarget ? content : <SiteFrame page={framePage} onHome={handleBack} lastResultId={results?.session_id || null} editing={!!profileDraft}>{content}</SiteFrame>}
    </div>
  )
}

export default function App() {
  return (
    <AppProvider>
      <AuthProvider><AuthenticatedApp /></AuthProvider>
    </AppProvider>
  )
}

function AuthenticatedApp() {
  const { user } = useAuth()
  return <AppInner key={user?.id || 'guest'} />
}
