import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { Simulate } from 'react-dom/test-utils'
import App from './App'
import { preloadAllPages } from './pages'
import { DEMO_PROFILE, isDemoSession } from './utils/demoProfile'
import * as api from './utils/api'
import { translations } from './i18n'
import { localizedPath } from './data/seoLocalized'
import seo from './data/seo'

vi.mock('./utils/api')
let mockUser = null
vi.mock('./context/AuthContext', async () => {
  const actual = await vi.importActual('./context/AuthContext')
  return { ...actual, useAuth: () => mockUser ? { ...actual.useAuth(), user: mockUser } : actual.useAuth() }
})

const result = {
  session_id: 'review-test-session', top_profession: 'Data Analyst', alternative_profession: 'Data Scientist',
  final_scores: { 'Data Analyst': 0.9, 'Data Scientist': 0.8167 },
  skill_scores: { 'Data Analyst': 0.3, 'Data Scientist': 0.25 },
  demand_scores: { 'Data Analyst': { market_share: 0.04, market_signal: 0.2, vacancies: 40 }, 'Data Scientist': { market_share: 0.36, market_signal: 0.6, vacancies: 360 } },
  scoring_weights: { skill_matcher: 0.85, demand_market_share: 0.15 },
  roadmap_with_courses: { analyst_tools: { tableau: { courses: [] } } },
  full_roadmap: { analyst_tools: ['tableau', 'excel'] },
  _formData: DEMO_PROFILE,
}
let container, root
const button = text => [...container.querySelectorAll('button')].find(el => (el.getAttribute('aria-label') || el.textContent) === text)
const skillInput = () => container.querySelector('input[aria-label="Your skills"]')
const addSkill = async value => {
  await act(async () => Simulate.change(skillInput(), { target: { value } }))
  await act(async () => Simulate.keyDown(skillInput(), { key: 'Enter' }))
}

beforeAll(() => preloadAllPages())
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  window.history.replaceState({}, '', '/')
  localStorage.clear(); sessionStorage.clear(); localStorage.setItem('lang', 'en')
  window.scrollTo = vi.fn()
  window.scrollBy = vi.fn()
  HTMLElement.prototype.scrollIntoView = vi.fn()
  api.getRecommendation.mockResolvedValue(result)
  api.getRecommendationHistory.mockResolvedValue({ items: [] })
  api.getRecommendationState.mockResolvedValue({ results: result, progress: {} })
  api.saveRoadmapProgress.mockResolvedValue({})
  api.saveCourseFilterPreferences.mockResolvedValue({})
  api.filterCourses.mockResolvedValue({})
  api.getPublicFeedback.mockResolvedValue({ items: [], has_more: false })
  api.getPublicRoadmap.mockResolvedValue({ items: [], has_more: false })
  api.getTrialStatus.mockResolvedValue({ available: false, remaining: 0, total: 3 })
  container = document.createElement('div'); document.body.appendChild(container)
  root = createRoot(container)
})
afterEach(() => { act(() => root.unmount()); container.remove(); vi.clearAllMocks() })

test('text-only branding appears in navbar and footer in both themes and keeps home navigation', async () => {
  localStorage.setItem('theme', 'dark')
  window.history.replaceState({}, '', '/#about')
  await act(async () => root.render(<App />))
  const home = container.querySelector('nav a[aria-label="CareerFlow"]')
  const headerLogo = home.querySelector('span')
  expect(headerLogo.textContent).toBe('CareerFlow')
  expect(container.querySelector('footer a[aria-label="CareerFlow"]').textContent).toBe('CareerFlow')
  expect(home.querySelector('img,picture,source')).toBeNull()
  expect(home.querySelector('svg')).toBeNull()
  expect(document.documentElement.dataset.theme).toBe('dark')
  await act(async () => container.querySelector('nav button[title]').click())
  expect(document.documentElement.dataset.theme).toBe('light')
  expect(home.querySelector('span')).toBe(headerLogo)
  await act(async () => home.click())
  expect(window.location.hash).toBe('')
  expect(container.textContent).toContain('How CareerFlow works')
})

test('live demo calls the real API directly and guides all five steps without an AI request', async () => {
  await act(async () => root.render(<App />))
  expect(container.textContent).toContain('How CareerFlow works')
  expect(container.textContent).toContain('No AI key required')
  expect(container.textContent).toContain('limited free AI preview')
  expect(container.textContent).not.toContain('generates examples for missing classes')
  const links = [...container.querySelectorAll('a')].map(a => a.href)
  expect(links).toContain('https://freehire.me/')
  expect(links).not.toContain('https://www.kaggle.com/datasets/hafsaatm/career-path-recommendation')
  await act(async () => button('Try the demo').click())
  expect(api.getRecommendation).toHaveBeenCalledWith({ ...DEMO_PROFILE, lang: 'en' }, { demo: true })
  expect(skillInput()).toBeNull()
  expect(isDemoSession(result.session_id)).toBe(true)
  expect(window.location.hash).toBe('#results/review-test-session')
  await act(async () => container.querySelector('.formulaTrigger').click())
  expect(container.querySelector('.formulaIndex').textContent).toContain('90.0 / 100')
  expect(container.textContent).toContain('+85.0')
  expect(container.textContent).not.toContain('Profile match')
  expect(container.textContent).not.toContain('Historical trend')
  await act(async () => container.querySelector('.formulaClose').click())
  expect(container.querySelectorAll('[data-assistant-open]')).toHaveLength(1)
  expect(container.querySelectorAll('main')).toHaveLength(1)
  // The demo opens straight on the result: no walkthrough overlay.
  expect(container.querySelector('.guidedTour,[data-tour-slot]')).toBeNull()
  await act(async () => button('Learning roadmap').click())
  expect(container.textContent).toContain('Tableau')
  expect(container.textContent).toContain('Completed 0 of 1 steps')
  await act(async () => Simulate.change(container.querySelector('input[type="checkbox"][aria-label="Tableau"]'), { target: { checked: true } }))
  expect(container.textContent).toContain('Completed 1 of 1 steps')
  await act(async () => button('History').click())
  expect(container.textContent).toContain('Guest results stay only in this browser')
  expect(api.sendChatStream).not.toHaveBeenCalled()
  expect(api.sendTrialMessage).not.toHaveBeenCalled()
  expect(api.getRecommendationHistory).not.toHaveBeenCalled()
})

test('pending demo has one status and a later profile submission ignores the old completion', async () => {
  let resolveDemo, resolveProfile
  api.getRecommendation
    .mockImplementationOnce(() => new Promise(resolve => { resolveDemo = resolve }))
    .mockImplementationOnce(() => new Promise(resolve => { resolveProfile = resolve }))
  await act(async () => root.render(<App />))
  const launch = button('Try the demo')
  await act(async () => { launch.click(); launch.click() })
  expect(api.getRecommendation).toHaveBeenCalledTimes(1)
  expect(container.querySelectorAll('button[aria-label="Preparing your example…"]')).toHaveLength(1)
  expect([...container.querySelectorAll('button[aria-label="Preparing your example…"]')].every(el => el.disabled)).toBe(true)
  expect(container.textContent).toContain('Explore methodology')
  expect(container.textContent).not.toContain('Explore Methodology')
  expect([...container.querySelectorAll('[role="status"]')].filter(el => el.textContent)).toHaveLength(1)
  expect(container.querySelector('.betaPage')).toBeNull()
  await act(async () => button('Create your profile').click())
  await addSkill('Rust')
  await act(async () => Simulate.submit(container.querySelector('#career-profile')))
  await act(async () => resolveDemo(result))
  expect(window.location.hash).toBe('#profile')
  expect(container.querySelector('button[aria-label="Remove skill: Rust"]')).not.toBeNull()
  expect(container.querySelector('button[type="submit"]').disabled).toBe(true)
  expect(container.querySelector('.guidedTour')).toBeNull()
  await act(async () => resolveProfile({ ...result, session_id: 'personal-result' }))
  expect(window.location.hash).toBe('#results/personal-result')
  expect(container.querySelector('[aria-busy="true"]')).toBeNull()
  expect(document.activeElement).toBe(container.querySelector('h1'))
})

test.each(['hashchange', 'popstate'])('leaving demo via %s ignores a late success or error', async event => {
  let rejectDemo
  api.getRecommendation.mockImplementationOnce(() => new Promise((resolve, reject) => { rejectDemo = reject }))
  await act(async () => root.render(<App />))
  await act(async () => button('Try the demo').click())
  await act(async () => {
    window.history.pushState({}, '', '/#login')
    window.dispatchEvent(new Event(event))
  })
  await act(async () => rejectDemo(new Error('Service unavailable')))
  expect(window.location.hash).toBe('#login')
  expect(container.textContent).not.toContain(translations.en.experience.demoFailed)
  expect(container.querySelector('.appError')).toBeNull()
  expect(container.querySelector('[aria-busy="true"]')).toBeNull()
})

test.each(['success', 'failure'])('changing language keeps the pending demo and localizes its %s', async outcome => {
  let resolveDemo, rejectDemo
  api.getRecommendation.mockImplementationOnce(() => new Promise((resolve, reject) => { resolveDemo = resolve; rejectDemo = reject }))
  await act(async () => root.render(<App />))
  await act(async () => button('Try the demo').click())
  await act(async () => button('RU').click())
  expect(container.querySelectorAll('button[aria-label="Готовим ваш пример…"]')).toHaveLength(1)
  expect([...container.querySelectorAll('button[aria-label="Готовим ваш пример…"]')].every(el => el.disabled)).toBe(true)
  if (outcome === 'success') {
    await act(async () => resolveDemo(result))
    expect(window.location.hash).toBe('#results/review-test-session')
    expect(container.querySelector('h1').textContent).toBe(translations.ru.results.title)
  } else {
    await act(async () => rejectDemo(new Error('Request failed')))
    expect(container.querySelector('[role="alert"]').textContent).toBe(translations.ru.experience.demoFailed)
  }
})

test.each([500, 429])('failed demo (%s) restores all actions and Retry can succeed', async status => {
  let rejectDemo
  api.getRecommendation.mockImplementationOnce(() => new Promise((resolve, reject) => { rejectDemo = reject }))
  await act(async () => root.render(<App />))
  await act(async () => button('Try the demo').click())
  await act(async () => rejectDemo(Object.assign(new Error('Request failed'), { status })))
  const text = translations.en.experience
  expect(container.querySelector('[role="alert"]').textContent).toBe(status === 429 ? text.demoBusy : text.demoFailed)
  expect([...container.querySelectorAll('button[aria-label="Try the demo"]')].every(el => !el.disabled)).toBe(true)
  await act(async () => button('Try again').click())
  expect(window.location.hash).toBe('#results/review-test-session')
  expect(document.activeElement).toBe(container.querySelector('h1'))
})

test('an empty profile asks for a skill and a skills-only profile is submitted', async () => {
  window.history.replaceState({}, '', '/#profile')
  await act(async () => root.render(<App />))
  expect(container.querySelector('#profile-gpa')).toBeNull()
  expect(container.querySelectorAll('#career-profile input[type="checkbox"]')).toHaveLength(0)
  await act(async () => Simulate.submit(container.querySelector('form')))
  expect(api.getRecommendation).not.toHaveBeenCalled()
  expect(document.activeElement).toBe(skillInput())
  expect(skillInput().getAttribute('aria-invalid')).toBe('true')
  expect(container.querySelector('#skills-error').textContent).toBe(`${translations.en.errors.skills}. ${translations.en.form.noSkills.choose}`)
  expect(container.querySelector('#skills-error').getAttribute('role')).toBe('alert')
  await addSkill('Python')
  expect(container.querySelector('#skills-error').textContent).toBe('')
  await act(async () => Simulate.submit(container.querySelector('form')))
  expect(api.getRecommendation.mock.calls[0][0]).toEqual({ skills: ['Python'], lang: 'en' })
  expect(container.querySelector('.demoBadge')).toBeNull()
})

test('profile help has three steps and links to the existing methodology, with definitions shown once', async () => {
  await act(async () => root.render(<App />))
  expect(container.querySelectorAll('#interactive-preview .previewSignals')).toHaveLength(0)
  expect(container.querySelectorAll('#methodology article[data-signal]')).toHaveLength(2)
  await act(async () => button('Create your profile').click())
  const guide = container.querySelector('.guide')
  expect(guide.querySelectorAll('li')).toHaveLength(3)
  expect(guide.querySelector('table,.formula')).toBeNull()
  expect(guide.textContent).not.toMatch(/TF-IDF|Cloud Computing|Final Score|Data Analyst/)
  expect(guide.querySelector('a').getAttribute('href')).toBe('/#methodology')
})

test('editorial landing explains career exploration, four-step flow, profession tracks and scroll-only section navigation', async () => {
  await act(async () => root.render(<App />))
  expect(container.querySelector('h1').textContent).toBe('Which IT profession fits your stack')
  expect(button('Create your profile')).toBeTruthy()
  expect(container.querySelectorAll('#how-it-works ol > li')).toHaveLength(4)
  expect(container.querySelectorAll('#career-tracks article')).toHaveLength(20)
  expect(container.querySelector('#interactive-preview').textContent).toContain('Pandas')
  expect(container.querySelector('#interactive-preview').textContent).not.toContain('GPA')
  expect(container.querySelector('#interactive-preview').textContent).not.toMatch(/94\.3|High Confidence|100k/)
  const methodology = container.querySelector('a[href="#methodology"]')
  await act(async () => methodology.click())
  expect(HTMLElement.prototype.scrollIntoView).toHaveBeenCalled()
  expect(document.activeElement.id).toBe('methodology')
  expect(window.location.hash).toBe('')
  expect(api.getRecommendation).not.toHaveBeenCalled()
  await act(async () => button('Create your profile').click())
  expect(window.location.hash).toBe('#profile')
  expect(skillInput()).not.toBeNull()
})

test('profile keyboard skill entry can leave an empty combobox and reset a normal edited profile', async () => {
  window.history.replaceState({}, '', '/#profile')
  await act(async () => root.render(<App />))
  const input = container.querySelector('input[aria-label="Your skills"]')
  const preventDefault = vi.fn()
  await act(async () => Simulate.keyDown(input, { key: 'Tab', preventDefault }))
  expect(preventDefault).not.toHaveBeenCalled()
  await act(async () => Simulate.change(input, { target: { value: 'Pyth' } }))
  await act(async () => Simulate.keyDown(input, { key: 'ArrowDown' }))
  await act(async () => Simulate.keyDown(input, { key: 'Enter' }))
  expect(container.querySelector('button[aria-label="Remove skill: Python"]')).not.toBeNull()
  await act(async () => button('Reset form').click())
  expect(container.querySelector('button[aria-label="Remove skill: Python"]')).toBeNull()
  expect(input.value).toBe('')
  expect(container.querySelector('details')).toBeNull()
  expect(container.querySelector('.guide')).not.toBeNull()
})

test.each(['ru', 'kk'])('profile in %s submits only skills and the interface language', async lang => {
  localStorage.setItem('lang', lang)
  window.history.replaceState({}, '', '/#profile')
  await act(async () => root.render(<App />))
  expect(container.querySelector('#profile-field')).toBeNull()
  const input = container.querySelector('input[role="combobox"]')
  await act(async () => Simulate.change(input, { target: { value: 'Python' } }))
  await act(async () => Simulate.keyDown(input, { key: 'Enter' }))
  await act(async () => Simulate.submit(container.querySelector('#career-profile')))
  expect(api.getRecommendation.mock.calls[0][0]).toEqual({ skills: ['Python'], lang })
})

test('resume service failure keeps the text fallback and reports files it could not read', async () => {
  window.history.replaceState({}, '', '/#profile')
  api.parseResume.mockRejectedValue(new Error('Parser unavailable'))
  await act(async () => root.render(<App />))
  await act(async () => {
    Simulate.change(container.querySelector('input[type="file"]'), { target: { files: [new File(['Python SQL'], 'fallback.txt', { type: 'text/plain' })] } })
    await new Promise(resolve => setTimeout(resolve, 50))
  })
  expect(container.querySelector('button[aria-label="Remove skill: Python"]')).not.toBeNull()
  expect(container.textContent).toContain(translations.en.form.importReview)
  await act(async () => button('Dismiss import summary').click())
  expect(container.querySelector('button[aria-label="Remove skill: Python"]')).not.toBeNull()
  await act(async () => {
    Simulate.change(container.querySelector('input[type="file"]'), { target: { files: [new File(['nothing recognized'], 'unknown.txt', { type: 'text/plain' })] } })
    await new Promise(resolve => setTimeout(resolve, 50))
  })
  expect(container.textContent).toContain('The resume could not be read right now.')
  expect(container.querySelector('[aria-busy="true"]')).toBeNull()
  expect(api.getRecommendation).not.toHaveBeenCalled()
})

test('edited demo profile keeps demo ownership and a failed submission leaves input and retry available', async () => {
  window.history.replaceState({}, '', '/#profile')
  let rejectRecommendation
  api.getRecommendation.mockImplementation(() => new Promise((resolve, reject) => { rejectRecommendation = reject }))
  await act(async () => root.render(<App />))
  await act(async () => button('Use demo profile').click())
  expect(container.querySelector('button[aria-label="Remove skill: Pandas"]')).not.toBeNull()
  await act(async () => Simulate.submit(container.querySelector('#career-profile')))
  expect(container.querySelector('button[type="submit"][aria-busy="true"]').disabled).toBe(true)
  expect(api.getRecommendation).toHaveBeenCalledWith({ ...DEMO_PROFILE, lang: 'en' }, { demo: true })
  await act(async () => rejectRecommendation(new Error('Service unavailable')))
  expect(container.querySelector('#career-profile [role="alert"]').textContent).toContain('Could not prepare the demo') // beside the button
  expect(container.querySelector('button[aria-label="Remove skill: Pandas"]')).not.toBeNull()
  expect(container.querySelector('button[type="submit"][aria-busy="false"]').disabled).toBe(false)
  await act(async () => button('Reset form').click())
  expect(container.querySelector('button[aria-label="Remove skill: Pandas"]')).toBeNull()
  expect(container.textContent).not.toContain('Demo profile')
})

test('profile resume import merges reviewed skills into a skills-only payload', async () => {
  window.history.replaceState({}, '', '/#profile')
  let resolveResume
  api.parseResume.mockImplementation(() => new Promise(resolve => { resolveResume = resolve }))
  await act(async () => root.render(<App />))
  const file = new File(['Python SQL'], 'profile.txt', { type: 'text/plain' })
  await act(async () => Simulate.change(container.querySelector('input[type="file"]'), { target: { files: [file] } }))
  expect(container.querySelector('[aria-busy="true"]')).not.toBeNull()
  await act(async () => resolveResume({ skills: ['Python', 'SQL'], role: 'Data Analyst' }))
  expect(container.textContent).toContain('profile.txt')
  expect(container.querySelector('button[aria-label="Remove skill: SQL"]')).not.toBeNull()
  await act(async () => Simulate.submit(container.querySelector('#career-profile')))
  expect(api.getRecommendation.mock.calls[0][0]).toEqual({ skills: ['Python', 'SQL'], lang: 'en' })
  expect(api.getRecommendation.mock.calls[0][1]).toEqual({ demo: false })
})

test('the demo shows no walkthrough and calls no AI provider', async () => {
  await act(async () => root.render(<App />))
  await act(async () => button('Try the demo').click())
  expect(container.querySelector('.guidedTour')).toBeNull()
  expect(document.activeElement).toBe(container.querySelector('h1'))
  expect(api.sendTrialMessage).not.toHaveBeenCalled()
})

test.each(['contact', 'about', 'privacy', 'terms', 'feedback'])('%s uses clickable public contact without personal addresses', async page => {
  window.history.replaceState({}, '', `/${page}`)
  await act(async () => root.render(<App />))
  expect(container.querySelector('main a[href="mailto:contact@careerflow.live"]')).not.toBeNull()
  expect(container.textContent).not.toContain('founder@careerflow.live')
  expect(container.querySelector('footer a[href="/contact"]')).not.toBeNull()
})

test('a direct result URL reloads the saved result through the existing state endpoint', async () => {
  window.history.replaceState({}, '', '/#results/review-test-session')
  await act(async () => root.render(<App />))
  expect(api.getRecommendationState).toHaveBeenCalledWith('review-test-session')
  expect(container.textContent).toContain('Your recommendation')
  expect(document.title).toBe('Your recommendation — CareerFlow')
  await act(async () => container.querySelector('.formulaTrigger').click())
  expect(container.querySelector('.formulaIndex').textContent).toContain('90.0 / 100')
  expect(api.getRecommendation).not.toHaveBeenCalled()
})

test('results tab title stays localized when language changes and profile navigation resets it', async () => {
  window.history.replaceState({}, '', '/#results/review-test-session')
  await act(async () => root.render(<App />))
  await act(async () => button('Learning roadmap').click())
  expect(document.title).toBe('Learning roadmap — CareerFlow')
  await act(async () => button('RU').click())
  expect(document.title).toBe('План обучения — CareerFlow')
  await act(async () => {
    window.history.pushState({}, '', '/#profile')
    window.dispatchEvent(new Event('popstate'))
  })
  expect(document.title).toBe('Создать свой профиль — CareerFlow')
})


test('PDF uses the selected career and score units', async () => {
  window.history.replaceState({}, '', '/#results/review-test-session')
  await act(async () => root.render(<App />))
  const alternative = [...container.querySelectorAll('.alternativeGrid button')].find(el => el.textContent.includes('Data Scientist'))
  await act(async () => alternative.click())
  const write = vi.fn()
  const open = vi.spyOn(window, 'open').mockReturnValue({ document: { write, close: vi.fn() } })
  try {
    await act(async () => container.querySelector('.actionsDisclosure > button').click())
    await act(async () => button('Download PDF').click())
    const html = write.mock.calls[0][0]
    expect(html).toContain('<title>Learning roadmap: Data Scientist</title>')
    expect(html).toContain('81.7 / 100')
    expect(html).toContain('not a probability')
  } finally { open.mockRestore() }
})


test.each(['en', 'ru', 'kk'])('compact footer retains unique public destinations and contact email access in %s', async lang => {
  localStorage.setItem('lang', lang)
  await act(async () => root.render(<App />))
  const footer = container.querySelector('footer')
  expect(footer.textContent).toContain(`© ${new Date().getFullYear()} CareerFlow`)
  expect([...footer.querySelectorAll('a')].map(link => link.getAttribute('href'))).toEqual([
    '/', '/market', '/professions', '/skills', '/cities', '/salaries', '/juniors', '/about', '/learn', '/learn/python', '/tools', '/changelog', '/roadmap', 'https://github.com/danialyermekov/careerflow', '/contact', '/privacy', '/terms', '/disclaimer',
  ].map(href => href.startsWith('/') ? localizedPath(href, lang) : href))
  expect(footer.querySelectorAll('nav h2')).toHaveLength(3)
  const github = footer.querySelector('a[target="_blank"]')
  expect(github.rel).toBe('noopener noreferrer')
  expect(container.querySelector('nav').textContent).not.toContain(translations[lang].beta.beta)
  expect(footer.textContent).not.toContain(translations[lang].beta.beta)
  window.history.pushState({}, '', '/contact')
  await act(async () => window.dispatchEvent(new PopStateEvent('popstate')))
  expect(container.querySelector('main a[href="mailto:contact@careerflow.live"]')).not.toBeNull()
  window.history.pushState({}, '', '/privacy')
  await act(async () => window.dispatchEvent(new PopStateEvent('popstate')))
  expect(container.querySelector('main').textContent).toContain('PostgreSQL')
  if (lang === 'en') expect(container.querySelector('main').textContent).toContain('only for the AI request')
})

test.each(['en', 'ru', 'kk'])('public updates distinguish verified availability dates from launch dates in %s', async lang => {
  localStorage.setItem('lang', lang)
  window.history.replaceState({}, '', '/changelog')
  await act(async () => root.render(<App />))
  const entries = [...container.querySelectorAll('.releaseTimeline > li')]
  expect(entries).toHaveLength(8)
  expect(entries.map(entry => entry.querySelector('time').dateTime)).toEqual(['2026-12-24', '2026-12-20', '2026-12-16', '2026-12-16', '2026-12-16', '2026-10-14', '2026-10-09', '2026-10-07'])
  const text = translations[lang].product
  for (const [at, title, changes] of [[0, text.languagesRelease, text.languagesChanges], [1, text.trackerRelease, text.trackerChanges]]) {
    expect(entries[at].textContent).toContain(text.changedOn)
    expect(entries[at].textContent).toContain(title)
    expect([...entries[at].querySelectorAll('ul > li')].map(item => item.textContent)).toEqual(changes)
  }
  expect(entries[2].textContent).toContain(text.progressRelease)
  expect([...entries[2].querySelectorAll('ul > li')].map(item => item.textContent)).toEqual(text.progressChanges)
  expect(entries[3].textContent).toContain(text.practiceRelease)
  expect([...entries[3].querySelectorAll('ul > li')].map(item => item.textContent)).toEqual(text.practiceChanges)
  expect(entries[4].textContent).toContain(text.marketRelease)
  expect([...entries[4].querySelectorAll('ul > li')].map(item => item.textContent)).toEqual(text.marketChanges)
  expect(entries[5].textContent).toContain(text.availabilityVerified)
  expect(entries[5].textContent).toContain(text.redesignRelease)
  expect([...entries[5].querySelectorAll('ul > li')].map(item => item.textContent)).toEqual(text.redesignChanges)
  expect(entries[6].textContent).toContain(text.accountRelease)
  expect(entries[7].textContent).toContain(text.launchDate)
  expect(entries[2].querySelector('a').href).toBe('https://github.com/danialyermekov/careerflow/commit/022d52bb086ec8c4aa8c78ba0a321141a7545131')
  expect(entries[3].querySelector('a').href).toBe('https://github.com/danialyermekov/careerflow/commit/e532fdbdf04b1d2cbaf593bfae83dd1519be0319')
  expect(entries[4].querySelector('a').href).toBe('https://github.com/danialyermekov/careerflow/commit/bdf99efe3c8328e3b799f59581fba7c5fec89c75')
  expect(entries[5].querySelector('a').href).toBe('https://github.com/danialyermekov/careerflow/commit/6be6e3505c35e6d16f01a20f4edbc5600f523f0b')
})

test.each(['en', 'ru', 'kk'])('roadmap keeps completed capabilities and exploratory ideas without the released redesign in %s', async lang => {
  localStorage.setItem('lang', lang)
  window.history.replaceState({}, '', '/roadmap')
  await act(async () => root.render(<App />))
  const groups = [...container.querySelectorAll('.roadmapGroup')]
  const text = translations[lang].product
  expect(groups.map(group => group.querySelector('h2').firstChild.textContent.trim())).toEqual([text.roadmapPlanned, text.completed, text.exploring])
  expect([...groups[0].querySelectorAll('.roadmapCard')].map(card => card.id)).toEqual(['more-sources'])
  expect(groups[1].querySelector('#application-tracker')).not.toBeNull()
  expect(groups[1].querySelector('#telegram-digest h3').textContent).toBe(text.roadmapItems['telegram-digest'])
  expect(groups[1].querySelector('#return-visit h3').textContent).toBe(text.roadmapItems['return-visit'])
  expect(groups[1].querySelector('#return-visit p').textContent).toBe(text.roadmapDetails['return-visit'])
  expect(groups[1].querySelector('#python-practice h3').textContent).toBe(text.roadmapItems['python-practice'])
  expect(groups[1].querySelector('#python-practice p').textContent).toBe(text.roadmapDetails['python-practice'])
  expect(groups[1].querySelector('#sql-practice h3').textContent).toBe(text.roadmapItems['sql-practice'])
  expect(groups[1].querySelector('#sql-practice p').textContent).toBe(text.roadmapDetails['sql-practice'])
  expect(groups[1].querySelector('#private-accounts')).not.toBeNull()
  expect(groups[1].querySelector('#ai-assistant')).not.toBeNull()
  expect(groups[2].querySelector('#recommendation-quality')).not.toBeNull()
  for (const key of Object.keys(text.roadmapItems)) expect(text.roadmapDetails[key]).toBeTruthy()
})

test.each(['about', 'contact', 'privacy', 'terms', 'disclaimer', 'feedback', 'changelog', 'roadmap', 'login'])('public %s route stays available without signing in', async page => {
  window.history.replaceState({}, '', `/#${page}`)
  localStorage.setItem('career-recommendation-history', 'old-private-data')
  await act(async () => root.render(<App />))
  expect(container.querySelector('.betaPage')).not.toBeNull()
  expect(container.textContent).not.toContain('old-private-data')
  expect(api.getRecommendationHistory).not.toHaveBeenCalled()
  expect(container.querySelector('footer')).not.toBeNull()
  expect(container.querySelector('a[href="/about"]')).not.toBeNull()
})

test.each(['about', 'feedback', 'changelog', 'roadmap'])('clean /%s route works on direct load and popstate', async page => {
  window.history.replaceState({}, '', `/${page}`)
  await act(async () => root.render(<App />))
  expect(container.querySelector('h1').textContent).toBe(translations.en.product[page])
  expect(document.title).toBe(seo.pages[`/${page}`].title)
  window.history.pushState({}, '', '/about')
  await act(async () => window.dispatchEvent(new PopStateEvent('popstate')))
  expect(container.textContent).toContain('Developer & Maintainer')
  expect(container.textContent).not.toContain('Nurbek Seiilbek')
  expect(container.textContent).not.toContain('Turan Tastan')
})

test('About AI CTA enters the real recommendation and advisor flow without sending an AI request', async () => {
  window.history.replaceState({}, '', '/about')
  await act(async () => root.render(<App />))
  expect(container.textContent).toContain('After sign-in, a limited Gemini preview allows up to 3 questions.')
  await act(async () => button('Explore AI Assistant').click())
  expect(window.location.pathname).toBe('/')
  expect(window.location.hash).toBe('#profile')
  await addSkill('Python')
  await act(async () => Simulate.submit(container.querySelector('form')))
  expect(container.querySelector('.chatSidebar')).not.toBeNull()
  expect(api.sendChatStream).not.toHaveBeenCalled()
})

test.each([404, 403])('unavailable result link (%s) explains recovery and starts a clean calculation', async status => {
  window.history.replaceState({}, '', '/#results/missing-result')
  api.getRecommendationState.mockRejectedValue(Object.assign(new Error('Unavailable'), { status }))
  await act(async () => root.render(<App />))
  expect(container.querySelector('[role="alert"]').textContent).toContain('This result could not be restored')
  expect(container.querySelector('form')).toBeNull()
  expect(container.textContent).not.toMatch(/expired|Server error/i)
  await act(async () => button('New analysis').click())
  expect(window.location.hash).toBe('#profile')
  expect(skillInput()).not.toBeNull()
  expect(container.querySelector('[role="alert"]')).toBeNull()
  expect(api.getRecommendation).not.toHaveBeenCalled()
})

test('the sidebar of another page opens the plan of the result, and the address stays the result\'s', async () => {
  window.history.replaceState({}, '', `/#results/${result.session_id}/roadmap`)
  api.getRecommendationState.mockResolvedValue({ results: result })
  await act(async () => root.render(<App />))
  expect(window.location.hash).toBe(`#results/${result.session_id}`)
  expect(container.querySelector('[role="tab"][aria-selected="true"]').id).toBe('results-tab-roadmap')
  expect([...container.querySelectorAll('aside nav a')].map(link => link.getAttribute('href'))).toContain('/salaries')
})

test.each([500, 429, undefined])('a server that does not answer (%s) loses no result: it opens on another try', async status => {
  const saved = JSON.stringify({ profile: { skills: ['Python'], lang: 'en' }, demo: false })
  sessionStorage.setItem(`careerflow-guest-profile:${result.session_id}`, saved)
  window.history.replaceState({}, '', `/#results/${result.session_id}`)
  api.getRecommendationState.mockRejectedValueOnce(Object.assign(new Error('Unavailable'), { status }))
  await act(async () => root.render(<App />))
  expect(container.querySelector('[role="alert"]').textContent).toContain('cannot be opened yet')
  expect(container.querySelector('nav a[aria-label="CareerFlow"]')).not.toBeNull()
  expect(api.getRecommendation).not.toHaveBeenCalled()
  expect(sessionStorage.getItem(`careerflow-guest-profile:${result.session_id}`)).toBe(saved)
  api.getRecommendationState.mockResolvedValue({ results: result, progress: {}, filters: {} })
  await act(async () => button('Try again').click())
  expect(container.querySelector('[role="tablist"]')).not.toBeNull()
})

test('a session the server does not accept does not lose the result', async () => {
  sessionStorage.setItem('careerflow-last-result', 'review-test-session')
  window.history.replaceState({}, '', '/#results/review-test-session')
  api.getRecommendationState.mockRejectedValue(Object.assign(new Error('401'), { status: 401 }))
  await act(async () => root.render(<App />))
  expect(container.querySelector('[role="alert"]').textContent).toContain(translations.en.review.resultWaitingTitle)
  expect(sessionStorage.getItem('careerflow-last-result')).toBe('review-test-session')
})

test('a signed-out visitor who opens an account result is offered to sign in and come back to it', async () => {
  window.history.replaceState({}, '', '/#results/account-session')
  api.getRecommendationState.mockRejectedValue(Object.assign(new Error('404'), { status: 404 }))
  await act(async () => root.render(<App />))
  const alert = container.querySelector('[role="alert"]')
  expect(alert.textContent).toContain(translations.en.review.resultSignInNote)
  container.addEventListener('click', event => event.preventDefault()) // stay here: the next test starts on its own address
  await act(async () => alert.querySelector('a').click())
  expect(sessionStorage.getItem('careerflow-auth-return')).toBe('#results/account-session')
})

test('Back from a result returns to the filled form, and from its plan to the overview', async () => {
  window.history.replaceState({}, '', '/#profile')
  await act(async () => root.render(<App />))
  await act(async () => Simulate.change(skillInput(), { target: { value: 'Python, SQL; Docker' } }))
  await act(async () => Simulate.submit(container.querySelector('#career-profile')))
  expect(api.getRecommendation.mock.calls[0][0].skills).toEqual(['Python', 'SQL', 'Docker'])
  const selected = () => container.querySelector('[role="tab"][aria-selected="true"]').id
  expect(selected()).toBe('results-tab-best')
  await act(async () => container.querySelector('#results-tab-roadmap').click())
  expect([selected(), window.history.state.resultsTab]).toEqual(['results-tab-roadmap', 'roadmap'])
  const back = async state => act(async () => { window.history.replaceState(state, '', window.location.href); window.dispatchEvent(new PopStateEvent('popstate', { state })) })
  await back({})
  expect(selected()).toBe('results-tab-best')
  window.history.replaceState({}, '', '/#profile')
  await act(async () => window.dispatchEvent(new PopStateEvent('popstate')))
  expect(container.querySelector('button[aria-label="Remove skill: Docker"]')).not.toBeNull()
})

test('a guest result the server forgot is calculated again from the profile and restores saved doneSkills', async () => {
  const profile = { skills: ['Python', 'SQL'], lang: 'en' }
  const progress = { doneSkills: ['analyst_tools::powerbi'], selectedProfession: 'Data Analyst' }
  sessionStorage.setItem('careerflow-guest-profile:lost-result', JSON.stringify({ profile, demo: true, progress }))
  window.history.replaceState({}, '', '/#results/lost-result')
  api.getRecommendationState.mockRejectedValueOnce(Object.assign(new Error('Not found'), { status: 404 })).mockResolvedValue({ progress })
  api.saveRoadmapProgress.mockResolvedValue({ saved: true, progress })
  await act(async () => root.render(<App />))
  expect(api.getRecommendation).toHaveBeenCalledWith(profile, { demo: true })
  expect(api.saveRoadmapProgress).toHaveBeenCalledWith(result.session_id, progress)
  expect(window.location.hash).toBe(`#results/${result.session_id}`)
  expect(container.textContent).not.toContain('This result could not be restored')
  expect(sessionStorage.getItem('careerflow-guest-profile:lost-result')).toBeNull()
  const restored = JSON.parse(sessionStorage.getItem(`careerflow-guest-profile:${result.session_id}`))
  expect(restored.profile).toEqual(profile)
  expect(restored.progress).toMatchObject(progress)
})

describe('a result calculated before signing in', () => {
  const profile = { skills: ['Python', 'SQL'], lang: 'en' }
  const progress = { doneSkills: ['analyst_tools::powerbi'], selectedProfession: 'Data Analyst' }
  beforeEach(() => {
    mockUser = { id: 'user-1' }
    sessionStorage.setItem('careerflow-guest-profile:guest-result', JSON.stringify({ profile, demo: false, progress }))
    window.history.replaceState({}, '', '/#results/guest-result')
    api.getRecommendationState.mockRejectedValueOnce(Object.assign(new Error('Not found'), { status: 404 }))
  })
  afterEach(() => { mockUser = null })

  test('moves to the account', async () => {
    api.claimGuestResult.mockResolvedValue({ results: { ...result, session_id: 'guest-result', persistent: true }, progress, filters: {} })
    await act(async () => root.render(<App />))
    expect(api.claimGuestResult).toHaveBeenCalledWith('guest-result')
    expect(api.getRecommendation).not.toHaveBeenCalled()
    expect(window.location.hash).toBe('#results/guest-result')
    expect(container.textContent).not.toContain('This result could not be restored')
    expect(sessionStorage.getItem('careerflow-guest-profile:guest-result')).toBeNull()
  })

  test('is calculated again when the server no longer has it', async () => {
    api.claimGuestResult.mockRejectedValue(Object.assign(new Error('API error: 404'), { status: 404 }))
    await act(async () => root.render(<App />))
    expect(api.getRecommendation).toHaveBeenCalledWith(profile, { demo: false })
    expect(api.saveRoadmapProgress).toHaveBeenCalledWith(result.session_id, progress)
    expect(window.location.hash).toBe(`#results/${result.session_id}`)
  })
})

test('unknown path renders 404 NotFound page and recovers cleanly to home', async () => {
  window.history.replaceState({}, '', '/nonexistent-path')
  await act(async () => root.render(<App />))
  expect(container.querySelector('h1').textContent).toBe(translations.en.beta.notFoundTitle)
  expect(document.querySelector('meta[name="robots"]').content).toBe('noindex, follow')
  await act(async () => container.querySelector('a.v3PrimaryBtn').click())
  expect(window.location.pathname).toBe('/')
  expect(container.textContent).toContain('How CareerFlow works')
})

test('a /ru page opens in Russian and switching language moves to that language\'s address', async () => {
  window.history.replaceState({}, '', '/ru/contact')
  await act(async () => root.render(<App />))
  expect(document.documentElement.lang).toBe('ru')
  expect(container.querySelector('main a[href="mailto:contact@careerflow.live"]')).not.toBeNull()
  expect(document.head.querySelector('link[rel="canonical"]').href).toBe('https://careerflow.live/ru/contact')
  expect([...document.head.querySelectorAll('link[hreflang]')].map(link => link.hreflang)).toEqual(['en', 'ru', 'kk', 'x-default'])
  await act(async () => Simulate.click([...container.querySelectorAll('button[aria-pressed]')].find(el => el.textContent.trim().toLowerCase().startsWith('en'))))
  expect(window.location.pathname).toBe('/contact')
  expect(document.head.querySelector('link[rel="canonical"]').href).toBe('https://careerflow.live/contact')
  await act(async () => Simulate.click([...container.querySelectorAll('button[aria-pressed]')].find(el => el.textContent.trim().toLowerCase() === 'kz')))
  expect(window.location.pathname).toBe('/kk/contact')
})

test.each(['ru', 'kk'])('the address keeps the language on the way from the /%s form to the result', async lang => {
  localStorage.setItem('lang', lang)
  window.history.replaceState({}, '', `/${lang}#profile`)
  await act(async () => root.render(<App />))
  const input = container.querySelector('input[role="combobox"]')
  await act(async () => Simulate.change(input, { target: { value: 'Python' } }))
  await act(async () => Simulate.keyDown(input, { key: 'Enter' }))
  await act(async () => Simulate.submit(container.querySelector('#career-profile')))
  expect(window.location.pathname + window.location.hash).toBe(`/${lang}#results/${result.session_id}`)
})

test('editing the profile of a result keeps the target profession', async () => {
  window.history.replaceState({}, '', '/#profile')
  await act(async () => root.render(<App />))
  const input = container.querySelector('input[role="combobox"]')
  await act(async () => Simulate.change(input, { target: { value: 'Python' } }))
  await act(async () => Simulate.keyDown(input, { key: 'Enter' }))
  await act(async () => Simulate.change(container.querySelector('#target-profession'), { target: { value: 'Data Scientist' } }))
  await act(async () => Simulate.submit(container.querySelector('#career-profile')))
  await act(async () => [...container.querySelectorAll('button')].find(node => node.textContent === translations.en.shell.editSkills).click())
  expect(container.querySelector('#target-profession').value).toBe('Data Scientist')
})

test('a result calculated again after a refresh stays on the open tab', async () => {
  const profile = { skills: ['Python', 'SQL'], lang: 'en' }
  sessionStorage.setItem('careerflow-guest-profile:lost-result', JSON.stringify({ profile, demo: false }))
  window.history.replaceState({ resultsTab: 'roadmap' }, '', '/#results/lost-result')
  api.getRecommendationState.mockRejectedValueOnce(Object.assign(new Error('Not found'), { status: 404 })).mockResolvedValue({})
  await act(async () => root.render(<App />))
  expect(window.location.hash).toBe(`#results/${result.session_id}`)
  expect(window.history.state.resultsTab).toBe('roadmap')
})

test('a plan from zero opens the plan of the profession it was asked for, and the overview when there is none', async () => {
  const text = translations.en
  api.getMarket.mockResolvedValue({ series: [], professions: [], skills: [], snapshot: { open: 30, country: 1, remote: 1, sources: {} } })
  for (const list of [api.getMarketVacancies, api.matchMarketVacancies]) list.mockResolvedValue({ total: 0, offset: 0, items: [] })
  api.getLearningPath.mockResolvedValue({ profession: 'Data Scientist', total: 30, ready_before: 0, steps: [{ skill: 'python' }] })
  const plan = { full: { ml: ['python'] }, gap: {}, roadmap_with_courses: { ml: { python: { courses: [] } } } }
  const ask = async roadmaps => {
    api.getRecommendation.mockResolvedValue({ ...result, roadmaps_by_profession: roadmaps })
    await act(async () => { window.history.pushState({}, '', '/professions/data-scientist'); window.dispatchEvent(new PopStateEvent('popstate')) })
    await act(async () => button(text.shell.professionPage.planFromZero).click())
  }
  await act(async () => root.render(<App />))
  await ask({ 'Data Scientist': plan })
  expect(api.getRecommendation.mock.calls.at(-1)[0]).toMatchObject({ skills: [] })
  expect(container.querySelector('#learning-roadmap-title').textContent).toBe(text.plan.zeroTitle('Data Scientist'))
  await ask({})
  expect(container.querySelector('#results-tab-best').getAttribute('aria-selected')).toBe('true')
})
