import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { Simulate } from 'react-dom/test-utils'
import { TextDecoder, TextEncoder } from 'util'
import { AppProvider } from '../context/AppContext'
import { translations } from '../i18n'
import { clearLLMSettings, getLLMSettings, saveLLMSettings } from '../utils/llmSettings'
import * as api from '../utils/api'
import * as usage from '../utils/usage'
import Results from './Results'
import { rememberTarget } from '../utils/targetProfession'
import { brokenLinkDetail, getCourseProviderUrl } from '../utils/courses'
import * as auth from '../context/AuthContext'
import { portfolioProject } from '../data/portfolioProjects'
import { formatDay } from '../components/MarketChart'

vi.mock('../utils/api')

describe('getCourseProviderUrl', () => {
  test('returns direct url when course.url is an http link', () => {
    expect(getCourseProviderUrl({ url: 'https://example.com/course', title: 'Python', platform: 'Udemy' }))
      .toBe('https://example.com/course')
  })

  test('returns null when course is missing or falsy', () => {
    expect(getCourseProviderUrl(null)).toBeNull()
    expect(getCourseProviderUrl(undefined)).toBeNull()
  })

  test('constructs search url for Coursera when direct url is missing', () => {
    expect(getCourseProviderUrl({ title: 'Machine Learning Specialization', platform: 'Coursera' }))
      .toBe('https://www.coursera.org/search?query=Machine%20Learning%20Specialization')
  })

  test('constructs search url for Stepik when direct url is missing', () => {
    expect(getCourseProviderUrl({ title: 'Python Generation', platform: 'Stepik' }))
      .toBe('https://stepik.org/catalog/search?q=Python%20Generation')
  })

  test('constructs search url for EdX, Udacity, and Udemy', () => {
    expect(getCourseProviderUrl({ title: 'CS50', platform: 'edX' }))
      .toBe('https://www.edx.org/search?q=CS50')
    expect(getCourseProviderUrl({ title: 'Data Engineer', platform: 'Udacity' }))
      .toBe('https://www.udacity.com/courses/all?search=Data%20Engineer')
    expect(getCourseProviderUrl({ title: 'Complete Web Dev', platform: 'Udemy' }))
      .toBe('https://www.udemy.com/courses/search/?q=Complete%20Web%20Dev')
  })

  test('falls back to Google search when platform is unknown', () => {
    expect(getCourseProviderUrl({ title: 'Intro to Algorithms', platform: 'CustomAcademy' }))
      .toBe('https://www.google.com/search?q=CustomAcademy%20Intro%20to%20Algorithms')
  })
})

describe('Results component', () => {
  const result = {
    session_id: 'test-session', top_profession: 'Data Analyst', alternative_profession: 'Data Scientist',
    final_scores: { 'Data Analyst': 0.8, 'Data Scientist': 0.7 },
    skill_scores: {}, classification_scores: {}, demand_scores: {}, roadmap_with_courses: {},
    full_roadmap: {}, _formData: { skills: ['sql'] },
  }
  let container, root

  beforeEach(async () => {
    global.IS_REACT_ACT_ENVIRONMENT = true
    window.history.replaceState({}, '')
    global.TextDecoder = TextDecoder
    clearLLMSettings()
    sessionStorage.clear()
    localStorage.clear()
    localStorage.setItem('lang', 'en')
    HTMLElement.prototype.scrollIntoView = vi.fn()
    api.getRecommendationHistory.mockResolvedValue({ items: [] })
    api.getRecommendationState.mockResolvedValue({ progress: {} })
    api.saveRoadmapProgress.mockResolvedValue({})
    api.saveCourseFilterPreferences.mockResolvedValue({})
    api.getTrialStatus.mockResolvedValue({ available: false, remaining: 0, total: 3 })
    container = document.createElement('div')
    document.body.appendChild(container)
    root = createRoot(container)
    await act(async () => root.render(<AppProvider><Results results={result} /></AppProvider>))
    const open = container.querySelector('[data-assistant-open]')
    await act(async () => open.click())
    await act(async () => [...container.querySelectorAll('.advisorModes button')].find(button => button.textContent === translations.en.experience.modeKey).click())
  })

  afterEach(() => {
    act(() => root.unmount())
    container.remove()
    vi.clearAllMocks()
  })

  test('real assistant is disabled without a key and responds immediately to save/remove', async () => {
    expect(container.querySelector('#llm-api-key')).not.toBeNull()
    expect(container.querySelector('.advisorByok .chatMessages')).toBeNull()
    expect(container.querySelector('.advisorByok [data-advisor-composer]')).toBeNull()
    expect(container.querySelector('.advisorByok').textContent).not.toContain(translations.en.llm.noKey)
    await act(async () => saveLLMSettings('anthropic', 'test-only-secret'))
    expect(container.querySelector('.chatInputField').disabled).toBe(false)
    expect(container.querySelector(`button[aria-label="${translations.en.results.voiceRecord}"]`).disabled).toBe(true)
    expect(container.textContent).toContain(translations.en.llm.voiceGemini)
    await act(async () => clearLLMSettings())
    expect(container.querySelector('.chatInputField')).toBeNull()
    expect(container.querySelector('#llm-api-key').value).toBe('')
    expect(api.sendChatStream).not.toHaveBeenCalled()
  })

  test('split SSE chunks preserve text and show safe provider errors without deleting the key', async () => {
    await act(async () => saveLLMSettings('gemini', 'test-only-secret'))
    const stream = 'data: {"type":"text","content":"Career data: advice"}\n\n' +
      'data: {"type":"error","code":"key_rejected","content":"test-only-secret"}\n\n' +
      'data: [DONE]\n\n'
    const chunks = [stream.slice(0, 24), stream.slice(24, 62), stream.slice(62)]
    const reader = { read: vi.fn(async () => chunks.length
      ? { value: new TextEncoder().encode(chunks.shift()), done: false }
      : { done: true }) }
    api.sendChatStream.mockResolvedValue({ ok: true, body: { getReader: () => reader } })
    const input = container.querySelector('.chatInputField')
    await act(async () => Simulate.change(input, { target: { value: 'Career advice', style: {}, scrollHeight: 20 } }))
    await act(async () => container.querySelector(`.advisorByok button[aria-label="${translations.en.results.chatSend}"]`).click())
    expect(container.textContent).toContain(translations.en.llm.errors.key_rejected)
    expect(container.textContent).not.toContain('test-only-secret')
    expect(getLLMSettings().apiKey).toBe('test-only-secret')
    const history = api.sendChatStream.mock.calls[0][0].history
    expect(history.some(m => m.content === 'Career advice')).toBe(false)
  })

  test('streamed tool steps show progress and a proposed action runs only after confirmation', async () => {
    await act(async () => saveLLMSettings('gemini', 'test-only-secret'))
    const stream = 'data: {"type":"tool","name":"find_vacancies"}\n\n' +
      'data: {"type":"action","action":{"action":"compare_professions"}}\n\n' +
      'data: {"type":"text","content":"Press the button below."}\n\n' +
      'data: [DONE]\n\n'
    const chunks = [stream]
    const reader = { read: vi.fn(async () => chunks.length
      ? { value: new TextEncoder().encode(chunks.shift()), done: false }
      : { done: true }) }
    api.sendChatStream.mockResolvedValue({ ok: true, body: { getReader: () => reader } })
    const input = container.querySelector('.chatInputField')
    await act(async () => Simulate.change(input, { target: { value: 'Compare everything', style: {}, scrollHeight: 20 } }))
    await act(async () => container.querySelector(`.advisorByok button[aria-label="${translations.en.results.chatSend}"]`).click())
    const actions = translations.en.experience.actions
    const card = container.querySelector('.advisorByok .assistantAction')
    expect(card.textContent).toContain(actions.compare_professions())
    expect(container.querySelector('#results-tab-all')?.getAttribute('aria-selected')).not.toBe('true')
    await act(async () => card.querySelector('button').click())
    expect(card.textContent).toContain(actions.done)
    expect(container.querySelector('#results-tab-all').getAttribute('aria-selected')).toBe('true')
  })

  test('a failure after an action was proposed keeps the answer and the card', async () => {
    await act(async () => saveLLMSettings('gemini', 'test-only-secret'))
    const chunks = ['data: {"type":"text","content":"Partial answer."}\n\n' +
      'data: {"type":"action","action":{"action":"compare_professions"}}\n\n' +
      'data: {"type":"error","code":"provider_unavailable","content":"x"}\n\n']
    const reader = { read: vi.fn(async () => chunks.length
      ? { value: new TextEncoder().encode(chunks.shift()), done: false }
      : { done: true }) }
    api.sendChatStream.mockResolvedValue({ ok: true, body: { getReader: () => reader } })
    const input = container.querySelector('.chatInputField')
    await act(async () => Simulate.change(input, { target: { value: 'Compare', style: {}, scrollHeight: 20 } }))
    await act(async () => container.querySelector(`.advisorByok button[aria-label="${translations.en.results.chatSend}"]`).click())
    const log = container.querySelector('.advisorByok').textContent
    expect(log).toContain('Partial answer.')
    expect(log).toContain(translations.en.llm.errors.provider_unavailable)
    expect(container.querySelector('.advisorByok .assistantAction')).not.toBeNull()
  })

  test('a result without skills opens the profession the plan was asked for, saves it and leads to adding skills', async () => {
    const onEditProfile = vi.fn(), name = profession => translations.ru.professions[profession]
    const zero = { ...result, session_id: 'zero', _formData: { skills: [] }, scoring_weights: { skill_matcher: .85, demand_market_share: .15 }, skill_scores: { 'Data Analyst': 0, 'Data Scientist': 0 } }
    rememberTarget('zero', 'Data Scientist')
    window.history.replaceState({ resultsTab: 'roadmap' }, '')
    vi.spyOn(auth, 'useAuth').mockReturnValue({ user: { id: 'u' }, loading: false })
    vi.useFakeTimers()
    try {
      await act(async () => root.render(<AppProvider key="zero" initialLanguage="ru"><Results results={zero} onEditProfile={onEditProfile} /></AppProvider>))
      await act(async () => vi.advanceTimersByTime(1000))
    } finally { vi.useRealTimers() }
    expect(container.querySelector('#learning-roadmap-title').textContent).toBe(translations.ru.plan.zeroTitle(name('Data Scientist')))
    expect(container.textContent).toContain(translations.ru.plan.zeroText)
    expect(api.saveRoadmapProgress.mock.calls.at(-1)?.[1]).toMatchObject({ selectedProfession: 'Data Scientist' })
    await act(async () => [...container.querySelectorAll('button')].find(node => node.textContent === translations.ru.review.addSkills).click())
    expect(onEditProfile).toHaveBeenCalled()
  })

  test.each(['en', 'ru', 'kk'])('the target of the form is found in the ranking, or its absence is explained in %s', async lang => {
    const text = translations[lang], name = profession => text.professions[profession] || profession
    const live = { ...result, session_id: 'aimed', scoring_weights: { skill_matcher: .85, demand_market_share: .15 },
      skill_scores: { 'Data Analyst': .5, 'Data Scientist': .4 } }
    const show = async key => {
      await act(async () => root.render(<AppProvider key={key} initialLanguage={lang}><Results results={live} /></AppProvider>))
      return container.querySelector('[data-target]')
    }
    expect(await show('none')).toBeNull()
    rememberTarget('aimed', 'Data Analyst') // the open one needs no notice
    expect(await show('top')).toBeNull()
    rememberTarget('aimed', 'Data Scientist')
    const ranked = await show('ranked')
    expect(ranked.textContent).toContain(text.review.targetRanked(name('Data Scientist'), 2, 2))
    await act(async () => ranked.querySelector('button').click())
    expect(container.querySelector('.bestName').textContent).toBe(name('Data Scientist'))
    rememberTarget('aimed', 'Mobile Developer')
    const missing = await show('missing')
    expect(missing.textContent).toContain(text.review.targetMissing(name('Mobile Developer')))
    expect(missing.textContent).toContain(text.review.targetMissingWhy)
    expect(missing.querySelector('a').getAttribute('href')).toContain('/market?profession=Mobile%20Developer')
    await act(async () => container.querySelector('#results-tab-all').click())
    expect(container.querySelector('[data-target]').textContent).toContain(text.review.targetMissing(name('Mobile Developer')))
  })

  test('with no recognised skill there are no "vacancies for your skills"', async () => {
    api.getVacancyMatches.mockResolvedValue({ total: 30, ready: [], almost: [], market: { sample: 30, reliable: true, coverage: 0, skills: [] } })
    const show = async (key, extra) => act(async () => root.render(<AppProvider key={key}><Results results={{ ...result, session_id: key, ...extra }} /></AppProvider>))
    await show('some-known', { _formData: { skills: ['sql', 'Microsoft Word'] }, unrecognized_skills: ['Microsoft Word'] })
    expect(container.querySelector('#vacancy-matches-title')).not.toBeNull()
    await show('none-known', { _formData: { skills: ['Microsoft Word'] }, unrecognized_skills: ['Microsoft Word'] })
    expect(container.querySelector('#vacancy-matches-title')).toBeNull()
  })

  test('with every step of the plan marked, a skill the plan left out is not the next step', async () => {
    const gap = { programming: ['python'] }
    const planned = { ...result, session_id: 'marked', _formData: { skills: ['docker'] }, roadmap_with_courses: { programming: { python: { courses: [] } } },
      roadmaps_by_profession: { 'Data Analyst': { full: { programming: ['python'], devops: ['docker'] }, gap, instead: {}, roadmap_with_courses: { programming: { python: { courses: [] } } } } } }
    api.getRecommendationState.mockResolvedValue({ progress: { doneSkills: ['programming::python'] } })
    api.getVacancyMatches.mockResolvedValue({ total: 30, ready: [], almost: [], market: { sample: 30, reliable: true, coverage: .1, skills: [
      { skill: 'python', share: .5, known: false, vacancies: 15, unlocks: 0 }, { skill: 'c++', share: .4, known: false, vacancies: 12, unlocks: 4 }] } })
    await act(async () => root.render(<AppProvider key="marked"><Results results={planned} /></AppProvider>))
    const step = container.querySelector('[aria-labelledby="next-step-title"]').textContent
    expect(step).toContain(translations.en.shell.nextDone)
    expect(step).not.toContain('C++')
  })

  test('with every key skill covered the main button leads to the vacancies, and the empty plan says why it is empty', async () => {
    const covered = { ...result, session_id: 'covered', _formData: { skills: ['python'] }, roadmap_with_courses: {},
      roadmaps_by_profession: { 'Data Analyst': { full: { programming: ['python'] }, gap: {}, instead: {}, roadmap_with_courses: {} } } }
    api.getVacancyMatches.mockResolvedValue({ total: 30, ready: [], almost: [], market: { sample: 30, reliable: true, coverage: .5, skills: [
      { skill: 'tableau', share: .2, known: false, vacancies: 6, unlocks: 3 }] } })
    await act(async () => root.render(<AppProvider key="covered"><Results results={covered} /></AppProvider>))
    const card = container.querySelector('[aria-labelledby="next-step-title"]')
    expect(card.textContent).not.toContain(translations.en.results.viewFullRoadmap)
    expect(card.textContent).toContain(translations.en.shell.nextDone) // not "Learn Tableau", which the plan leaves out
    expect(card.querySelector('button').textContent).toBe(translations.en.shell.seeVacancies)
    await act(async () => container.querySelector('#results-tab-roadmap').click())
    const plan = container.querySelector('[aria-labelledby="learning-roadmap-title"]')
    expect(plan.textContent).toContain(translations.en.plan.covered)
    expect(plan.textContent).not.toContain(translations.en.review.roadmapNote)
    await act(async () => plan.querySelector('.planVacancies').click())
    expect(container.querySelector('#results-tab-best').getAttribute('aria-selected')).toBe('true')
    await act(async () => new Promise(resolve => setTimeout(resolve, 60)))
    expect(document.activeElement.id).toBe('vacancy-matches-title')
  })

  test('one assistant button in the top bar names the configured provider', async () => {
    expect(container.querySelectorAll('[data-assistant-open]')).toHaveLength(1)
    expect(container.querySelector('.aiFab')).toBeNull()
    const ctaBtn = container.querySelector('[data-assistant-open]')
    expect(ctaBtn.textContent).toBe(translations.en.shell.assistant)
    expect(ctaBtn.getAttribute('aria-label')).toBe(translations.en.results.askAiRecommendation)

    await act(async () => saveLLMSettings('anthropic', 'test-key'))
    expect(ctaBtn.getAttribute('aria-label')).toBe(translations.en.results.askClaudeRecommendation)

    await act(async () => saveLLMSettings('gemini', 'test-key'))
    expect(ctaBtn.getAttribute('aria-label')).toBe(translations.en.results.askGeminiRecommendation)
  })

  test('clicking AI CTA button opens the AI Advisor drawer', async () => {
    // Close the drawer first
    const closeBtn = container.querySelector(`button[title="${translations.en.results.closeAiPanel}"]`)
    expect(closeBtn).not.toBeNull()
    await act(async () => closeBtn.click())
    expect(container.querySelector('.advisorModal[open]')).toBeNull()

    // Click the top recommendation CTA button
    const ctaBtn = container.querySelector(`button[aria-label="${translations.en.results.askAiRecommendation}"]`)
    expect(ctaBtn).not.toBeNull()
    await act(async () => ctaBtn.click())

    // Drawer is open again
    expect(container.querySelector('.chatSidebar')).not.toBeNull()
  })

  test('failed state loading never overwrites saved progress with empty defaults', async () => {
    act(() => root.unmount())
    root = createRoot(container)
    api.getRecommendationState.mockRejectedValue(new Error('Storage unavailable'))
    api.saveRoadmapProgress.mockClear()
    api.saveCourseFilterPreferences.mockClear()
    await act(async () => root.render(<AppProvider><Results results={result} /></AppProvider>))
    await act(async () => new Promise(resolve => setTimeout(resolve, 450)))
    expect(api.saveRoadmapProgress).not.toHaveBeenCalled()
    expect(api.saveCourseFilterPreferences).not.toHaveBeenCalled()
    expect(container.textContent).toContain(translations.en.beta.progressLoadError)

    // Trying again brings the saved marks back.
    api.getRecommendationState.mockResolvedValue({ results: result, progress: { doneSkills: ['programming::python'] } })
    await act(async () => [...container.querySelectorAll('[role="alert"] button')][0].click())
    expect(container.textContent).not.toContain(translations.en.beta.progressLoadError)
  })
})

describe('editorial results navigation and Best Match', () => {
  const result = {
    session_id: 'editorial-test', top_profession: 'Data Analyst', alternative_profession: 'Data Scientist',
    final_scores: { 'Data Analyst': .95, 'Data Scientist': .4 },
    classification_scores: { 'Data Analyst': .6, 'Data Scientist': .2 },
    skill_scores: { 'Data Analyst': .3, 'Data Scientist': .15 },
    demand_scores: { 'Data Analyst': { trend_score: .8, market_share: .6, predicted_vacancies: 500 }, 'Data Scientist': { trend_score: .4, market_share: .2, predicted_vacancies: 200 } },
    scoring_weights: { classifier: .2, skill_matcher: .4, demand_trend: .1, demand_market_share: .3 },
    full_roadmap: { programming: ['python', 'sql', 'r'] }, roadmap_with_courses: { programming: { r: { courses: [] } } },
    roadmaps_by_profession: {
      'Data Analyst': { full: { programming: ['python', 'sql', 'r'] }, gap: { programming: ['r'] }, roadmap_with_courses: { programming: { r: { courses: [] } } } },
      'Data Scientist': { full: { libraries: ['numpy', 'pandas', 'pytorch'] }, gap: { libraries: ['numpy', 'pytorch'] }, roadmap_with_courses: { libraries: { numpy: { courses: [] }, pytorch: { courses: [] } } } },
    },
    _formData: { gpa: 3.2, field_of_study: 'Computer Science', skills: ['Python', 'SQL', 'Pandas'] },
  }
  let container, root
  const button = text => [...container.querySelectorAll('button')].find(el => el.textContent === text)
  beforeEach(async () => {
    global.IS_REACT_ACT_ENVIRONMENT = true
    window.history.replaceState({}, '')
    HTMLElement.prototype.scrollIntoView = vi.fn()
    localStorage.clear(); sessionStorage.clear(); localStorage.setItem('lang', 'en'); clearLLMSettings()
    api.getRecommendationState.mockResolvedValue({ progress: {} })
    api.getTrialStatus.mockResolvedValue({ available: false, remaining: 0, total: 3 })
    api.saveRoadmapProgress.mockResolvedValue({}); api.saveCourseFilterPreferences.mockResolvedValue({})
    container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
    await act(async () => root.render(<AppProvider><Results results={result} /></AppProvider>))
  })
  afterEach(() => { act(() => root.unmount()); container.remove(); vi.clearAllMocks(); vi.restoreAllMocks() })

  test('four tabs retain the selected career without duplicate charts', async () => {
    const tabs = [...container.querySelectorAll('[role="tab"]')]
    expect(tabs).toHaveLength(4)
    await act(async () => { tabs[0].focus(); Simulate.keyDown(tabs[0], { key: 'ArrowRight' }) })
    expect(document.activeElement).toBe(tabs[1])
    expect(tabs[1].getAttribute('aria-selected')).toBe('true')
    await act(async () => container.querySelector('.careerSelect[data-profession="Data Scientist"]').click())
    await act(async () => tabs[0].click())
    expect(container.querySelector('.bestName').textContent).toBe('Data Scientist')
    expect(container.querySelector('.bestRank').textContent).toContain('Selected profession')
    await act(async () => tabs[3].click())
    const backCrumb = container.querySelector('header nav ol li button')
    expect(backCrumb.textContent).toBe('Results')
    await act(async () => backCrumb.click())
    expect(container.querySelector('.bestName').textContent).toBe('Data Scientist')
    expect(container.querySelector('.signalRadar,.skillGapRadar,.chartControls')).toBeNull()
  })

  test.each([0, 2, 3])('with %s known skills the overview has no second skill list and no binary radar', async known => {
    const full = ['python', 'sql', 'r']
    const edited = { ...result, session_id: `gap-${known}`, _formData: { ...result._formData, skills: full.slice(0, known) },
      roadmaps_by_profession: { ...result.roadmaps_by_profession, 'Data Analyst': { full: { programming: full }, gap: { programming: full.slice(known) } } } }
    const onEditProfile = vi.fn()
    await act(async () => root.render(<AppProvider><Results results={edited} onEditProfile={onEditProfile} /></AppProvider>))
    expect(container.querySelector('.gapAssessment')).toBeNull()
    expect(container.textContent).not.toContain(translations.en.review.skillGapsToggle)
    expect(container.querySelector('.skillGapRadar,.methodTable')).toBeNull()
    if (!known) {
      await act(async () => button(translations.en.review.addSkills).click())
      expect(onEditProfile).toHaveBeenCalledWith(edited._formData)
    } else expect(container.textContent).not.toContain(translations.en.review.incompleteProfile)
    await act(async () => button(translations.en.results.viewFullRoadmap).click())
    expect(container.querySelector('.roadmapHint').textContent).toContain('Data Analyst')
    expect(JSON.stringify(edited.roadmaps_by_profession['Data Analyst'].gap.programming)).toBe(JSON.stringify(full.slice(known)))
  })

  test.each(['en', 'ru', 'kk'])('live two-factor scoring shows a single v3 table without TF-IDF or trend in %s', async lang => {
    localStorage.setItem('lang', lang)
    const liveResult = {
      ...result,
      final_scores: { 'Data Analyst': .962, 'Data Scientist': .51 },
      skill_scores: { 'Data Analyst': .6, 'Data Scientist': .3 },
      demand_scores: {
        'Data Analyst': { market_share: .16, market_signal: .4, vacancies: 160 },
        'Data Scientist': { market_share: .25, market_signal: .5, vacancies: 250 },
      },
      scoring_weights: { skill_matcher: .85, demand_market_share: .15 },
    }
    await act(async () => root.render(<AppProvider key={lang} initialLanguage={lang}><Results results={liveResult} /></AppProvider>))
    await act(async () => container.querySelector('.formulaTrigger').click())
    const scoring = container.querySelector('[data-scoring-method="live"]')
    expect(scoring).not.toBeNull()
    const text = translations[lang].shell.scoring
    expect(scoring.textContent).toContain(text.liveIntro)
    expect(scoring.textContent).toContain(text.skillMatch)
    expect(scoring.textContent).toContain(text.marketShare)
    expect(scoring.textContent).toContain('85%')
    expect(scoring.textContent).toContain('15%')
    expect(scoring.querySelectorAll('table')).toHaveLength(1)
    expect(scoring.querySelectorAll('tbody tr')).toHaveLength(2)
    expect(scoring.querySelector('tfoot').textContent).toContain(lang === 'en' ? '96.2 / 100' : '96,2 / 100')
    expect(scoring.textContent).not.toMatch(/TF-IDF|Historical trend|skills up to 35/)
    expect(api.sendChatStream).not.toHaveBeenCalled()
  })

  test.each(['en', 'ru', 'kk'])('legacy and fallback results show a concise legacy-method note without TF-IDF details in %s', async lang => {
    localStorage.setItem('lang', lang)
    const legacy = {
      ...result,
      user_skills_ranked: [{ skill: 'python', tfidf_weight: .123456, status: 'IT Token' }],
    }
    await act(async () => root.render(<AppProvider key={lang} initialLanguage={lang}><Results results={legacy} /></AppProvider>))
    await act(async () => container.querySelector('.formulaTrigger').click())
    const note = container.querySelector('[data-scoring-method="legacy"]')
    expect(note).not.toBeNull()
    expect(note.textContent).toBe(translations[lang].shell.scoring.legacyNote)
    expect(container.textContent).not.toContain('0.123456')
    expect(container.querySelector('[data-rank-index] strong').textContent).toBe('1')
    expect(container.querySelector('.formulaIndex').textContent).toContain(lang === 'en' ? '95.0' : '95,0')
  })

  test('profile summary shows entered skills without GPA or TF-IDF weights', async () => {
    await act(async () => root.render(<AppProvider><Results results={result} /></AppProvider>))
    const aside = container.querySelector('aside')
    expect(container.querySelector('.contextTools')).toBeNull()
    expect(aside.textContent).not.toContain('Computer Science')
    expect(aside.textContent).not.toContain('GPA')
    expect(aside.textContent).toContain(translations.en.shell.editSkills)
    expect(aside.querySelector('.evaluationInputs')).toBeNull()
  })

  test('skills the server does not know are named, and with none known the ranking is said to be about demand', async () => {
    const show = extra => act(async () => root.render(<AppProvider><Results key={JSON.stringify(extra)} results={{ ...result, ...extra }} /></AppProvider>))
    await show({ _formData: { skills: ['sql', 'asdkjhasd'] }, unrecognized_skills: ['asdkjhasd'] })
    expect(container.textContent).toContain(translations.en.review.unrecognized('asdkjhasd'))
    expect(container.textContent).not.toContain(translations.en.shell.demandEyebrow(2))
    await show({ _formData: { skills: ['asdkjhasd'] }, unrecognized_skills: ['asdkjhasd'] })
    expect(container.textContent).toContain(translations.en.review.unrecognizedAll('asdkjhasd'))
    expect(container.textContent).toContain(translations.en.shell.demandEyebrow(2))
    expect(container.textContent).not.toContain(translations.en.results.initialChat('Data Analyst'))
    await show({ _formData: { skills: ['sql', 'raect'] }, unrecognized_skills: ['raect'], skill_suggestions: { raect: 'react.js' } })
    expect(container.textContent).toContain(translations.en.review.unrecognized('raect (perhaps React)'))
    // Skills the server knows and no vacancy of any profession asks for: again only the number of vacancies decides.
    await show({ _formData: { skills: ['sql'] }, unrecognized_skills: [], skill_scores: { 'Data Analyst': 0, 'Cloud Engineer': 0 } })
    expect(container.textContent).toContain(translations.en.review.noFit)
    expect(container.textContent).toContain(translations.en.shell.demandEyebrow(2))
  })

  test('Best Match limits alternatives to three while All Professions keeps every career without another comparison', async () => {
    const scores = { ...result.final_scores, 'Cloud Engineer': .35, 'Software Engineer': .3, 'Data Engineer': .25, 'Business Analyst': .2, 'Machine Learning Engineer': .1 }
    await act(async () => root.render(<AppProvider><Results results={{ ...result, final_scores: scores }} /></AppProvider>))
    expect(container.querySelectorAll('.alternativeGrid button')).toHaveLength(3)
    expect([...container.querySelectorAll('.alternativeRank')].map(node => node.textContent)).toEqual(['#2', '#3', '#4'])
    await act(async () => container.querySelector('#results-tab-all').click())
    expect(container.querySelectorAll('.careerSelect')).toHaveLength(7)
    expect(container.querySelector('.careerComparisons')).toBeNull()
  })

  test('feedback is contextual to History and remains reachable through More actions', async () => {
    const feedback = [...container.querySelectorAll('.betaCard')].find(card => card.getAttribute('aria-label') === 'Feedback & Ideas').closest('[hidden]')
    expect(feedback.hidden).toBe(true)
    await act(async () => container.querySelector('.actionsDisclosure > button').click())
    const action = [...container.querySelectorAll('.actionsMenu button')].find(el => el.textContent === translations.en.product.shareFeedback)
    expect(action).not.toBeUndefined()
    await act(async () => action.click())
    expect(container.querySelector('#results-tab-history').getAttribute('aria-selected')).toBe('true')
    expect(container.querySelector('.feedbackColumn').hidden).toBe(false)
    expect(container.querySelector('.feedbackColumn form')).not.toBeNull()
    expect(container.querySelector('.historyFeedback')).not.toBeNull()
  })

  test('unavailable preview hides its composer and offers BYOK', async () => {
    api.getRecommendationHistory.mockResolvedValue({ items: [] })
    vi.spyOn(auth, 'useAuth').mockReturnValue({ user: { id: 'preview-owner' }, loading: false })
    await act(async () => container.querySelector('[data-assistant-open]').click())
    expect(container.querySelector('.advisorPreview [data-advisor-composer]')).toBeNull()
    expect(container.querySelector('.advisorPreview .previewQuota')).toBeNull()
    expect(container.querySelector('.advisorPreview').textContent).toContain(translations.en.experience.unavailable)
    await act(async () => container.querySelector('.advisorPreview button').click())
    expect(container.querySelector('.advisorModes button[data-mode="byok"]').getAttribute('aria-pressed')).toBe('true')
    expect(container.querySelector('.advisorByok [data-advisor-composer]')).toBeNull()
    expect(container.querySelector('.advisorByok').textContent.split(translations.en.llm.sessionOnly)).toHaveLength(2)
    await act(async () => saveLLMSettings('gemini', 'polish-test-key'))
    expect(container.querySelectorAll('[data-advisor-composer]')).toHaveLength(1)
    expect(container.querySelector('.advisorByok [data-advisor-composer] .deepModeBtn')).not.toBeNull()
    expect(container.querySelector('.advisorByok [data-advisor-composer] .voiceBtn').hidden).toBe(true)
    expect(api.sendChatStream).not.toHaveBeenCalled()
  })

  test('recording appears only with a supported provider and browser recording capabilities', async () => {
    const devices = Object.getOwnPropertyDescriptor(navigator, 'mediaDevices')
    const audioContext = window.AudioContext
    try {
      Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: undefined })
      window.AudioContext = undefined
      await act(async () => { saveLLMSettings('gemini', 'polish-browser-key'); container.querySelector('[data-assistant-open]').click() })
      const microphone = () => container.querySelector(`button[aria-label="${translations.en.results.voiceRecord}"]`)
      expect(microphone().hidden).toBe(true)
      const getUserMedia = vi.fn()
      Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: { getUserMedia } })
      window.AudioContext = vi.fn()
      await act(async () => root.render(<AppProvider><Results results={result} /></AppProvider>))
      expect(microphone().hidden).toBe(false)
      await act(async () => saveLLMSettings('anthropic', 'polish-browser-key'))
      expect(microphone().hidden).toBe(true)
      expect(getUserMedia).not.toHaveBeenCalled()
    } finally {
      window.AudioContext = audioContext
      if (devices) Object.defineProperty(navigator, 'mediaDevices', devices)
      else delete navigator.mediaDevices
    }
  })

  test('alternative summary, roadmap and PDF stay scoped to the selected profession', async () => {
    await act(async () => container.querySelector('.alternativeGrid button').click())
    expect(container.querySelector('.bestName').textContent).toBe('Data Scientist')
    expect(container.querySelector('.bestRank').textContent).toContain('#2')
    expect(container.querySelector('.bestPanel').textContent).toContain('NumPy')
    await act(async () => button(translations.en.results.viewFullRoadmap).click())
    expect(container.querySelector('.roadmapHint').textContent).toContain('Data Scientist')
    expect(container.querySelector('.learningPanel').textContent).toContain('NumPy')
    const printWindow = { document: { write: vi.fn(), close: vi.fn() }, focus: vi.fn(), print: vi.fn() }
    vi.spyOn(window, 'open').mockReturnValue(printWindow)
    await act(async () => container.querySelector('.actionsDisclosure > button').click())
    await act(async () => button(translations.en.results.downloadPdf).click())
    expect(printWindow.document.write.mock.calls[0][0]).toContain('<div class="prof-name">Data Scientist</div>')
    expect(printWindow.document.write.mock.calls[0][0]).toContain('40.0 / 100')
    const html = printWindow.document.write.mock.calls[0][0]
    expect(html).not.toContain('score-circles')
    expect(html).not.toContain('score-fill')
    expect(html).toContain(translations.en.review.manualProgress)
    expect(html).not.toContain(translations.en.results.courseCatalogNote)
    expect(html).not.toContain(translations.en.review.normalization)
    expect(html).toContain('family=Inter')
    await act(async () => button(translations.en.shell.nav.best).click())
    await act(async () => container.querySelector(`button[aria-label="${translations.en.results.askAiRecommendation}"]`).click())
    expect(container.querySelector('.advisorModal[open] .chatSidebar')).not.toBeNull()
    expect(api.sendTrialMessage).not.toHaveBeenCalled()
  })

  test('compact context retains inputs without duplicated rankings/history/roadmap and actions remain accessible', async () => {
    const aside = container.querySelector('aside')
    expect(aside.querySelector('.sidebarScores')).toBeNull()
    expect(aside.querySelector('.roadmapPreview')).toBeNull()
    expect(container.querySelector('.contextTools')).toBeNull()
    expect(container.querySelector('.sessionNotice').textContent.split(translations.en.beta.guestResultsNotice)).toHaveLength(2)
    const actions = container.querySelector('.actionsDisclosure')
    expect(actions).not.toBeNull()
    const trigger = actions.querySelector('button')
    await act(async () => trigger.click())
    expect(trigger.getAttribute('aria-expanded')).toBe('true')
    for (const label of ['downloadPdf', 'copyRoadmap', 'saveResult', 'newAnalysis']) {
      expect([...actions.querySelectorAll('button')].some(b => b.textContent === translations.en.results[label])).toBe(true)
    }
    expect(container.querySelector('.alternativeGrid button').textContent).toContain('#2')
  })

  test('legacy responses disclose legacy scoring note and unavailable alternative gap data', async () => {
    await act(async () => root.render(<AppProvider><Results results={{ ...result, scoring_weights: undefined, roadmaps_by_profession: undefined }} /></AppProvider>))
    await act(async () => container.querySelector('.formulaTrigger').click())
    expect(container.querySelector('[data-scoring-method="legacy"]').textContent).toBe(translations.en.shell.scoring.legacyNote)
    await act(async () => container.querySelector('.formulaClose').click())
    await act(async () => container.querySelector('.alternativeGrid button').click())
    expect(container.querySelector('.gapUnavailable').textContent).toContain('Skill-gap data is unavailable for this career.')
    expect(container.querySelector('.skillGapRadar')).toBeNull()
  })

  test('saved progress survives selection and lists the steps of the new career in one path', async () => {
    api.getRecommendationState.mockResolvedValueOnce({ progress: { categoryOrder: ['programming'], doneSkills: ['libraries::numpy'] } })
    const savedResult = { ...result, session_id: 'editorial-saved', roadmaps_by_profession: {
      ...result.roadmaps_by_profession,
      'Data Scientist': { ...result.roadmaps_by_profession['Data Scientist'], roadmap_with_courses: {
        libraries: { numpy: { courses: [] }, pytorch: { courses: [] } }, cloud: { aws: { courses: [] } },
      } },
    } }
    await act(async () => root.render(<AppProvider><Results results={savedResult} /></AppProvider>))
    await act(async () => container.querySelector('.alternativeGrid button').click())
    await act(async () => button(translations.en.results.viewFullRoadmap).click())
    expect(container.querySelector('.roadmapProgressPanel').textContent).toContain('1 of 3')
    // The saved category order still leads the path when there is no learning path from the server.
    expect([...container.querySelectorAll('.planNow, .planStep')].map(el => el.dataset.skill)).toEqual(['pytorch', 'aws'])
    expect(container.querySelector('.planDone').textContent).toContain('NumPy')
    await act(async () => new Promise(resolve => setTimeout(resolve, 400)))
    expect(api.saveRoadmapProgress).toHaveBeenLastCalledWith('editorial-saved', expect.objectContaining({
      doneSkills: ['libraries::numpy'], selectedProfession: 'Data Scientist',
    }))
  })
})

describe('editorial All Professions master-detail', () => {
  const names = ['Data Analyst', 'Data Scientist', 'Data Engineer', 'Business Analyst', 'Machine Learning Engineer', 'Software Engineer', 'Cloud Engineer']
  const result = {
    session_id: 'all-professions-test', top_profession: names[4], alternative_profession: names[1],
    final_scores: Object.fromEntries(names.map((name, index) => [name, [.2170, .5600, .4990, .4818, .5611, .3992, .4505][index]])),
    classification_scores: Object.fromEntries(names.map((name, index) => [name, [14, 7, 6, 5, 4, 3, 1][index]])),
    skill_scores: Object.fromEntries(names.map((name, index) => [name, [.1, .7, .2, .4, .3, .6, .5][index]])),
    demand_scores: Object.fromEntries(names.map((name, index) => [name, { trend_score: [.2, .4, .8, .5, .6, .1, .3][index], market_share: [.1, .3, .2, .4, .9, .5, .6][index] }])),
    scoring_weights: { classifier: .2, skill_matcher: .3, demand_trend: .35, demand_market_share: .15 },
    roadmaps_by_profession: Object.fromEntries(names.map((name, index) => [name, {
      full: { programming: ['python', 'sql', `skill-${index}`] }, gap: { programming: [`skill-${index}`] },
      roadmap_with_courses: { programming: { [`skill-${index}`]: { courses: [] } } },
    }])),
    full_roadmap: {}, roadmap_with_courses: {}, _formData: { skills: ['Python', 'SQL'] },
  }
  let container, root
  const rows = () => [...container.querySelectorAll('.careerRanking .careerSelect')]
  const detail = () => container.querySelector('#selected-career-details')
  const button = text => [...container.querySelectorAll('button')].find(el => el.textContent === text)
  const openAll = async () => act(async () => button(translations.en.shell.nav.all).click())
  beforeEach(async () => {
    global.IS_REACT_ACT_ENVIRONMENT = true
    window.history.replaceState({}, '')
    localStorage.clear(); sessionStorage.clear(); localStorage.setItem('lang', 'en'); clearLLMSettings()
    HTMLElement.prototype.scrollIntoView = vi.fn()
    api.getRecommendationState.mockResolvedValue({ progress: {} })
    api.getTrialStatus.mockResolvedValue({ available: false, remaining: 0, total: 3 })
    api.saveRoadmapProgress.mockResolvedValue({}); api.saveCourseFilterPreferences.mockResolvedValue({})
    container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
    await act(async () => root.render(<AppProvider><Results results={result} /></AppProvider>))
    await openAll()
  })
  afterEach(() => { act(() => root.unmount()); container.remove(); vi.clearAllMocks(); vi.restoreAllMocks() })

  test.each([
    ['score', [4, 1, 2, 3, 6, 5, 0]], ['skill', [1, 5, 6, 3, 4, 2, 0]],
    ['trend', [2, 4, 3, 1, 6, 0, 5]], ['market', [4, 6, 5, 3, 1, 2, 0]],
  ])('%s sorts actual data, retaining overall ranks, scores and selection', async (sort, order) => {
    const before = JSON.stringify(result)
    const control = container.querySelector(`.careerSort button[data-sort="${sort}"]`)
    await act(async () => { control.focus(); control.click() })
    expect(rows().map(row => row.dataset.profession)).toEqual(order.map(index => names[index]))
    const overall = [4, 1, 2, 3, 6, 5, 0]
    for (const row of rows()) {
      expect(row.querySelector('.careerRank').textContent).toBe(`#${overall.indexOf(names.indexOf(row.dataset.profession)) + 1}`)
      expect(row.querySelector('.careerRank').getAttribute('aria-label')).toContain(translations.en.results.overallRank)
      const count = result.demand_scores[row.dataset.profession]?.vacancies
      expect(row.querySelector('.careerScore strong').textContent).toBe(count != null ? String(count) : '—')
      expect(row.querySelector('.careerScore small').textContent).toBe(translations.en.shell.openVacancies(count ?? 0))
      expect(row.querySelector('.careerScore').textContent).not.toContain('/ 100')
      if (sort === 'market') expect(row.querySelector('.careerRowMeta').textContent).toBe(`${translations.en.review.demandShare}: ${translations.en.review.marketPercentage(result.demand_scores[row.dataset.profession].market_share)}`)
      else if (sort !== 'score') expect(row.querySelector('.careerRowMeta').textContent).toContain(translations.en.review.index)
      else expect(row.querySelector('.careerRowMeta').textContent).toContain(translations.en.review.skillGaps)
    }
    expect(control.getAttribute('aria-pressed')).toBe('true')
    expect(document.activeElement).toBe(control)
    expect(rows().find(row => row.querySelector('.careerTopBadge')).dataset.profession).toBe(names[4])
    expect(rows().find(row => row.getAttribute('aria-pressed') === 'true').dataset.profession).toBe(names[4])
    expect(container.querySelector('.careerComparisons,.careerSignalSegments')).toBeNull()
    expect(detail()).toBeNull()
    expect(JSON.stringify(result)).toBe(before)
  })

  test('selection stays in the list and one CTA opens the same career with keyboard focus', async () => {
    const row = rows().find(row => row.dataset.profession === names[1])
    await act(async () => { row.focus(); row.click() })
    expect(container.querySelector('#results-tab-all').getAttribute('aria-selected')).toBe('true')
    expect(row.getAttribute('aria-pressed')).toBe('true')
    expect(document.activeElement).toBe(row)
    expect(detail()).toBeNull()
    await act(async () => container.querySelector('.careerSort button[data-sort="trend"]').click())
    const cta = container.querySelector('.careerRowSelected .careerOpen')
    expect(cta.textContent).toBe(translations.en.review.openCareer(names[1]))
    expect(cta.textContent).not.toContain('✓')
    expect(container.querySelectorAll('.allPanel .careerOpen')).toHaveLength(1)
    await act(async () => cta.click())
    expect(container.querySelector('.bestName').textContent).toBe(names[1])
    expect(document.activeElement).toBe(container.querySelector('.bestName'))
    expect(container.querySelector('.bestRank').textContent).toContain('#2')
    expect(container.querySelector('[data-rank-index] strong').textContent).toBe('2')
    await act(async () => container.querySelector('.formulaTrigger').click())
    expect(container.querySelector('.formulaIndex').textContent).toContain('56.0 / 100')
    expect(container.querySelector('[data-scoring-method="legacy"]').textContent).toBe(translations.en.shell.scoring.legacyNote)
    await act(async () => container.querySelector('.formulaClose').click())
    expect(container.querySelector('.bestName').parentElement.textContent).toContain('2 of the 3')
    expect(container.querySelector('.bestPanel').textContent).toContain('Skill-1')
    expect(api.sendChatStream).not.toHaveBeenCalled(); expect(api.sendTrialMessage).not.toHaveBeenCalled()
  })

  test('selected-career details and roadmap retain one career identity across tabs', async () => {
    const hash = window.location.hash
    await act(async () => rows().find(row => row.dataset.profession === names[2]).click())
    await act(async () => container.querySelector('.careerRowSelected .careerOpen').click())
    await act(async () => button(translations.en.results.viewFullRoadmap).click())
    expect(container.querySelector('#results-tab-roadmap').getAttribute('aria-selected')).toBe('true')
    expect(container.querySelector('.roadmapHint').textContent).toContain(names[2])
    expect(container.querySelector('.learningPanel').textContent).toContain('Skill-2')
    expect(window.location.hash).toBe(hash)
    await openAll()
    expect(rows().find(row => row.getAttribute('aria-pressed') === 'true').dataset.profession).toBe(names[2])
    await act(async () => container.querySelector('.careerRowSelected .careerOpen').click())
    expect(container.querySelector('.bestName').textContent).toBe(names[2])
  })

  test('legacy details disclose missing weights and coverage without borrowing top-career skills', async () => {
    await act(async () => root.render(<AppProvider><Results results={{ ...result, scoring_weights: undefined, roadmaps_by_profession: undefined, classification_scores: {}, skill_scores: {}, demand_scores: {}, full_roadmap: { programming: ['top-only'] } }} /></AppProvider>))
    await act(async () => rows().find(row => row.dataset.profession === names[1]).click())
    expect(rows().find(row => row.dataset.profession === names[1]).textContent).toContain(translations.en.review.gapUnavailable)
    await act(async () => container.querySelector('.careerSort button[data-sort="market"]').click())
    expect(rows().find(row => row.dataset.profession === names[1]).textContent).not.toContain('0.0%')
    await act(async () => container.querySelector('.careerRowSelected .careerOpen').click())
    const details = container.querySelector('.bestPanel')
    await act(async () => details.querySelector('.formulaTrigger').click())
    expect(details.querySelector('[data-scoring-method="legacy"]').textContent).toBe(translations.en.shell.scoring.legacyNote)
    expect(details.querySelector('.gapUnavailable').textContent).toContain(translations.en.review.gapUnavailable)
    expect(details.textContent).not.toContain('Top-only')
    expect(details.textContent).not.toMatch(/NaN|Infinity|undefined/)
  })

  test('missing final scores produce an empty ranking without fabricated careers or a details CTA', async () => {
    await act(async () => root.render(<AppProvider><Results results={{ ...result, final_scores: undefined }} /></AppProvider>))
    expect(rows()).toHaveLength(0)
    expect(container.querySelector('.allPanel').textContent).toContain(translations.en.review.rankingEmpty)
    expect(container.querySelector('.careerRowSelected .careerOpen')).toBeNull()
  })

  test('an unavailable saved selection resolves a stable fallback for details, roadmap and persistence', async () => {
    api.getRecommendationState.mockResolvedValueOnce({ progress: { selectedProfession: names[6] } })
    await act(async () => root.render(<AppProvider><Results results={{ ...result, session_id: 'partial-final-saved', final_scores: { [names[1]]: .56, [names[2]]: .4990 } }} /></AppProvider>))
    expect(rows().find(row => row.getAttribute('aria-pressed') === 'true').dataset.profession).toBe(names[1])
    await act(async () => container.querySelector('.careerSort button[data-sort="market"]').click())
    expect(container.querySelector('.marketQualifier').textContent).toContain('among 7 professions')
    expect(rows().every(row => !row.querySelector('.careerRowMeta').textContent.includes('among 7 professions'))).toBe(true)
    await act(async () => container.querySelector('.careerSort button[data-sort="trend"]').click())
    await act(async () => container.querySelector('.careerRowSelected .careerOpen').click())
    expect(container.querySelector('.bestPanel').textContent).toContain('Skill-1')
    expect(container.querySelector('.bestPanel').textContent).not.toContain('Skill-4')
    await act(async () => container.querySelector('.formulaTrigger').click())
    expect(container.querySelector('[data-scoring-method="legacy"]').textContent).toBe(translations.en.shell.scoring.legacyNote)
    await act(async () => container.querySelector('.formulaClose').click())
    await act(async () => button(translations.en.results.viewFullRoadmap).click())
    expect(container.querySelector('.roadmapHint').textContent).toContain(names[1])
    await act(async () => new Promise(resolve => setTimeout(resolve, 400)))
    expect(api.saveRoadmapProgress).toHaveBeenLastCalledWith('partial-final-saved', expect.objectContaining({ selectedProfession: names[1] }))
  })

  test('restored career and completion survive sorting and opening details', async () => {
    api.getRecommendationState.mockResolvedValueOnce({ progress: { selectedProfession: names[6], doneSkills: ['programming::skill-6'] } })
    await act(async () => root.render(<AppProvider><Results results={{ ...result, session_id: 'all-saved-history' }} /></AppProvider>))
    expect(rows().find(row => row.getAttribute('aria-pressed') === 'true').dataset.profession).toBe(names[6])
    for (const row of rows()) { expect(row.tagName).toBe('BUTTON'); expect(row.tabIndex).toBe(0) }
    await act(async () => container.querySelector('.careerSort button[data-sort="skill"]').click())
    await act(async () => container.querySelector('.careerRowSelected .careerOpen').click())
    expect(document.activeElement).toBe(container.querySelector('.bestName'))
    await act(async () => container.querySelector('#results-tab-roadmap').click())
    expect(container.querySelector('.roadmapProgressPanel').textContent).toContain('1 of 1')
  })
})

describe('editorial Learning Roadmap', () => {
  const pythonCourses = [
    { title: 'Python practice', platform: 'Udemy', rating: 4.5, num_reviews: 32, course_url: 'https://example.com/python', description: 'Practice Python.', certificate: true, price_type: 'paid', price: 19, language: 'en', level: 'Beginner' },
    { title: 'Python на русском', platform: 'Coursera', rating: 4.2, num_reviews: 9, certificate: false, price_type: 'free', price: 0, language: 'ru', difficulty: 'Intermediate', access: 'audit', checked_at: '2026-12-14' },
  ]
  const roadmap = { programming: { python: { courses: pythonCourses }, r: { courses: [{ title: null, platform: null, rating: null, num_reviews: null, course_url: null }] } }, libraries: { pandas: { courses: [] }, numpy: { courses: [] } }, analyst_tools: { tableau: { courses: [] } } }
  const result = {
    session_id: 'roadmap-test', top_profession: 'Data Analyst', alternative_profession: 'Cloud Engineer',
    final_scores: { 'Data Analyst': .8, 'Cloud Engineer': .6 }, skill_scores: {}, classification_scores: {}, demand_scores: {},
    full_roadmap: {}, roadmap_with_courses: roadmap, _formData: { skills: ['SQL'] },
    roadmaps_by_profession: { 'Data Analyst': { roadmap_with_courses: roadmap }, 'Cloud Engineer': { roadmap_with_courses: { cloud: { docker: { courses: [] }, kubernetes: { courses: [] } } } } },
  }
  let container, root
  const click = async el => act(async () => el.click())
  const skill = name => container.querySelector(['.planNow', '.planStep', '.roadmapSkillDone'].map(kind => `${kind}[data-skill="${name}"]`).join(', '))
  const stepOrder = () => [...container.querySelectorAll('.planNow, .planStep')].map(el => el.dataset.skill)
  const checkbox = name => container.querySelector(`input[type="checkbox"][aria-label="${name}"]`)
  const courseTitles = () => [...container.querySelectorAll('.courseTitle')].map(el => el.textContent)
  const openRoadmap = async () => click(container.querySelector('#results-tab-roadmap'))
  const settleWrites = async () => act(async () => new Promise(resolve => setTimeout(resolve, 400)))
  const render = async value => act(async () => root.render(<AppProvider><Results results={value} /></AppProvider>))

  beforeEach(async () => {
    global.IS_REACT_ACT_ENVIRONMENT = true
    window.history.replaceState({}, '')
    localStorage.clear(); sessionStorage.clear(); localStorage.setItem('lang', 'en'); clearLLMSettings()
    HTMLElement.prototype.scrollIntoView = vi.fn()
    api.getRecommendationState.mockResolvedValue({ progress: {} })
    api.getTrialStatus.mockResolvedValue({ available: false, remaining: 0, total: 3 })
    api.saveRoadmapProgress.mockResolvedValue({}); api.saveCourseFilterPreferences.mockResolvedValue({})
    api.filterCourses.mockResolvedValue({ courses_by_skills: { python: pythonCourses } })
    api.getProgressImpact.mockResolvedValue({
      profession: 'Data Analyst',
      marked_count: 1,
      key_skills_before: 1,
      key_skills_after: 2,
      key_skills_total: 6,
      demand_coverage_before: 0.25,
      demand_coverage_after: 0.5,
      ready_vacancies_before: 3,
      ready_vacancies_after: 7,
      rank_before: 2,
      rank_after: 1,
      total_professions: 20,
      score_before: 0.72,
      score_after: 0.85,
    })
    container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
    await render(result); await openRoadmap()
  })
  afterEach(() => { act(() => root.unmount()); container.remove(); vi.clearAllMocks(); vi.restoreAllMocks() })

  test('manual skill completion updates counts, prerequisites and the unchanged debounced payload', async () => {
    expect(container.querySelector('[role="progressbar"]').getAttribute('aria-valuenow')).toBe('0')
    expect(container.querySelector('.roadmapProgressPanel').textContent).toContain('0 of 5')
    expect(skill('python').querySelector('a[href="/learn/python"]')).not.toBeNull()
    expect(container.querySelector('a[href="/learn/python"]')).not.toBeNull()
    await act(async () => Simulate.change(checkbox('Python'), { target: { checked: true } }))
    expect(checkbox('Python').checked).toBe(true)
    expect(skill('python').querySelector('a[href="/learn/python"]')).toBeNull()
    expect(container.querySelector('[role="progressbar"]').getAttribute('aria-valuenow')).toBe('20')
    expect(container.querySelector('.roadmapProgressPanel').textContent).toContain('1 of 5')
    expect(container.querySelector('.roadmapProgressPanel').textContent).toContain('4 steps left')
    expect(container.querySelector('.roadmapSummary')).toBeNull()
    expect(skill('python').textContent).toContain('Manually completed')
    await click([...container.querySelectorAll('.roadmapViewToggle button')].find(b => b.textContent === translations.en.plan.viewDependencies))
    expect(container.querySelector('.dependencyNode[data-skill="pandas"]').textContent).toContain('Ready')
    await click([...container.querySelectorAll('.roadmapViewToggle button')].find(b => b.textContent === translations.en.plan.viewSteps))
    await settleWrites()
    expect(api.saveRoadmapProgress).toHaveBeenLastCalledWith('roadmap-test', { doneSkills: ['programming::python'], categoryOrder: ['programming', 'libraries', 'analyst_tools'], skillOrders: { programming: ['python', 'r'], libraries: ['pandas', 'numpy'], analyst_tools: ['tableau'] }, selectedProfession: 'Data Analyst', priority: [], weeklyHours: null, remindWeekly: false })
    await act(async () => Simulate.change(checkbox('Python'), { target: { checked: false } }))
    expect(checkbox('Python').checked).toBe(false)
    expect(container.querySelector('[role="progressbar"]').getAttribute('aria-valuenow')).toBe('0')
    await click([...container.querySelectorAll('.roadmapViewToggle button')].find(b => b.textContent === translations.en.plan.viewDependencies))
    expect(container.querySelector('.dependencyNode[data-skill="pandas"]').textContent).toContain('Needs prerequisites')
  })

  test('closer card appears in overview only after marking a skill and updates live without reload', async () => {
    await click(container.querySelector('#results-tab-best'))
    expect(container.querySelector('[data-closer-card]')).toBeNull()
    expect(api.getProgressImpact).not.toHaveBeenCalled()

    await openRoadmap()
    await act(async () => Simulate.change(checkbox('Python'), { target: { checked: true } }))
    await act(async () => Simulate.change(checkbox('R'), { target: { checked: true } }))
    await act(async () => Simulate.change(checkbox('R'), { target: { checked: false } }))
    await settleWrites()
    // The plan shows what the marks changed, with a way to the vacancies.
    expect(api.getProgressImpact).toHaveBeenCalledTimes(1)
    const impact = container.querySelector('.planImpact')
    expect(impact.textContent).toContain(translations.en.plan.impact(3, 7))
    expect(impact.textContent).toContain(translations.en.plan.impactRank(2, 1, 20))
    await click(impact.querySelector('button'))
    expect(container.querySelector('#results-tab-best').getAttribute('aria-selected')).toBe('true')
    await settleWrites()
    expect(api.getProgressImpact).toHaveBeenLastCalledWith(
      'Data Analyst',
      ['SQL'],
      ['programming::python'],
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    )
    const closer = container.querySelector('[data-closer-card]')
    expect(closer).not.toBeNull()
    expect(closer.textContent).toContain('Closer to this role')
    expect(closer.textContent).toContain('1 of 6')
    expect(closer.textContent).toContain('2 of 6')
    expect(closer.textContent).toContain('25%')
    expect(closer.textContent).toContain('50%')
    expect(closer.textContent).toContain('#2 → #1')
    expect(closer.textContent).toContain('not a verified skill level')
  })

  // The list is light: a card's full result comes from its own address.
  const serveHistory = () => {
    const send = api.getRecommendationHistory.getMockImplementation()
    const full = {}
    api.getRecommendationHistory.mockImplementation(async () => {
      const { items } = await send()
      for (const item of items) full[item.results.session_id] = item.results
      return { items: items.map(({ results: { session_id, top_profession, final_scores, _formData }, ...item }) => ({ ...item, results: { session_id, top_profession, final_scores, _formData } })) }
    })
    api.getRecommendationState.mockImplementation(async id => full[id] ? { results: full[id], progress: {} } : { progress: {} })
  }

  test('signed-in user sees skill and vacancy diff compared with the previous history entry', async () => {
    vi.spyOn(auth, 'useAuth').mockReturnValue({ user: { id: 'u1', display_name: 'Test' }, loading: false })
    api.getRecommendationHistory.mockResolvedValue({
      items: [{
        id: 'older-session',
        createdAt: '2026-11-20T10:00:00Z',
        top_profession: 'Data Analyst',
        selectedProfession: 'Data Analyst',
        results: {
          ...result,
          session_id: 'older-session',
          demand_scores: {
            ...result.demand_scores,
            'Data Analyst': { market_share: 0.12, vacancies: 40 },
          },
          roadmaps_by_profession: {
            'Data Analyst': {
              full: { programming: ['python', 'sql', 'r'] },
              gap: { programming: ['python', 'sql', 'r'] },
              roadmap_with_courses: {},
            },
          },
        },
        progress: {},
      }],
    })
    serveHistory()
    const currentWithVacancies = {
      ...result,
      session_id: 'current-session',
      demand_scores: {
        ...result.demand_scores,
        'Data Analyst': { market_share: 0.14, vacancies: 55 },
      },
      roadmaps_by_profession: {
        'Data Analyst': {
          full: { programming: ['python', 'sql', 'r'] },
          gap: { programming: ['r'] },
          roadmap_with_courses: roadmap,
        },
      },
    }
    await render(currentWithVacancies)
    await click(container.querySelector('#results-tab-best'))
    const prevCard = container.querySelector('[data-previous-visit]')
    expect(prevCard).not.toBeNull()
    expect(prevCard.textContent).toContain('0 of 3')
    expect(prevCard.textContent).toContain('2 of 3')
    expect(prevCard.textContent).toContain('40')
    expect(prevCard.textContent).toContain('55')
  })

  test('previous visit card names the day in words and skips a result from the same day', async () => {
    vi.spyOn(auth, 'useAuth').mockReturnValue({ user: { id: 'u1', display_name: 'Test' }, loading: false })
    const older = createdAt => ({ id: `older-${createdAt}`, createdAt, top_profession: 'Data Analyst', selectedProfession: 'Data Analyst', progress: {},
      results: { ...result, session_id: `older-${createdAt}`, demand_scores: { ...result.demand_scores, 'Data Analyst': { market_share: 0.12, vacancies: 40 } },
        roadmaps_by_profession: { 'Data Analyst': { full: { programming: ['python', 'sql', 'r'] }, gap: { programming: ['python', 'sql', 'r'] }, roadmap_with_courses: {} } } } })
    const current = { ...result, session_id: 'current-same-day', demand_scores: { ...result.demand_scores, 'Data Analyst': { market_share: 0.14, vacancies: 55 } },
      roadmaps_by_profession: { 'Data Analyst': { full: { programming: ['python', 'sql', 'r'] }, gap: { programming: ['r'] }, roadmap_with_courses: roadmap } } }
    api.getRecommendationHistory.mockResolvedValue({ items: [older(new Date(Date.now() - 2 * 60 * 60 * 1000).toISOString())] }); serveHistory()
    await render(current)
    await click(container.querySelector('#results-tab-best'))
    expect(container.querySelector('[data-previous-visit]')).toBeNull()

    act(() => root.unmount()); root = createRoot(container)
    api.getRecommendationHistory.mockResolvedValue({ items: [older('2026-11-20T10:00:00Z')] }); serveHistory()
    await render({ ...current, session_id: 'current-later' })
    await click(container.querySelector('#results-tab-best'))
    expect(container.querySelector('#previous-visit-title').textContent).toContain('November 20')
  })

  test('an old result opened again is not compared with a later one', async () => {
    vi.spyOn(auth, 'useAuth').mockReturnValue({ user: { id: 'u1', display_name: 'Test' }, loading: false })
    const made = (id, createdAt) => ({ id, createdAt, top_profession: 'Data Analyst', selectedProfession: 'Data Analyst', progress: {}, results: { ...result, session_id: id } })
    api.getRecommendationHistory.mockResolvedValue({ items: [made('later-one', '2026-12-10T10:00:00Z'), made('opened-one', '2026-11-20T10:00:00Z')] }); serveHistory()
    await render({ ...result, session_id: 'opened-one' })
    await click(container.querySelector('#results-tab-best'))
    expect(container.querySelector('[data-previous-visit]')).toBeNull()
    expect(api.getRecommendationState).not.toHaveBeenCalledWith('later-one')
  })

  test('PDF lists matching vacancies, the market for the profession and marked skills', async () => {
    api.getVacancyMatches.mockResolvedValue({
      total: 82, ready: [{ title: 'Junior Data Analyst', company: 'Kaspi', seniority: 'junior', url: 'https://example.com/a', matched_skills: ['sql'], missing_skills: [], source: 'freehire' }],
      almost: [{ title: 'BI Analyst', company: 'Halyk', url: 'https://example.com/b', matched_skills: ['sql'], missing_skills: ['tableau'], source: 'freehire' }],
      breakdown: { place: { country: 29, remote: 53 }, seniority: { junior: 7, unknown: 35 }, sources: {} },
    })
    act(() => root.unmount()); root = createRoot(container)
    await render({ ...result, session_id: 'pdf-session' }); await openRoadmap()
    await act(async () => Simulate.change(checkbox('Python'), { target: { checked: true } }))
    const printWindow = { document: { write: vi.fn(), close: vi.fn() }, focus: vi.fn(), print: vi.fn() }
    vi.spyOn(window, 'open').mockReturnValue(printWindow)
    await click(container.querySelector('.actionsDisclosure > button'))
    await act(async () => [...container.querySelectorAll('button')].find(item => item.textContent.includes('Download PDF')).click())
    const html = printWindow.document.write.mock.calls[0][0]
    expect(html).toContain('Junior Data Analyst')
    expect(html).toContain('href="https://example.com/a"')
    expect(html).toContain('BI Analyst')
    expect(html).toContain('Tableau')
    expect(html).toContain('In Kazakhstan')
    expect(html).toContain('☑')
    expect(html).toContain('/learn/python')
  })

  test('the PDF waits for the vacancies, and is still made when they fail to load', async () => {
    let answer
    api.getVacancyMatches.mockImplementation(() => new Promise((resolve, reject) => { answer = { resolve, reject } }))
    act(() => root.unmount()); root = createRoot(container)
    await render({ ...result, session_id: 'pdf-early' })
    await click(container.querySelector('.actionsDisclosure > button'))
    const button = () => [...container.querySelectorAll('button')].find(item => item.textContent.includes('Download PDF'))
    expect(button().disabled).toBe(true)
    await act(async () => answer.reject(new Error('offline')))
    expect(button().disabled).toBe(false)
  })

  test('dependency cards expose real missing and profile-satisfied prerequisites without imposing course gates', async () => {
    expect(container.querySelector('.planNow').dataset.skill).toBe('python')
    expect(container.querySelector('.courseTitle').closest('button').disabled).toBe(false)
    expect(container.querySelector('.dependencyPanel')).toBeNull()
    await click([...container.querySelectorAll('.roadmapViewToggle button')].find(b => b.textContent === translations.en.plan.viewDependencies))
    const pandas = container.querySelector('.dependencyNode[data-skill="pandas"]')
    expect(pandas.textContent).toContain('Python'); expect(pandas.textContent).toContain('Missing')
    const tableau = container.querySelector('.dependencyNode[data-skill="tableau"]')
    expect(tableau.textContent).toContain('SQL'); expect(tableau.textContent).toContain('From profile')
    expect(container.querySelector('.dependencyPanel').textContent).not.toContain('SQL Server')
  })

  test('the plan follows the learning path from the server, with hours and what each step gives', async () => {
    api.getLearningPath.mockResolvedValue({ profession: 'Data Analyst', total: 20, ready_before: 2, steps: [
      { category: 'analyst_tools', skill: 'tableau', hours: 15, hours_estimated: true, share: 0.4, unlocks: 3, gain: 3, ready_after: 5 },
      { category: 'programming', skill: 'python', hours: 12, hours_estimated: false, share: 0.6, unlocks: 0, gain: 0, ready_after: 5 },
    ] })
    act(() => root.unmount()); root = createRoot(container)
    await render({ ...result, session_id: 'path-order' }); await openRoadmap()
    expect(api.getLearningPath).toHaveBeenLastCalledWith('Data Analyst', ['SQL'], 'en', expect.objectContaining({ signal: expect.any(AbortSignal) }))
    expect(stepOrder()).toEqual(['tableau', 'python', 'r', 'pandas', 'numpy'])
    const now = container.querySelector('.planNow')
    expect(now.textContent).toContain(translations.en.plan.stepOf(1, 5))
    expect(now.textContent).toContain(translations.en.plan.readyAfterFirst(5))
    expect(now.textContent).toContain(translations.en.plan.hours(15, true))
    expect(skill('python').textContent).toContain(translations.en.plan.share(60))
    expect(container.querySelector('.planSummary').textContent).toContain(translations.en.plan.summary(2, 5, 20))
    expect(container.querySelector('.planSummary').textContent).toContain(translations.en.plan.totalHours(27))
    // Without hours for every step there are no dates; the guest gets no Telegram reminder.
    expect(container.querySelector('.planDue')).toBeNull()
    expect(container.querySelector('.planRemind')).toBeNull()
    expect(container.querySelector('#plan-project-title').textContent).toBe(portfolioProject('Data Analyst', 'en').title)
    // Marking the current step moves the next one up.
    await act(async () => Simulate.change(checkbox('Tableau'), { target: { checked: true } }))
    expect(container.querySelector('.planNow').dataset.skill).toBe('python')
    expect(container.querySelector('.planDone').textContent).toContain('Tableau')
    // The overview's next step is the plan's next step.
    await click(container.querySelector('#results-tab-best'))
    expect(container.querySelector('.bestPanel').textContent).toContain('Python')
  })

  test('a weekly pace puts a date on each step and is saved with the progress', async () => {
    const steps = ['python', 'r', 'pandas', 'numpy', 'tableau'].map((skill, index) => ({ category: 'x', skill, hours: 10 * (index + 1), hours_estimated: true, share: 0.1, unlocks: 0, gain: 0, ready_after: 0 }))
    api.getLearningPath.mockResolvedValue({ profession: 'Data Analyst', total: 4, ready_before: 0, steps })
    const inDays = days => {
      const day = new Date(); day.setDate(day.getDate() + days)
      return formatDay([day.getFullYear(), day.getMonth() + 1, day.getDate()].map(part => String(part).padStart(2, '0')).join('-'), 'en')
    }
    act(() => root.unmount()); root = createRoot(container)
    await render({ ...result, session_id: 'paced' }); await openRoadmap()
    await act(async () => Simulate.change(container.querySelector('.planPace select'), { target: { value: '5' } }))
    // 10 h at 5 h a week is two weeks; the five steps take 150 h, 30 weeks.
    expect(container.querySelector('.planNow .planDue').textContent).toBe(translations.en.plan.dueBy(inDays(14)))
    expect(container.querySelector('.planPace').textContent).toContain(translations.en.plan.finishBy(inDays(210)))
    await settleWrites()
    expect(api.saveRoadmapProgress).toHaveBeenLastCalledWith('paced', expect.objectContaining({ weeklyHours: 5, remindWeekly: false }))
  })

  test('signed-in learners can turn on the Monday reminder, which is restored with the progress', async () => {
    vi.spyOn(auth, 'useAuth').mockReturnValue({ user: { id: 'u1', display_name: 'Test' }, loading: false })
    api.getRecommendationHistory.mockResolvedValue({ items: [] })
    api.getRecommendationState.mockResolvedValueOnce({ progress: { weeklyHours: 3, remindWeekly: true } })
    act(() => root.unmount()); root = createRoot(container)
    await render({ ...result, session_id: 'reminded' }); await openRoadmap()
    expect(container.querySelector('.planPace select').value).toBe('3')
    const remind = container.querySelector('.planRemind input')
    expect(remind.checked).toBe(true)
    expect(container.querySelector('.planRemind a').getAttribute('href')).toBe('/#applications')
    await act(async () => Simulate.change(remind, { target: { checked: false } }))
    await settleWrites()
    expect(api.saveRoadmapProgress).toHaveBeenLastCalledWith('reminded', expect.objectContaining({ weeklyHours: 3, remindWeekly: false }))
  })

  test('a course link can be reported as broken once inside the course modal, not repeated on cards', async () => {
    const trackSpy = vi.spyOn(usage, 'track')
    await click(skill('python').querySelector('.moreCoursesSummary'))
    expect(skill('python').querySelectorAll('.courseBrokenBtn')).toHaveLength(0)
    const buttons = [...skill('python').querySelectorAll('button.course')]
    const noLinkCard = buttons.find(btn => !btn.closest('.courseWrap').querySelector('a[href^="https://example.com/python"]'))
    const linkedCard = buttons.find(btn => btn.closest('.courseWrap').querySelector('a[href^="https://example.com/python"]'))
    if (noLinkCard) {
      await click(noLinkCard)
      expect(document.querySelector('.modalBox .courseBrokenBtn')).toBeNull()
      await click(document.querySelector('.modalClose'))
    }
    await click(linkedCard)
    const reportBtn = document.querySelector('.modalBox .courseBrokenBtn')
    expect(reportBtn).not.toBeNull()
    await click(reportBtn)
    expect(trackSpy).toHaveBeenCalledWith('course_broken', 'results', 'example.com/python')
    expect(document.querySelector('.modalBox .courseBrokenBtn')).toBeNull()
    expect(document.querySelector('.modalBox [role="status"]').textContent).toBe(translations.en.results.courseBrokenThanks)
    trackSpy.mockRestore()
    expect(brokenLinkDetail('https://www.coursera.org/learn/sql?utm=x#top')).toBe('coursera.org/learn/sql')
  })

  test('a step with practice shows tasks solved in this browser and offers to mark it once most are solved', async () => {
    const python = () => skill('python').querySelector('.practiceBlock')
    expect(python().textContent).toContain(translations.en.shell.practiceMeta(24))
    expect(python().querySelector('.practicePassed')).toBeNull()
    localStorage.setItem('careerflow-learn-python', JSON.stringify({ solved: ['t1', 't2', 't3'] }))
    act(() => root.unmount()); root = createRoot(container)
    await render({ ...result, session_id: 'practice-some' }); await openRoadmap()
    expect(python().textContent).toContain(translations.en.plan.practiceSolved(3, 24))
    expect(python().querySelector('.practicePassed')).toBeNull()
    localStorage.setItem('careerflow-learn-python', JSON.stringify({ solved: Array.from({ length: 15 }, (_, i) => `t${i}`) }))
    act(() => root.unmount()); root = createRoot(container)
    await render({ ...result, session_id: 'practice-most' }); await openRoadmap()
    await click(python().querySelector('.practicePassed button'))
    expect(container.querySelector('.roadmapProgressPanel').textContent).toContain('1 of 5')
    expect(skill('python').querySelector('.practicePassed')).toBeNull()
    localStorage.removeItem('careerflow-learn-python')
  })

  test('the overview waits for the live count and the path instead of showing numbers that change', async () => {
    window.history.replaceState({}, '')
    let answerPath, answerMarket
    api.getLearningPath.mockReturnValue(new Promise(resolve => { answerPath = resolve }))
    api.getMarket.mockReturnValue(new Promise(resolve => { answerMarket = resolve }))
    act(() => root.unmount()); root = createRoot(container)
    await render({ ...result, session_id: 'waiting', demand_scores: { ...result.demand_scores, 'Data Analyst': { ...result.demand_scores?.['Data Analyst'], vacancies: 227 } } })
    const next = () => container.querySelector('[aria-labelledby="next-step-title"]')
    expect(next().querySelector('strong')).toBeNull()
    expect(next().querySelector('[role="status"], [aria-busy="true"]')).not.toBeNull()
    expect(container.textContent).not.toContain('227')
    await act(async () => {
      answerPath({ profession: 'Data Analyst', total: 20, ready_before: 2, steps: [{ category: 'analyst_tools', skill: 'tableau', hours: 15, hours_estimated: true, share: 0.4, unlocks: 3, gain: 3, ready_after: 5 }] })
      answerMarket({ series: [], snapshot: { open: 209, country: 1, remote: 1, sources: {} }, professions: [], skills: [] })
    })
    expect(next().querySelector('strong').textContent).toMatch(/tableau/i)
    expect(container.textContent).toContain('209')
  })

  test('without a learning path the plan keeps the roadmap order and says so on failure', async () => {
    api.getLearningPath.mockRejectedValue(new Error('down'))
    act(() => root.unmount()); root = createRoot(container)
    await render({ ...result, session_id: 'path-failed' }); await openRoadmap()
    expect(stepOrder()).toEqual(['python', 'r', 'pandas', 'numpy', 'tableau'])
    expect(container.querySelector('.roadmapProgressPanel').textContent).toContain(translations.en.plan.unordered)
    expect(container.querySelector('.courseFilterPanel .courseFilterGrid')).not.toBeNull()
    expect(container.querySelector('.courseFilterPanel').open).toBe(false)
  })

  test.each([
    [0, 'with', ['Python practice'], { has_certificate: true }],
    [1, 'free', ['Python на русском'], { price_types: ['free'] }],
    [2, 'ru', ['Python на русском'], { languages: ['ru'] }],
    [3, 'Udemy', ['Python practice'], { platforms: ['Udemy'] }],
    [4, 'Intermediate', ['Python на русском'], { levels: ['Intermediate'] }],
  ])('filter %s retains selected values and request contract without changing the skill denominator', async (index, value, titles, backendFilters) => {
    const controls = container.querySelectorAll('.courseFilterGrid select')
    expect(controls).toHaveLength(5)
    expect([...controls].every(control => control.closest('label').textContent.trim())).toBe(true)
    await act(async () => Simulate.change(controls[index], { target: { value } }))
    expect(controls[index].value).toBe(value)
    expect(courseTitles()).toEqual(titles)
    expect(api.filterCourses).toHaveBeenLastCalledWith(['python', 'r', 'pandas', 'numpy', 'tableau'], backendFilters, 'en')
    expect(container.querySelector('.roadmapProgressPanel').textContent).toContain('0 of 5')
    await click(container.querySelector('.resetFilters'))
    expect([...controls].map(control => control.value)).toEqual(['all', 'all', 'all', 'all', 'all'])
    expect(courseTitles()).toContain('Python на русском')
    await click(skill('python').querySelector('.moreCoursesSummary'))
    expect(courseTitles()).toContain('Python practice')
  })

  test('empty backend matches and failed requests remain usable with completion and filter reset', async () => {
    api.filterCourses.mockResolvedValueOnce({ courses_by_skills: {} })
    await act(async () => Simulate.change(container.querySelectorAll('.courseFilterGrid select')[3], { target: { value: 'edX' } }))
    expect(courseTitles()).toEqual([])
    expect(container.querySelector('.learningPanel').textContent).toContain(translations.en.results.courseEmptyState)
    expect(checkbox('Python').disabled).toBe(false)
    await click(container.querySelector('.resetFilters'))
    api.filterCourses.mockRejectedValueOnce(new Error('Catalog unavailable'))
    await act(async () => Simulate.change(container.querySelectorAll('.courseFilterGrid select')[1], { target: { value: 'paid' } }))
    expect(courseTitles()).toEqual(['Python practice'])
    expect(container.querySelector('.roadmapProgressPanel').textContent).toContain('0 of 5')
  })

  test('courses prioritize one free primary course with an action button, hide extras behind more, and track course_opened everywhere', async () => {
    const trackSpy = vi.spyOn(usage, 'track')
    const pythonBlock = skill('python')
    const courses = pythonBlock.querySelectorAll('.courseWrap')
    // Free course comes first as the primary recommendation; the paid one is tucked inside the disclosure.
    const primary = courses[0]
    expect(primary.textContent).toContain('Python на русском')
    expect(primary.textContent).toContain(translations.en.results.freeAudit)
    expect(primary.textContent).not.toMatch(/Link checked/)
    expect(container.querySelector('[data-course-links-footer]').textContent).toMatch(/Link checked 14 December|Link checked December 14/)
    const primaryLink = primary.querySelector('a')
    expect(primaryLink.className).toContain('courseOpenPrimary')
    expect(primaryLink.href).toBe('https://www.coursera.org/search?query=Python%20%D0%BD%D0%B0%20%D1%80%D1%83%D1%81%D1%81%D0%BA%D0%BE%D0%BC')
    await act(async () => { primaryLink.click() })
    expect(trackSpy).toHaveBeenCalledWith('course_opened', 'results', 'Coursera')

    const more = pythonBlock.querySelector('.moreCourses')
    expect(more).not.toBeNull()
    const moreBtn = more.querySelector('.moreCoursesSummary')
    expect(moreBtn.getAttribute('aria-expanded')).toBe('false')
    expect(moreBtn.textContent).toBe('1 more course')
    expect(more.querySelector('.courseWrap')).toBeNull()
    await click(moreBtn)
    expect(moreBtn.getAttribute('aria-expanded')).toBe('true')
    const secondary = more.querySelector('.courseWrap')
    expect(secondary.textContent).toContain('Python practice')
    expect(secondary.textContent).toContain('4.5'); expect(secondary.textContent).toContain('32'); expect(secondary.textContent).toContain('English'); expect(secondary.textContent).toContain('Beginner'); expect(secondary.textContent).toContain('Paid · Check current price')
    expect(secondary.textContent).not.toContain('Link checked')
    const link = secondary.querySelector('a')
    expect(link.href).toBe('https://example.com/python'); expect(link.target).toBe('_blank'); expect(link.rel).toBe('noopener noreferrer')

    const details = secondary.querySelector('button.course')
    await act(async () => { details.focus(); details.click() })
    expect(container.querySelector('[role="dialog"]').textContent).toContain('Practice Python.')
    const close = container.querySelector('.modalClose'), modalLink = container.querySelector('.modalLink')
    trackSpy.mockClear()
    await act(async () => { modalLink.click() })
    expect(trackSpy).toHaveBeenCalledWith('course_opened', 'results', 'Udemy')
    expect(document.activeElement).toBe(close)
    const reportBroken = container.querySelector('.courseBrokenBtn')
    await act(async () => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', shiftKey: true, cancelable: true })))
    expect(document.activeElement).toBe(reportBroken)
    await act(async () => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', cancelable: true })))
    expect(document.activeElement).toBe(close)
    await act(async () => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' })))
    expect(container.querySelector('[role="dialog"]')).toBeNull()
    expect(document.activeElement).toBe(details)
    expect(container.querySelector('.roadmapProgressPanel').textContent).toContain('0 of 5')

    const practice = pythonBlock.querySelector('a.practiceRow')
    trackSpy.mockClear()
    await act(async () => { practice.click() })
    expect(trackSpy).toHaveBeenCalledWith('course_opened', 'results', 'CareerFlow')

    const missing = skill('r').querySelector('.courseWrap')
    expect(missing.textContent).toContain('Untitled course')
    expect(missing.textContent).not.toMatch(/Free|English|Mixed|NaN|undefined/)
    expect(skill('r').querySelector('.moreCourses')).toBeNull()
    expect(skill('pandas').textContent).toContain(translations.en.results.noCourses)
    trackSpy.mockRestore()
  })

  test('course price shows a known currency and never guesses one for unknown catalog data', async () => {
    const priced = { ...pythonCourses[0], currency: 'USD' }
    await render({ ...result, session_id: 'known-currency', roadmap_with_courses: { ...roadmap, programming: { ...roadmap.programming, python: { courses: [priced] } } }, roadmaps_by_profession: undefined })
    await openRoadmap()
    expect(skill('python').querySelector('.coursePrice').textContent).toBe('19.00 USD')
  })

  test('restored selection, progress and filters use current-career steps and preserve shared completion keys', async () => {
    api.getRecommendationState.mockResolvedValueOnce({ progress: { selectedProfession: 'Cloud Engineer', doneSkills: ['cloud::docker', 'programming::python'], categoryOrder: ['cloud'], skillOrders: { cloud: ['kubernetes', 'docker'] } }, filters: { price: 'paid' } })
    await render({ ...result, session_id: 'restored-roadmap' })
    expect(container.querySelector('.roadmapHint').textContent).toContain('Cloud Engineer')
    expect(container.querySelector('.roadmapProgressPanel').textContent).toContain('1 of 2')
    expect(checkbox('Docker').checked).toBe(true)
    expect(container.querySelectorAll('.courseFilterGrid select')[1].value).toBe('paid')
    api.saveRoadmapProgress.mockClear(); api.saveCourseFilterPreferences.mockClear()
    await settleWrites()
    // Opening a result writes nothing back; the first change sends the restored state with it.
    expect(api.saveRoadmapProgress).not.toHaveBeenCalled()
    expect(api.saveCourseFilterPreferences).not.toHaveBeenCalled()
    await act(async () => Simulate.change(checkbox('Kubernetes'), { target: { checked: true } }))
    await act(async () => Simulate.change(container.querySelectorAll('.courseFilterGrid select')[1], { target: { value: 'free' } }))
    await settleWrites()
    expect(api.saveRoadmapProgress).toHaveBeenLastCalledWith('restored-roadmap', expect.objectContaining({ doneSkills: ['cloud::docker', 'programming::python', 'cloud::kubernetes'], selectedProfession: 'Cloud Engineer' }))
    expect(api.saveCourseFilterPreferences).toHaveBeenLastCalledWith('restored-roadmap', { certificate: 'all', price: 'free', language: 'all', platform: 'all', level: 'all' })
    await act(async () => Simulate.change(checkbox('Kubernetes'), { target: { checked: false } }))
    await click(container.querySelector('#results-tab-best'))
    await click(container.querySelector('.alternativeGrid button'))
    await openRoadmap()
    expect(container.querySelector('.roadmapHint').textContent).toContain('Data Analyst')
    expect(container.querySelector('.roadmapProgressPanel').textContent).toContain('1 of 5')
    expect(checkbox('Python').checked).toBe(true)
  })

  test('course focus and its original trigger survive Results updates while details are open', async () => {
    const details = container.querySelector('button.course')
    await act(async () => { details.focus(); details.click() })
    const link = container.querySelector('.modalLink')
    act(() => link.focus())
    await render({ ...result })
    expect(document.activeElement).toBe(link)
    await act(async () => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' })))
    expect(document.activeElement).toBe(details)
  })

  test('failed progress writes retain the visible manual state and disclose the existing persistence error', async () => {
    api.saveRoadmapProgress.mockRejectedValueOnce(new Error('Storage unavailable'))
    await act(async () => Simulate.change(checkbox('Python'), { target: { checked: true } }))
    await settleWrites()
    expect(checkbox('Python').checked).toBe(true)
    expect(container.textContent).toContain(translations.en.beta.saveError)

    // Sent again when the connection is back, without the person doing anything.
    api.saveRoadmapProgress.mockClear()
    await act(async () => window.dispatchEvent(new Event('online')))
    expect(api.saveRoadmapProgress).toHaveBeenLastCalledWith('roadmap-test', expect.objectContaining({ doneSkills: ['programming::python'] }))
    expect(container.textContent).not.toContain(translations.en.beta.saveError)
  })

  test('a mark made just before leaving the page is still sent', async () => {
    api.saveRoadmapProgress.mockClear()
    await act(async () => Simulate.change(checkbox('Python'), { target: { checked: true } }))
    expect(api.saveRoadmapProgress).not.toHaveBeenCalled()
    act(() => root.unmount())
    expect(api.saveRoadmapProgress).toHaveBeenCalledTimes(1)
    expect(api.saveRoadmapProgress).toHaveBeenCalledWith('roadmap-test', expect.objectContaining({ doneSkills: ['programming::python'] }), { keepalive: true })
    root = createRoot(container)
  })

  test('empty and missing roadmaps show honest zero progress and guests do not acquire persistence', async () => {
    api.saveRoadmapProgress.mockClear(); api.saveCourseFilterPreferences.mockClear()
    await render({ ...result, session_id: undefined, roadmaps_by_profession: undefined, roadmap_with_courses: undefined })
    expect(container.querySelector('.roadmapProgressPanel')).toBeNull()
    expect(container.querySelector('.learningPanel').textContent).toContain('No learning steps are available in this roadmap.')
    expect(container.querySelector('.dependencyPanel')).toBeNull()
    expect(container.querySelector('.planNow')).toBeNull()
    await settleWrites()
    expect(api.saveRoadmapProgress).not.toHaveBeenCalled(); expect(api.saveCourseFilterPreferences).not.toHaveBeenCalled()
  })

  test('legacy alternative course fallback is disclosed without changing its existing data source', async () => {
    await render({ ...result, session_id: 'legacy-roadmap', roadmaps_by_profession: undefined })
    await click(container.querySelector('#results-tab-best'))
    await click(container.querySelector('.alternativeGrid button'))
    await openRoadmap()
    expect(container.querySelector('.learningPanel').textContent).toContain('Career-specific course data is unavailable. Showing the existing fallback roadmap for Data Analyst.')
    expect(container.querySelector('.roadmapHint').textContent).toContain('Cloud Engineer')
    expect(container.querySelector('.roadmapProgressPanel').textContent).toContain('0 of 5')
    expect(courseTitles()).toContain('Python на русском')
    await click(skill('python').querySelector('.moreCoursesSummary'))
    expect(courseTitles()).toContain('Python practice')
  })

  test.each(['en', 'ru', 'kk'])('learning controls and empty labels remain localized and operable in %s', async lang => {
    act(() => root.unmount()); root = createRoot(container)
    localStorage.setItem('lang', lang)
    await render(result); await openRoadmap()
    expect(container.querySelector('.roadmapHint').textContent).toContain(translations[lang].professions['Data Analyst'])
    expect(container.querySelector('.roadmapProgressPanel').getAttribute('aria-label')).toBe(translations[lang].review.manualProgress)
    expect(container.querySelector('.planNowLabel').textContent).toContain(translations[lang].plan.now)
    expect([...container.querySelectorAll('.courseFilterGrid label > span')].map(el => el.textContent)).toEqual(['certificate', 'price', 'language', 'platform', 'level'].map(key => translations[lang].results.courseFilters[key]))
    await act(async () => Simulate.change(checkbox('Python'), { target: { checked: true } }))
    expect(container.querySelector('[role="progressbar"]').getAttribute('aria-valuenow')).toBe('20')
    expect(skill('python').textContent).toContain(translations[lang].review.selfMarked)
    expect(container.querySelector('.roadmapAdvisor')).toBeNull()
    await click(container.querySelector('[data-assistant-open]'))
    expect(container.querySelector('.chatSidebar')).not.toBeNull()
    expect(api.sendTrialMessage).not.toHaveBeenCalled(); expect(api.sendChatStream).not.toHaveBeenCalled()
  })
})

describe('editorial History and Feedback', () => {
  const result = { session_id: 'current-history', persistent: true, top_profession: 'Data Analyst', final_scores: { 'Data Analyst': .8, 'Cloud Engineer': .6 }, skill_scores: {}, classification_scores: {}, demand_scores: {}, roadmap_with_courses: {}, _formData: { skills: ['sql'], gpa: 3.4, field_of_study: 'Computer Science' } }
  const previous = { id: 'previous-record', createdAt: '2026-10-09T12:00:00Z', selectedProfession: 'Cloud Engineer', top_profession: 'Data Analyst', results: { ...result, session_id: 'previous-history' }, progress: { done: [], categoryOrder: [], skillOrders: {} } }
  let container, root, onHistorySelect
  const click = async el => act(async () => el.click())
  const openHistory = async () => click(container.querySelector('#results-tab-history'))
  beforeEach(async () => {
    global.IS_REACT_ACT_ENVIRONMENT = true
    window.history.replaceState({}, '')
    localStorage.clear(); localStorage.setItem('lang', 'en'); clearLLMSettings()
    vi.spyOn(auth, 'useAuth').mockReturnValue({ user: { id: 'test-owner' } })
    api.getRecommendationState.mockResolvedValue({ progress: {} })
    api.saveRoadmapProgress.mockResolvedValue({}); api.saveCourseFilterPreferences.mockResolvedValue({})
    api.clearRecommendationHistory.mockResolvedValue({}); api.submitFeedback.mockResolvedValue({ submitted: true })
    // What a card shows and no more, like the server; opening one loads the rest.
    const light = ({ session_id, top_profession, final_scores, _formData }) => ({ session_id, top_profession, final_scores, _formData })
    api.getRecommendationHistory.mockResolvedValue({ items: [{ ...previous, id: 'current-record', results: light(result), selectedProfession: 'Data Analyst' }, { ...previous, results: light(previous.results) }] })
    api.getRecommendationState.mockImplementation(async id => id === 'previous-history' ? { results: previous.results, progress: {} } : { progress: {} })
    onHistorySelect = vi.fn(); container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
    await act(async () => root.render(<AppProvider><Results results={result} onHistorySelect={onHistorySelect} /></AppProvider>))
    await openHistory()
  })
  afterEach(() => { act(() => root.unmount()); container.remove(); vi.clearAllMocks(); vi.restoreAllMocks() })

  test('current and previous cards use actual selected-career scores, dates and profile data with inspect navigation', async () => {
    const cards = container.querySelectorAll('.historyRecord')
    expect(cards).toHaveLength(2)
    expect(cards[0].textContent).toContain(translations.en.review.currentRecommendation); expect(cards[0].querySelector('.historyRecordScore strong').textContent).toBe('80.0 / 100')
    expect(cards[0].textContent).toContain('Computer Science'); expect(cards[0].textContent).toContain('3.4')
    expect(container.querySelector('.historyPreviousTitle').textContent).toBe('Earlier analyses')
    expect(cards[1].textContent).not.toContain('Earlier analyses'); expect(cards[1].textContent).toContain('Data Analyst'); expect(cards[1].textContent).toContain('80.0 / 100')
    expect(new Date(cards[1].querySelector('time').dateTime).getTime()).toBe(new Date(previous.createdAt).getTime())
    expect(container.querySelector('.historyFeedbackLayout .feedbackColumn form')).not.toBeNull()
    await click(cards[1].querySelector('button'))
    expect(onHistorySelect).toHaveBeenCalledWith(expect.objectContaining({ session_id: 'previous-history' }))
    expect(container.querySelector('#results-tab-best').getAttribute('aria-selected')).toBe('true')
    expect(container.querySelector('.bestName').textContent).toBe('Cloud Engineer')
  })

  test('opening an earlier analysis does not give it the plan of the one on the screen', async () => {
    api.saveRoadmapProgress.mockClear(); api.saveCourseFilterPreferences.mockClear()
    api.getRecommendationState.mockResolvedValueOnce({ results: { ...result, session_id: 'previous-history' }, progress: {} })
      .mockReturnValue(new Promise(() => {})) // its progress is still on the way when the person leaves
    await click(container.querySelectorAll('.historyRecord')[1].querySelector('button'))
    await act(async () => window.dispatchEvent(new Event('pagehide')))
    expect(api.saveRoadmapProgress.mock.calls.filter(([id]) => id === 'previous-history')).toEqual([])
    expect(api.saveCourseFilterPreferences.mock.calls.filter(([id]) => id === 'previous-history')).toEqual([])
  })

  test('an analysis that cannot be loaded leaves the current one on the screen and says so', async () => {
    api.getRecommendationState.mockRejectedValue(new Error('offline'))
    await click(container.querySelectorAll('.historyRecord')[1].querySelector('button'))
    expect(onHistorySelect).not.toHaveBeenCalled()
    expect(container.querySelector('#results-tab-history').getAttribute('aria-selected')).toBe('true')
    expect(container.textContent).toContain(translations.en.review.resultWaitingTitle)
  })

  test('viewing an alternative preserves the calculation winner in History', async () => {
    await click(container.querySelector('#results-tab-all'))
    await click(container.querySelector('[data-profession="Cloud Engineer"]'))
    await click(container.querySelector('#results-tab-history'))
    const current = container.querySelector('.historyRecord')
    expect(current.querySelector('h3').textContent).toBe('Data Analyst')
    expect(current.querySelector('.historyRecordScore strong').textContent).toBe('80.0 / 100')
    expect(current.textContent).not.toContain('Run time unavailable')
    await click(current.querySelector('button'))
    expect(container.querySelector('#results-tab-best').getAttribute('aria-selected')).toBe('true')
    expect(container.querySelector('.bestName').textContent).toBe('Cloud Engineer')
  })

  test('history clear retains its existing confirmation and guest history does not request account storage', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
    await click(container.querySelector('.historyPanel .historyClear'))
    expect(api.clearRecommendationHistory).not.toHaveBeenCalled()
    confirm.mockReturnValue(true)
    await click(container.querySelector('.historyPanel .historyClear'))
    expect(api.clearRecommendationHistory).toHaveBeenCalledTimes(1)
    expect(container.querySelectorAll('.historyRecord')).toHaveLength(1)
    act(() => root.unmount()); root = createRoot(container)
    auth.useAuth.mockReturnValue({ user: null }); api.getRecommendationHistory.mockClear()
    await act(async () => root.render(<AppProvider><Results results={{ ...result, persistent: false }} /></AppProvider>)); await openHistory()
    expect(container.querySelector('.historyPanel').textContent).not.toContain(translations.en.beta.guestShortNote)
    expect(container.querySelector('.sessionNotice').textContent).toContain(translations.en.beta.guestResultsNotice)
    expect(container.querySelector('.historyPanel .historyClear')).toBeNull()
    expect(api.getRecommendationHistory).not.toHaveBeenCalled()
  })

  test('feedback draft survives tab changes and review submission retains consent and session payload', async () => {
    const form = container.querySelector('.feedbackColumn form')
    await act(async () => Simulate.change(form.querySelector('textarea'), { target: { value: 'Clear explanation.' } }))
    const rating = form.querySelector('input[type="radio"][value="4"]')
    expect(rating).not.toBeNull()
    await act(async () => Simulate.change(rating, { target: { value: '4', checked: true } }))
    await act(async () => Simulate.change(form.querySelector('input[type="checkbox"]'), { target: { checked: true } }))
    await click(container.querySelector('#results-tab-roadmap')); await openHistory()
    expect(container.querySelector('.feedbackColumn textarea').value).toBe('Clear explanation.')
    expect(container.querySelector('.feedbackColumn input[value="4"]').checked).toBe(true)
    await act(async () => Simulate.submit(container.querySelector('.feedbackColumn form')))
    expect(api.submitFeedback).toHaveBeenLastCalledWith({ type: 'review', rating: 4, title: null, message: 'Clear explanation.', reproduction_steps: '', public_consent: true, session_id: 'current-history', website: '' })
    expect(container.querySelector('.feedbackColumn [role="status"]').textContent).toContain(translations.en.product.thanks)
  })
})

describe('editorial AI Advisor drawer', () => {
  const result = { session_id: 'advisor-current', top_profession: 'Data Analyst', final_scores: { 'Data Analyst': .8, 'Cloud Engineer': .6 }, skill_scores: {}, classification_scores: {}, demand_scores: {}, roadmap_with_courses: {}, _formData: { skills: ['sql'] } }
  let container, root
  const click = async el => act(async () => el.click())
  const drawer = () => container.querySelector('.advisorModal[open]')
  const mode = async name => click(container.querySelector(`.advisorModes button[data-mode="${name}"]`))
  beforeEach(async () => {
    vi.spyOn(auth, 'useAuth').mockReturnValue({ user: { id: 'advisor-owner' }, loading: false })
    global.IS_REACT_ACT_ENVIRONMENT = true; global.TextDecoder = TextDecoder
    window.history.replaceState({}, ''); localStorage.clear(); sessionStorage.clear(); localStorage.setItem('lang', 'en'); clearLLMSettings()
    HTMLElement.prototype.scrollIntoView = vi.fn()
    api.getRecommendationState.mockResolvedValue({ progress: {} }); api.getRecommendationHistory.mockResolvedValue({ items: [] })
    api.saveRoadmapProgress.mockResolvedValue({}); api.saveCourseFilterPreferences.mockResolvedValue({})
    api.getTrialStatus.mockResolvedValue({ available: true, remaining: 3, total: 3 })
    api.sendTrialMessage.mockResolvedValue({ response: 'Learn SQL first.', remaining: 2 })
    container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
    await act(async () => root.render(<AppProvider><Results results={result} /></AppProvider>))
  })
  afterEach(() => { act(() => root.unmount()); container.remove(); vi.clearAllMocks(); vi.restoreAllMocks() })

  test('opening from an alternative comparison preserves page state and exposes actual career context with no AI send', async () => {
    await click(container.querySelector('#results-tab-all'))
    await click(container.querySelector('.careerSelect[data-profession="Cloud Engineer"]'))
    const underlying = container.querySelector('#results-panel'), before = underlying.textContent
    const trigger = container.querySelector('[data-assistant-open]')
    await act(async () => { trigger.focus(); trigger.click() })
    expect(drawer()).not.toBeNull(); expect(drawer().getAttribute('aria-modal')).toBe('true')
    expect(drawer().querySelector('.advisorContext').textContent).toContain('Cloud Engineer')
    expect(drawer().querySelector('.advisorContext').textContent).toContain('60.0 / 100')
    expect(container.querySelector('#results-panel')).toBe(underlying); expect(underlying.textContent).toBe(before)
    expect(container.querySelector('#results-tab-all').getAttribute('aria-selected')).toBe('true')
    expect(document.activeElement).toBe(drawer().querySelector('.chatCloseBtn'))
    expect(document.body.style.overflow).toBe('hidden')
    await act(async () => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', cancelable: true })))
    expect(drawer()).toBeNull(); expect(document.activeElement).toBe(trigger); expect(document.body.style.overflow).not.toBe('hidden')
    expect(api.sendTrialMessage).not.toHaveBeenCalled(); expect(api.sendChatStream).not.toHaveBeenCalled()
  })

  test('free consent, draft, quota and conversation survive closing and mode changes', async () => {
    const trigger = container.querySelector('[data-assistant-open]')
    await act(async () => { trigger.focus(); trigger.click() })
    expect(trigger.closest('[hidden]')).toBeNull()
    const consent = container.querySelector('.freePreview input[type="checkbox"]')
    await act(async () => Simulate.change(consent, { target: { checked: true } }))
    await act(async () => Simulate.change(container.querySelector('.freePreview textarea'), { target: { value: 'Which career skill next?' } }))
    await click(container.querySelector('.freePreview button[type="submit"]'))
    expect(container.querySelector('.previewMessages').textContent).toContain('Learn SQL first.')
    await act(async () => Simulate.change(container.querySelector('.freePreview textarea'), { target: { value: 'Career draft' } }))
    await mode('byok'); await mode('preview')
    await click(container.querySelector('.chatCloseBtn'))
    expect(drawer()).toBeNull(); expect(document.activeElement).toBe(trigger)
    await click(trigger)
    expect(container.querySelector('.previewMessages').textContent).toContain('Learn SQL first.')
    expect(consent.checked).toBe(true)
    expect(container.querySelector('.freePreview textarea').value).toBe('Career draft')
    expect(container.querySelector('.previewQuota').textContent).toContain('2 of 3')
    expect(api.sendTrialMessage).toHaveBeenCalledTimes(1)
    await click(container.querySelector('.advisorBackdrop'))
    expect(drawer()).toBeNull()
  })

  test('selected alternative context is supplied to free and BYOK requests through existing history fields', async () => {
    await click(container.querySelector('.alternativeGrid button'))
    await click(container.querySelector('[data-assistant-open]'))
    await act(async () => Simulate.change(container.querySelector('.freePreview input[type="checkbox"]'), { target: { checked: true } }))
    await click(container.querySelector('.previewSuggestions button'))
    expect(api.sendTrialMessage.mock.calls[0][1]).toEqual([{ role: 'user', content: 'The currently selected career is Cloud Engineer. Answer this question about that career using the stored recommendation context.' }])
    await mode('byok'); await act(async () => saveLLMSettings('gemini', 'test-key'))
    expect(container.querySelector('.chatMessages').textContent).toContain(translations.en.results.initialChat('Data Analyst'))
    expect(container.querySelector('.chatMessages').textContent).not.toContain(translations.en.results.initialChat('Cloud Engineer'))
    const reader = { read: vi.fn().mockResolvedValueOnce({ value: new TextEncoder().encode('data: {"content":"Career advice"}\n\n'), done: false }).mockResolvedValue({ done: true }) }
    api.sendChatStream.mockResolvedValue({ ok: true, body: { getReader: () => reader } })
    await act(async () => Simulate.change(container.querySelector('.chatInputField'), { target: { value: 'Career advice', style: {}, scrollHeight: 20 } }))
    await click(container.querySelector('.chatSend'))
    expect(api.sendChatStream.mock.calls[0][0]).toMatchObject({ session_id: 'advisor-current', message: 'Career advice', history: [{ role: 'user', content: 'The currently selected career is Cloud Engineer. Answer this question about that career using the stored recommendation context.' }] })
    expect(container.querySelector('.chatMessages').textContent).toContain('Career advice')
    expect(container.textContent).not.toContain('test-key')
  })

  test('Tab stays within active mode, configuration draft survives closing, and resize remains keyboard-operable', async () => {
    await click(container.querySelector('[data-assistant-open]')); await mode('byok')
    const key = container.querySelector('#llm-api-key')
    key.value = 'unsaved-key'
    const close = drawer().querySelector('.chatCloseBtn')
    await act(async () => { close.focus(); window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', shiftKey: true, cancelable: true })) })
    expect(drawer().contains(document.activeElement)).toBe(true)
    expect(document.activeElement.closest('[hidden]')).toBeNull()
    const width = drawer().querySelector('[role="separator"]')
    await act(async () => Simulate.keyDown(width, { key: 'ArrowLeft' }))
    expect(width.getAttribute('aria-valuenow')).toBe('500')
    await click(close); await click(container.querySelector('[data-assistant-open]'))
    expect(container.querySelector('#llm-api-key').value).toBe('unsaved-key')
  })

  test('a new recommendation session resets drafts and conversations and ignores stale preview and BYOK responses', async () => {
    await click(container.querySelector('[data-assistant-open]'))
    let finishPreview
    api.sendTrialMessage.mockImplementationOnce(() => new Promise(resolve => { finishPreview = resolve }))
    await act(async () => Simulate.change(container.querySelector('.freePreview input'), { target: { checked: true } }))
    await click(container.querySelector('.previewSuggestions button'))
    await mode('byok'); await act(async () => saveLLMSettings('gemini', 'test-key'))
    let finishStream
    const reader = { read: vi.fn(() => new Promise(resolve => { finishStream = resolve })) }
    api.sendChatStream.mockResolvedValue({ ok: true, body: { getReader: () => reader } })
    await act(async () => Simulate.change(container.querySelector('.chatInputField'), { target: { value: 'Career advice', style: {}, scrollHeight: 20 } }))
    await click(container.querySelector('.chatSend'))
    const signal = api.sendChatStream.mock.calls[0][1]
    await act(async () => root.render(<AppProvider><Results results={{ ...result, session_id: 'advisor-next' }} /></AppProvider>))
    expect(signal.aborted).toBe(true)
    await act(async () => {
      finishPreview({ response: 'Stale preview', remaining: 1 })
      finishStream({ value: new TextEncoder().encode('data: {"content":"Stale stream"}\n\n'), done: false })
    })
    expect(container.querySelector('.previewMessages').textContent).not.toContain('Stale preview')
    expect(container.querySelector('.chatMessages').textContent).not.toContain('Career advice')
    expect(container.querySelector('.chatMessages').textContent).not.toContain('Stale stream')
    expect(container.querySelector('.chatInputField').value).toBe('')
    expect(container.querySelector('.previewQuota').textContent).toContain('3 of 3')
    expect(getLLMSettings().apiKey).toBe('test-key')
  })

  test.each(['permission', 'transcription'])('late voice %s failures cannot overwrite the next recommendation session', async failure => {
    const originalDevices = Object.getOwnPropertyDescriptor(navigator, 'mediaDevices')
    const originalContext = window.AudioContext
    let rejectOld
    const node = () => ({ connect: vi.fn(), disconnect: vi.fn() })
    const processor = node()
    const audio = { sampleRate: 16000, destination: {}, createMediaStreamSource: node, createScriptProcessor: () => processor, createGain: () => ({ ...node(), gain: {} }), close: vi.fn().mockResolvedValue() }
    window.AudioContext = vi.fn(function AudioContext() { return audio })
    const getUserMedia = failure === 'permission'
      ? vi.fn(() => new Promise((_, reject) => { rejectOld = reject }))
      : vi.fn().mockResolvedValue({ getTracks: () => [{ stop: vi.fn() }] })
    Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: { getUserMedia } })
    api.transcribeVoice.mockImplementationOnce(() => new Promise((_, reject) => { rejectOld = reject }))
    try {
      await click(container.querySelector('[data-assistant-open]')); await mode('byok')
      await act(async () => saveLLMSettings('gemini', 'test-key'))
      const voice = container.querySelector(`button[aria-label="${translations.en.results.voiceRecord}"]`)
      await click(voice)
      if (failure === 'transcription') {
        processor.onaudioprocess({ inputBuffer: { getChannelData: () => new Float32Array([.1, .1, .1]) } })
        await click(voice)
        expect(api.transcribeVoice).toHaveBeenCalledTimes(1)
      }
      await act(async () => root.render(<AppProvider><Results results={{ ...result, session_id: 'voice-next' }} /></AppProvider>))
      await act(async () => rejectOld(Object.assign(new Error('Old voice failed'), { name: 'NotAllowedError', code: 'provider_unavailable' })))
      expect(container.querySelector('.chatScope')).toBeNull()
      expect(container.querySelector('.chatInputField').value).toBe('')
    } finally {
      window.AudioContext = originalContext
      if (originalDevices) Object.defineProperty(navigator, 'mediaDevices', originalDevices)
      else delete navigator.mediaDevices
    }
  })

  test.each(['en', 'ru', 'kk'])('advisor context, modes and accessibility labels are localized in %s', async lang => {
    act(() => root.unmount()); root = createRoot(container); localStorage.setItem('lang', lang)
    await act(async () => root.render(<AppProvider><Results results={result} openAdvisor /></AppProvider>))
    const text = translations[lang]
    expect(drawer().querySelector('.advisorContext').textContent).toContain(text.professions['Data Analyst'])
    expect(drawer().querySelector('.advisorModes').textContent).toContain(text.experience.modeFree)
    expect(drawer().querySelector('.chatCloseBtn').getAttribute('aria-label')).toBe(text.results.closeAiPanel)
    expect(drawer().querySelector('.previewMessages').getAttribute('aria-label')).toBe(text.review.advisorConversation)
    expect(api.sendTrialMessage).not.toHaveBeenCalled(); expect(api.sendChatStream).not.toHaveBeenCalled()
  })
})

describe('assistant actions on the page', () => {
  const result = {
    session_id: 'actions-session', top_profession: 'Data Analyst', alternative_profession: null,
    final_scores: { 'Data Analyst': 0.8 }, skill_scores: {}, classification_scores: {}, demand_scores: {}, full_roadmap: {},
    roadmap_with_courses: { analyst_tools: { powerbi: { courses: [] }, tableau: { courses: [] } }, programming: { python: { courses: [] } } },
    _formData: { skills: ['SQL'] },
  }
  const actions = [
    { action: 'prioritize_skills', skills: ['python', 'tableau'] },
    { action: 'set_course_filters', filters: { price: 'free' } },
    { action: 'add_skills', skills: ['docker', 'sql'] },
    { action: 'track_application', source: 'himalayas', source_id: 'v2', title: 'Junior Analyst', company: 'Acme' },
    { action: 'update_application', application_id: 'a2', title: 'BI Analyst', status: 'rejected', reason: 'skills' },
  ]
  let container, root, onEditProfile, onRecalculate

  beforeEach(async () => {
    global.IS_REACT_ACT_ENVIRONMENT = true
    window.history.replaceState({}, '')
    global.TextDecoder = TextDecoder
    clearLLMSettings(); sessionStorage.clear(); localStorage.clear(); localStorage.setItem('lang', 'en')
    HTMLElement.prototype.scrollIntoView = vi.fn()
    vi.spyOn(auth, 'useAuth').mockReturnValue({ user: { id: 'action-owner' }, loading: false })
    api.getRecommendationHistory.mockResolvedValue({ items: [] })
    api.getRecommendationState.mockResolvedValue({ progress: {} })
    api.saveRoadmapProgress.mockResolvedValue({})
    api.saveCourseFilterPreferences.mockResolvedValue({})
    api.getTrialStatus.mockResolvedValue({ available: false, remaining: 0, total: 3 })
    api.getApplications.mockResolvedValue({ items: [], summary: null })
    api.filterCourses.mockResolvedValue({ roadmap_with_courses: result.roadmap_with_courses })
    api.addApplication.mockResolvedValue({ id: 'n1', source: 'himalayas', source_id: 'v2', title: 'Junior Analyst', status: 'applied', history: [] })
    api.updateApplication.mockResolvedValue({ id: 'a2', title: 'BI Analyst', status: 'rejected', reason: 'skills', history: [] })
    onEditProfile = vi.fn(); onRecalculate = vi.fn()
    container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
    await act(async () => root.render(<AppProvider><Results results={result} onEditProfile={onEditProfile} onRecalculate={onRecalculate} /></AppProvider>))
    await act(async () => container.querySelector('[data-assistant-open]').click())
    await act(async () => [...container.querySelectorAll('.advisorModes button')].find(button => button.textContent === translations.en.experience.modeKey).click())
    await act(async () => saveLLMSettings('gemini', 'test-only-secret'))
    const chunks = [actions.map(action => `data: ${JSON.stringify({ type: 'action', action })}\n\n`).join('') + 'data: [DONE]\n\n']
    const reader = { read: vi.fn(async () => chunks.length ? { value: new TextEncoder().encode(chunks.shift()), done: false } : { done: true }) }
    api.sendChatStream.mockResolvedValue({ ok: true, body: { getReader: () => reader } })
    await act(async () => Simulate.change(container.querySelector('.chatInputField'), { target: { value: 'Help me', style: {}, scrollHeight: 20 } }))
    await act(async () => container.querySelector(`.advisorByok button[aria-label="${translations.en.results.chatSend}"]`).click())
  })

  afterEach(() => { act(() => root.unmount()); container.remove(); vi.restoreAllMocks(); vi.clearAllMocks(); clearLLMSettings() })

  const card = index => container.querySelectorAll('.advisorByok .assistantAction')[index]
  const confirm = async index => act(async () => card(index).querySelector('button').click())

  test('cards describe what each action will do and nothing runs before the button', () => {
    const text = translations.en.experience.actions
    expect(card(1).textContent).toContain(text.set_course_filters('', '', { filters: text.filterValues.price.free }))
    expect(card(3).textContent).toContain(text.track_application('', '', { vacancy: 'Junior Analyst · Acme' }))
    expect(card(4).textContent).toContain(text.update_application('', '', { vacancy: 'BI Analyst', change: 'Rejected (skills)' }))
    expect(api.addApplication).not.toHaveBeenCalled(); expect(api.updateApplication).not.toHaveBeenCalled(); expect(onEditProfile).not.toHaveBeenCalled(); expect(onRecalculate).not.toHaveBeenCalled()
  })

  test('prioritize_skills moves the skills to the start of the plan', async () => {
    await confirm(0)
    const steps = [...container.querySelectorAll('.planNow, .planStep')].map(node => node.dataset.skill)
    expect(steps.slice(0, 2)).toEqual(['python', 'tableau'])
    await act(async () => new Promise(resolve => setTimeout(resolve, 400)))
    expect(api.saveRoadmapProgress).toHaveBeenLastCalledWith(expect.anything(), expect.objectContaining({ priority: ['python', 'tableau'] }))
    expect(card(0).textContent).toContain(translations.en.experience.actions.done)
  })

  test('set_course_filters applies the filter on the roadmap', async () => {
    await confirm(1)
    const price = [...container.querySelectorAll('select')].find(select => [...select.options].some(option => option.value === 'paid'))
    expect(price.value).toBe('free')
  })

  test('add_skills redoes the analysis with only the new skills added', async () => {
    await confirm(2)
    expect(onRecalculate).toHaveBeenCalledWith({ skills: ['SQL', 'Docker'], lang: 'en' })
    expect(onEditProfile).not.toHaveBeenCalled()
  })

  test('tracker actions call the API and link to the tracker', async () => {
    await confirm(3)
    expect(api.addApplication).toHaveBeenCalledWith({ source: 'himalayas', source_id: 'v2' })
    expect(card(3).querySelector('a[href="/#applications"]')).not.toBeNull()
    await confirm(4)
    expect(api.updateApplication).toHaveBeenCalledWith('a2', { status: 'rejected', reason: 'skills' })
  })

  test('a failed tracker call says so and can be read again', async () => {
    api.addApplication.mockRejectedValue(new Error('offline'))
    await confirm(3)
    expect(card(3).textContent).toContain(translations.en.experience.actions.failed)
  })
})

describe('Copy roadmap URLs and visible guest expiry notice', () => {
  let localContainer, localRoot
  const sampleResult = {
    session_id: 'guest-copy-1',
    top_profession: 'Data Analyst',
    alternative_profession: 'Data Scientist',
    final_scores: { 'Data Analyst': 0.9, 'Data Scientist': 0.7 },
    skill_scores: { 'Data Analyst': 0.9, 'Data Scientist': 0.7 },
    demand_scores: { 'Data Analyst': { market_share: 0.2 }, 'Data Scientist': { market_share: 0.1 } },
    scoring_weights: { skill_matcher: 0.85, demand_market_share: 0.15 },
    full_roadmap: { programming: ['python'] },
    roadmap_with_courses: {
      programming: {
        python: {
          courses: [{ title: 'Python Basics', platform: 'Stepik', rating: 4.9, reviews: 500, course_url: 'https://stepik.org/course/67' }],
        },
      },
    },
    roadmaps_by_profession: {
      'Data Analyst': {
        full: { programming: ['python'] },
        gap: { programming: ['python'] },
        roadmap_with_courses: {
          programming: {
            python: {
              courses: [{ title: 'Python Basics', platform: 'Stepik', rating: 4.9, reviews: 500, course_url: 'https://stepik.org/course/67' }],
            },
          },
        },
      },
    },
    _formData: { skills: ['SQL'], lang: 'en' },
    persistent: false,
  }

  beforeEach(() => {
    global.IS_REACT_ACT_ENVIRONMENT = true
    api.getRecommendationState.mockResolvedValue({ progress: {}, filters: {} })
    api.getVacancyMatches.mockResolvedValue({ profession: 'Data Analyst', total: 0, days: 30, ready: [], almost: [], market: { sample: 0, reliable: false, coverage: null, skills: [] } })
    api.getMarket.mockResolvedValue({ series: [], snapshot: { open: 0, country: 0, remote: 0, sources: {} }, professions: [], skills: [] })
    localContainer = document.createElement('div')
    document.body.appendChild(localContainer)
    localRoot = createRoot(localContainer)
  })
  afterEach(() => {
    act(() => localRoot.unmount())
    localContainer.remove()
    vi.clearAllMocks()
  })

  test('Copy roadmap includes course links', async () => {
    const writeText = vi.fn().mockResolvedValue()
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    await act(async () => localRoot.render(<AppProvider initialLanguage="en"><Results results={sampleResult} /></AppProvider>))
    await act(async () => localContainer.querySelector('.actionsDisclosure > button').click())
    const copyBtn = [...localContainer.querySelectorAll('button')].find(b => b.textContent.includes(translations.en.results.copyRoadmap))
    await act(async () => copyBtn.click())
    expect(writeText).toHaveBeenCalledTimes(1)
    expect(writeText.mock.calls[0][0]).toContain('Python Basics (Stepik): https://stepik.org/course/67')
  })

  test.each(['en', 'ru', 'kk'])('guest results visibly show 2-hour lifetime notice and sign-in link in %s', async lang => {
    await act(async () => localRoot.render(<AppProvider initialLanguage={lang}><Results results={sampleResult} /></AppProvider>))
    const notice = localContainer.querySelector('.guestNotice')
    expect(notice).not.toBeNull()
    expect(notice.tagName).toBe('P')
    expect(notice.textContent).toContain(translations[lang].beta.guestResultsNotice)
    const link = notice.querySelector('a[href="#login"]')
    expect(link).not.toBeNull()
    expect(link.textContent).toBe(translations[lang].beta.signInToSave)
  })
})
