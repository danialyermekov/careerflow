import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import { useAuth } from '../context/AuthContext'
import { translations } from '../i18n'
import * as api from '../utils/api'
import { resetApplications } from '../utils/useApplications'
import ApplyButton from '../components/ApplyButton'
import Applications from './Applications'

vi.mock('../utils/api')
vi.mock('../context/AuthContext', () => ({ useAuth: vi.fn() }))

const USER = { id: 'user-1' }
const item = (id, extra = {}) => ({
  id, source: 'hh', source_id: id, title: `Data Analyst ${id}`, company: 'Kaspi.kz', url: `https://hh.kz/vacancy/${id}`,
  profession: 'Data Analyst', skills: ['sql', 'tableau'], status: 'applied', reason: null, note: null,
  applied_at: '2026-12-17T10:00:00+00:00', created_at: '2026-12-17T10:00:00+00:00', updated_at: '2026-12-17T10:00:00+00:00',
  history: [{ status: 'applied', at: '2026-12-17T10:00:00+00:00' }], ...extra,
})
const summary = (extra = {}) => ({
  total: 2, by_status: { applied: 1, interview: 0, offer: 0, rejected: 1, no_response: 0 }, reached: { interview: 1, offer: 0 },
  answer_rate: 0.5, rejections_compared: 1, has_profile_skills: true, missing_in_rejections: [{ skill: 'tableau', rejections: 1 }], ...extra,
})

let root, container
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  resetApplications()
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
  useAuth.mockReturnValue({ user: USER, signIn: vi.fn(), configured: true, loading: false, error: null })
})
afterEach(() => { act(() => root.unmount()); container.remove(); vi.resetAllMocks() })

const render = async (node, lang = 'en') => act(async () => root.render(<AppProvider initialLanguage={lang}>{node}</AppProvider>))
const change = async (element, value) => act(async () => {
  const setter = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(element), 'value').set
  setter.call(element, value)
  element.dispatchEvent(new Event(element.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }))
})

test.each(['en', 'ru', 'kk'])('the tracker shows the funnel, each application and the skills rejections asked for in %s', async lang => {
  const text = translations[lang].applications
  api.getApplications.mockResolvedValue({ items: [item('1'), item('2', { status: 'rejected', reason: 'skills',
    history: [{ status: 'applied', at: '2026-12-15T10:00:00+00:00' }, { status: 'rejected', at: '2026-12-17T10:00:00+00:00' }] })], summary: summary() })
  await render(<Applications />, lang)
  expect(container.querySelector('h1').textContent).toBe(text.title)
  expect([...container.querySelectorAll('dd')].map(node => node.textContent)).toEqual(['2', '50%', '1', '0'])
  expect(container.textContent).toContain(text.missingTitle)
  expect(container.textContent).toContain(text.missingCount(1))
  const links = [...container.querySelectorAll('a[href^="https://hh.kz"]')]
  expect(links.map(link => link.getAttribute('target'))).toEqual(['_blank', '_blank'])
  expect(container.textContent).toContain(`${text.statuses.applied} `)
  // Only the rejected application asks for a reason.
  expect(container.querySelectorAll('select')).toHaveLength(3)
})

test('changing the status, the reason and the note saves them', async () => {
  api.getApplications.mockResolvedValue({ items: [item('1')], summary: summary({ total: 1, rejections_compared: 0 }) })
  api.updateApplication.mockImplementation(async (id, changes) => item(id, { ...changes }))
  await render(<Applications />)
  await change(container.querySelector('select'), 'rejected')
  expect(api.updateApplication).toHaveBeenCalledWith('1', { status: 'rejected' })
  const [, reason] = container.querySelectorAll('select')
  await change(reason, 'english')
  expect(api.updateApplication).toHaveBeenLastCalledWith('1', { reason: 'english' })
  await act(async () => [...container.querySelectorAll('button')].find(button => button.textContent === 'Note').click())
  await change(container.querySelector('textarea'), 'Call on Monday')
  await act(async () => [...container.querySelectorAll('button')].find(button => button.textContent === 'Save note').click())
  expect(api.updateApplication).toHaveBeenLastCalledWith('1', { note: 'Call on Monday', note_was: '' })
})

const openNote = async () => act(async () => [...container.querySelectorAll('button')].find(button => button.textContent === 'Note').click())
const saveNoteButton = () => container.querySelector('textarea').parentElement.querySelector('button')

test('a note is kept when the person leaves without the button', async () => {
  api.getApplications.mockResolvedValue({ items: [item('1')], summary: summary({ rejections_compared: 0 }) })
  api.updateApplication.mockImplementation(async (id, changes) => item(id, { note: changes.note }))
  await render(<Applications />)
  await openNote()
  await change(container.querySelector('textarea'), 'Asked about joins')
  act(() => root.unmount())
  expect(api.updateApplication).toHaveBeenCalledWith('1', { note: 'Asked about joins', note_was: '' }, { keepalive: true })
  root = createRoot(container)
})

test('a note changed in another tab is shown, not replaced, until the person says so', async () => {
  const text = translations.en.applications
  api.getApplications.mockResolvedValueOnce({ items: [item('1', { note: 'Old' })], summary: summary({ rejections_compared: 0 }) })
  await render(<Applications />)
  api.getApplications.mockResolvedValue({ items: [item('1', { note: 'From the other tab' })], summary: summary({ rejections_compared: 0 }) })
  api.updateApplication.mockRejectedValueOnce(Object.assign(new Error('conflict'), { status: 409 }))
  await change(container.querySelector('textarea'), 'Mine')
  await act(async () => saveNoteButton().click())
  expect(api.updateApplication).toHaveBeenCalledWith('1', { note: 'Mine', note_was: 'Old' })
  expect(container.querySelector('textarea').value).toBe('Mine')
  expect(container.querySelector('[role="alert"]').textContent).toContain('From the other tab')
  api.updateApplication.mockImplementation(async (id, changes) => item(id, { note: changes.note }))
  expect(saveNoteButton().textContent).toBe(text.replaceNote)
  await act(async () => saveNoteButton().click())
  expect(api.updateApplication).toHaveBeenLastCalledWith('1', { note: 'Mine', note_was: 'From the other tab' })
  expect(container.querySelector('[role="alert"]')).toBeNull()
})

test('coming back to the page brings what another tab changed, and an application deleted there can be removed here', async () => {
  api.getApplications.mockResolvedValue({ items: [item('1', { note: 'Old' }), item('2')], summary: summary({ rejections_compared: 0 }) })
  await render(<Applications />)
  api.getApplications.mockResolvedValue({ items: [item('1', { note: 'New' }), item('2')], summary: summary({ rejections_compared: 0 }) })
  await act(async () => window.dispatchEvent(new Event('focus')))
  expect(container.querySelector('textarea').value).toBe('New')
  api.deleteApplication.mockRejectedValue(Object.assign(new Error('gone'), { status: 404 }))
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true)
  await act(async () => [...container.querySelectorAll('button')].filter(button => button.textContent === 'Delete')[1].click())
  confirm.mockRestore()
  expect(container.textContent).not.toContain('Data Analyst 2')
  expect(container.querySelector('[role="alert"]')).toBeNull()
})

test('a list asked for before a change does not take the change back', async () => {
  api.getApplications.mockResolvedValue({ items: [item('1')], summary: summary({ rejections_compared: 0 }) })
  await render(<Applications />)
  let answer
  api.getApplications.mockReturnValueOnce(new Promise(resolve => { answer = resolve }))
  await act(async () => window.dispatchEvent(new Event('focus')))
  api.updateApplication.mockResolvedValue(item('1', { status: 'interview' }))
  await change(container.querySelector('li select'), 'interview')
  api.getApplications.mockResolvedValue({ items: [item('1', { status: 'interview' })], summary: summary({ rejections_compared: 0 }) })
  await act(async () => answer({ items: [item('1')], summary: summary({ rejections_compared: 0 }) }))
  expect(container.querySelector('li select').value).toBe('interview')
  expect(api.getApplications).toHaveBeenCalledTimes(3) // asked again
})

test('what is typed while a note is being saved goes after it, not against it', async () => {
  api.getApplications.mockResolvedValue({ items: [item('1')], summary: summary({ rejections_compared: 0 }) })
  await render(<Applications />)
  await openNote()
  let answer
  api.updateApplication.mockReturnValueOnce(new Promise(resolve => { answer = resolve }))
  await change(container.querySelector('textarea'), 'One')
  await act(async () => saveNoteButton().click())
  await change(container.querySelector('textarea'), 'One two')
  await act(async () => container.querySelector('textarea').dispatchEvent(new FocusEvent('focusout', { bubbles: true })))
  expect(api.updateApplication).toHaveBeenCalledTimes(1)
  api.updateApplication.mockImplementation(async (id, changes) => item(id, { note: changes.note }))
  await act(async () => answer(item('1', { note: 'One' })))
  expect(api.updateApplication).toHaveBeenLastCalledWith('1', { note: 'One two', note_was: 'One' })
  expect(container.querySelector('textarea').value).toBe('One two')
  expect(container.querySelector('[role="alert"]')).toBeNull()
})

test('a note changed on another device is shown, not replaced by what was typed meanwhile', async () => {
  api.getApplications.mockResolvedValue({ items: [item('1')], summary: summary({ rejections_compared: 0 }) })
  await render(<Applications />)
  await openNote()
  let refuse
  api.updateApplication.mockReturnValueOnce(new Promise((resolve, reject) => { refuse = reject }))
  await change(container.querySelector('textarea'), 'Mine')
  await act(async () => saveNoteButton().click())
  await change(container.querySelector('textarea'), 'Mine more')
  await act(async () => container.querySelector('textarea').dispatchEvent(new FocusEvent('focusout', { bubbles: true })))
  api.updateApplication.mockImplementation(async (id, changes) => item(id, { note: changes.note }))
  api.getApplications.mockResolvedValue({ items: [item('1', { note: 'From the phone' })], summary: summary({ rejections_compared: 0 }) })
  // Not in act(): it would draw the page before the next save, and the loss was between the two.
  refuse(Object.assign(new Error('conflict'), { status: 409 }))
  await new Promise(resolve => setTimeout(resolve, 50))
  await act(async () => {})
  expect(api.updateApplication).toHaveBeenCalledTimes(1)
  expect(container.querySelector('textarea').value).toBe('Mine more')
  expect(container.textContent).toContain('From the phone')
})

test('a link without https:// is kept, and text that is not a link is not dropped silently', async () => {
  api.getApplications.mockResolvedValue({ items: [], summary: summary({ total: 0, rejections_compared: 0 }) })
  api.addApplication.mockResolvedValue(item('9'))
  await render(<Applications />)
  const [url, title] = container.querySelectorAll('input')
  await change(title, 'QA Engineer'); await change(url, 'not a link')
  await submitForm(1)
  expect(api.addApplication).not.toHaveBeenCalled()
  expect(container.querySelector('[role="alert"]').textContent).toBe(translations.en.applications.linkError)
  expect(url.value).toBe('not a link')
  await change(url, 'hh.kz/vacancy/1?from=share')
  await submitForm(1)
  expect(api.addApplication).toHaveBeenCalledWith({ title: 'QA Engineer', url: 'https://hh.kz/vacancy/1?from=share' })
  // The same vacancy again: the server answers with the one already tracked.
  await change(title, 'QA Engineer')
  await submitForm(1)
  expect(container.textContent).toContain(translations.en.applications.alreadyTracked)
})

test('a vacancy from another site is added from the form and an empty tracker points to the market', async () => {
  api.getApplications.mockResolvedValue({ items: [], summary: summary({ total: 0, rejections_compared: 0, answer_rate: null }) })
  api.addApplication.mockResolvedValue(item('9', { source: null, source_id: null, title: 'QA Engineer', url: null }))
  await render(<Applications />)
  expect(container.querySelector('a[href="/market"]')).toBeTruthy()
  const [, title, company] = container.querySelectorAll('input')
  await change(title, ' QA Engineer ')
  await change(company, 'Kolesa')
  await act(async () => container.querySelectorAll('form')[1].dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })))
  expect(api.addApplication).toHaveBeenCalledWith({ title: 'QA Engineer', company: 'Kolesa' })
  expect(container.textContent).toContain('QA Engineer')
  expect(container.textContent).toContain(translations.en.applications.manual)
})

const submitForm = async index => act(async () => container.querySelectorAll('form')[index].dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })))

test.each(['en', 'ru', 'kk'])('a vacancy link fills the form with what the page says (%s)', async lang => {
  const text = translations[lang].applications
  api.getApplications.mockResolvedValue({ items: [], summary: summary({ total: 0, rejections_compared: 0, answer_rate: null }) })
  api.importVacancy.mockResolvedValue({ url: 'https://jobs.example/1', site: 'jobs.example', source: null, source_id: null,
    title: 'Junior Data Analyst', company: 'Kolesa Group', description: 'We need SQL.', published_at: '2026-12-15T00:00:00+00:00',
    skills: ['sql', 'python'], profession: 'Data Analyst' })
  api.addApplication.mockResolvedValue(item('9', { source: null, source_id: null, title: 'Junior Data Analyst', company: 'Kolesa Group',
    url: 'https://jobs.example/1', description: 'We need SQL.', published_at: '2026-12-15T00:00:00+00:00', skills: ['sql', 'python'] }))
  await render(<Applications />, lang)
  const [link, title, company] = container.querySelectorAll('input')
  await change(link, 'https://jobs.example/1')
  await submitForm(0)
  expect(api.importVacancy).toHaveBeenCalledWith('https://jobs.example/1')
  expect(title.value).toBe('Junior Data Analyst')
  expect(company.value).toBe('Kolesa Group')
  expect(container.textContent).toContain(text.importedFrom('jobs.example'))
  expect(container.textContent).toContain('We need SQL.')

  await submitForm(1)
  expect(api.addApplication).toHaveBeenCalledWith({ title: 'Junior Data Analyst', company: 'Kolesa Group', url: 'https://jobs.example/1',
    skills: ['sql', 'python'], description: 'We need SQL.', published_at: '2026-12-15T00:00:00+00:00' })
  const row = container.querySelector('li[class*="row"]')
  expect(row.textContent).toContain('jobs.example')
  expect(row.textContent).toContain(text.description)
  expect([...row.querySelectorAll('ul li')].map(li => li.textContent)).toEqual(['SQL', 'Python'])
})

test('a link the server cannot read leaves the form for typing', async () => {
  api.getApplications.mockResolvedValue({ items: [], summary: summary({ total: 0, rejections_compared: 0, answer_rate: null }) })
  api.importVacancy.mockRejectedValue(Object.assign(new Error('API error: 422'), { status: 422 }))
  await render(<Applications />)
  await change(container.querySelector('input'), 'https://www.linkedin.com/jobs/view/1')
  await submitForm(0)
  expect(container.querySelector('[role="alert"]').textContent).toBe(translations.en.applications.importError)
})

test('a collected posting read from its link is tracked as that posting', async () => {
  api.getApplications.mockResolvedValue({ items: [], summary: summary({ total: 0, rejections_compared: 0, answer_rate: null }) })
  api.importVacancy.mockResolvedValue({ url: 'https://hh.kz/vacancy/5', site: 'hh.kz', source: 'hh', source_id: '5', title: 'Data Analyst',
    company: 'Kaspi.kz', description: 'Text', published_at: null, skills: ['sql'], profession: 'Data Analyst' })
  api.addApplication.mockResolvedValue(item('5'))
  await render(<Applications />)
  await change(container.querySelector('input'), 'https://hh.kz/vacancy/5?from=x')
  await submitForm(0)
  await submitForm(1)
  expect(api.addApplication).toHaveBeenCalledWith({ source: 'hh', source_id: '5', description: 'Text' })
})

test('signed-out visitors see the sign-in page instead of the tracker', async () => {
  useAuth.mockReturnValue({ user: null, signIn: vi.fn(), configured: true, loading: false, error: null })
  await render(<Applications />)
  expect(api.getApplications).not.toHaveBeenCalled()
  expect(container.querySelector('h1').textContent).toBe(translations.en.applications.signInTitle)
  const other = container.querySelector('.loginGuestBtn')
  expect(other.textContent).toBe(translations.en.applications.openMarket)
  expect(other.getAttribute('href')).toMatch(/\/market$/)
})

const job = { source: 'hh', source_id: '1', title: 'Data Analyst', url: 'https://hh.kz/vacancy/1' }

test('the vacancy button tracks a posting once and then links to the tracker', async () => {
  api.getApplications.mockResolvedValue({ items: [], summary: summary({ total: 0 }) })
  api.addApplication.mockResolvedValue(item('1'))
  await render(<ApplyButton job={job} place="market" />, 'ru')
  const button = container.querySelector('button')
  expect(button.textContent).toBe(translations.ru.applications.button.mark)
  await act(async () => button.click())
  expect(api.addApplication).toHaveBeenCalledWith({ source: 'hh', source_id: '1' })
  const link = container.querySelector('a[href="/#applications"]')
  expect(link.textContent).toBe(translations.ru.applications.button.marked)
})

test.each(['en', 'ru', 'kk'])('a job applied to in another posting is said so in %s and can still be marked', async lang => {
  api.getApplications.mockResolvedValue({ items: [item('older', { title: job.title })], summary: summary() })
  await render(<ApplyButton job={{ ...job, company: 'Kaspi.kz' }} place="market" />, lang)
  const text = translations[lang].applications.button
  expect(container.querySelector('a[href$="#applications"]').textContent).toBe(text.before)
  expect(container.querySelector('button').textContent).toBe(text.mark)
})

test('the vacancy button asks guests to sign in and hides without a posting id', async () => {
  useAuth.mockReturnValue({ user: null })
  await render(<ApplyButton job={job} place="market" />)
  expect(container.querySelector('a[href="/#login"]').textContent).toBe(translations.en.applications.button.signIn)
  expect(api.getApplications).not.toHaveBeenCalled()
  await render(<ApplyButton job={{ ...job, source_id: undefined }} place="market" />)
  expect(container.innerHTML).toBe('')
})

test.each(['en', 'ru', 'kk'])('the learning plan marks the steps rejected vacancies asked for in %s', async lang => {
  const { default: LearningRoadmapPanel } = await import('./results/LearningRoadmapPanel')
  const t = translations[lang]
  api.getApplications.mockResolvedValue({ items: [], summary: summary({ missing_in_rejections: [{ skill: 'tableau', rejections: 2 }, { skill: 'excel', rejections: 1 }, { skill: 'power bi', rejections: 1 }] }) })
  const props = {
    profession: 'Data Analyst', total: 3, completed: 1, doneSkills: new Set(['tools::excel']), openCats: new Set(['tools']), dragItem: null,
    entries: [['tools', [{ skill: 'tableau' }, { skill: 'excel' }, { skill: 'sql' }, { skill: 'powerbi' }]]],
    onDragChange: vi.fn(), onMoveCategory: vi.fn(), onMoveSkill: vi.fn(), onToggleCategory: vi.fn(), onToggleSkill: vi.fn(),
    catLabel: value => value, t, formatSkill: value => value, demand: [], renderCourses: () => null,
  }
  await render(<LearningRoadmapPanel {...props} />, lang)
  const panel = container.querySelector('[aria-labelledby="learning-rejections-title"]')
  expect(panel.querySelector('h3').textContent).toBe(t.applications.planTitle)
  // Only steps not marked done are listed; excel is done.
  expect([...panel.querySelectorAll('li button')].map(button => button.textContent)).toEqual(['tableau', 'powerbi'])
  expect(panel.querySelector('a[href="/#applications"]')).toBeTruthy()
  expect(container.querySelector('[data-skill="tableau"]').textContent).toContain(t.applications.planBadge(2))
  expect(container.querySelector('[data-skill="sql"]').textContent).not.toContain(t.applications.planBadge(1))
})

test('the learning plan stays as it was for guests and without rejections', async () => {
  const { default: LearningRoadmapPanel } = await import('./results/LearningRoadmapPanel')
  useAuth.mockReturnValue({ user: null })
  const props = {
    profession: 'Data Analyst', total: 1, completed: 0, doneSkills: new Set(), openCats: new Set(['tools']), dragItem: null,
    entries: [['tools', [{ skill: 'tableau' }]]], onDragChange: vi.fn(), onMoveCategory: vi.fn(), onMoveSkill: vi.fn(),
    onToggleCategory: vi.fn(), onToggleSkill: vi.fn(), catLabel: value => value, t: translations.en, formatSkill: value => value,
    demand: [], renderCourses: () => null,
  }
  await render(<LearningRoadmapPanel {...props} />)
  expect(api.getApplications).not.toHaveBeenCalled()
  expect(container.querySelector('[aria-labelledby="learning-rejections-title"]')).toBeNull()
})

test('the demo learning plan does not compare the rejections of the signed-in user', async () => {
  const { default: LearningRoadmapPanel } = await import('./results/LearningRoadmapPanel')
  const props = {
    profession: 'Data Analyst', total: 1, completed: 0, doneSkills: new Set(), openCats: new Set(['tools']), dragItem: null,
    entries: [['tools', [{ skill: 'tableau' }]]], onDragChange: vi.fn(), onMoveCategory: vi.fn(), onMoveSkill: vi.fn(),
    onToggleCategory: vi.fn(), onToggleSkill: vi.fn(), catLabel: value => value, t: translations.en, formatSkill: value => value,
    demand: [], renderCourses: () => null, showRejections: false,
  }
  await render(<LearningRoadmapPanel {...props} />)
  expect(api.getApplications).not.toHaveBeenCalled()
  expect(container.querySelector('[aria-labelledby="learning-rejections-title"]')).toBeNull()
})

const telegramCard = () => container.querySelector('[aria-labelledby="applications-telegram"]')

test.each(['en', 'ru', 'kk'])('Telegram reminders connect through the bot and disconnect (%s)', async lang => {
  const text = translations[lang].applications.telegram
  api.getApplications.mockResolvedValue({ items: [item('1')], summary: summary() })
  api.getTelegramLink.mockResolvedValue({ linked: false, available: true })
  api.startTelegramLink.mockResolvedValue({ url: 'https://t.me/careerflow_bot?start=link-code', expires_in: 900 })
  api.deleteTelegramLink.mockResolvedValue(null)
  const tab = { location: { href: '' }, opener: {}, close: vi.fn() }
  const open = vi.spyOn(window, 'open').mockReturnValue(tab)
  await render(<Applications />, lang)
  expect(telegramCard().textContent).toContain(text.privacy)
  await act(async () => [...telegramCard().querySelectorAll('button')].find(button => button.textContent === text.connect).click())
  expect(open).toHaveBeenCalledWith('', '_blank')
  expect(tab.location.href).toBe('https://t.me/careerflow_bot?start=link-code')
  expect(tab.opener).toBeNull()
  expect(telegramCard().textContent).toContain(text.waiting)
  // Without a Start button in Telegram, the same command can be sent by hand.
  expect(telegramCard().textContent).toContain(text.manual)
  expect(telegramCard().querySelector('code').textContent).toBe('/start link-code')
  expect(telegramCard().querySelector('a[href="https://t.me/careerflow_bot?start=link-code"]').textContent).toBe(text.openBot)

  await act(async () => [...telegramCard().querySelectorAll('button')].find(button => button.textContent === text.check).click())
  expect(telegramCard().textContent).toContain(text.notYet)
  api.getTelegramLink.mockResolvedValue({ linked: true, available: true })
  await act(async () => window.dispatchEvent(new Event('focus')))
  expect(telegramCard().textContent).toContain(text.linked)

  await act(async () => [...telegramCard().querySelectorAll('button')].find(button => button.textContent === text.disconnect).click())
  expect(api.deleteTelegramLink).toHaveBeenCalled()
  expect(telegramCard().textContent).toContain(text.connect)
  open.mockRestore()
})

test('the Telegram block needs a configured bot, not an application', async () => {
  api.getApplications.mockResolvedValue({ items: [item('1')], summary: summary() })
  api.getTelegramLink.mockResolvedValue({ linked: false, available: false })
  await render(<Applications />)
  expect(telegramCard()).toBeNull()
  act(() => root.unmount()); resetApplications(); root = createRoot(container)
  api.getApplications.mockResolvedValue({ items: [], summary: summary({ total: 0 }) })
  api.getTelegramLink.mockResolvedValue({ linked: true, available: true })
  await render(<Applications />)
  expect(telegramCard().textContent).toContain(translations.en.applications.telegram.disconnect)
})

test('a failed link request closes the opened tab and says so', async () => {
  const text = translations.en.applications.telegram
  api.getApplications.mockResolvedValue({ items: [item('1')], summary: summary() })
  api.getTelegramLink.mockResolvedValue({ linked: false, available: true })
  api.startTelegramLink.mockRejectedValue(new Error('offline'))
  const tab = { location: { href: '' }, close: vi.fn() }
  const open = vi.spyOn(window, 'open').mockReturnValue(tab)
  await render(<Applications />)
  await act(async () => [...telegramCard().querySelectorAll('button')].find(button => button.textContent === text.connect).click())
  expect(tab.close).toHaveBeenCalled()
  expect(telegramCard().textContent).toContain(text.error)
  open.mockRestore()
})

test('a step of the plan gives one reason, and its skill is read once', async () => {
  const { default: LearningRoadmapPanel, stepMeta } = await import('./results/LearningRoadmapPanel')
  const t = translations.en
  const step = { gain: 1, share: 0.4, unlocks: 2, hours: 3 }
  expect(stepMeta(step, null, t)).toBe([t.plan.gain(1), t.plan.hours(3)].join(' · '))
  expect(stepMeta({ ...step, gain: 0 }, null, t)).toContain(t.shell.onlyGap(2))
  await render(<LearningRoadmapPanel profession="Data Analyst" total={1} completed={0} doneSkills={new Set()} openCats={new Set()} dragItem={null}
    entries={[['tools', [{ skill: 'LLM' }]]]} onDragChange={vi.fn()} onMoveCategory={vi.fn()} onMoveSkill={vi.fn()} onToggleCategory={vi.fn()}
    onToggleSkill={vi.fn()} catLabel={value => value} t={t} formatSkill={value => value} demand={[]} renderCourses={() => null} />, 'en')
  const title = container.querySelector('#plan-now-title')
  expect(title.querySelector('input').getAttribute('aria-label')).toBe('LLM')
  expect(title.querySelector('span').getAttribute('aria-hidden')).toBe('true')
})
