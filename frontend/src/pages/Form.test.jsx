import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { Simulate } from 'react-dom/test-utils'
import { AppProvider } from '../context/AppContext'
import { translations } from '../i18n'
import * as api from '../utils/api'
import Form, { suggestSkills, similarSkills, completeSkill, skillsInText } from './Form'

vi.mock('../utils/api')

let root, container
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  localStorage.setItem('lang', 'en'); sessionStorage.clear(); window.history.replaceState({}, '', '/')
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
})
afterEach(() => { act(() => root.unmount()); container.remove(); vi.resetAllMocks() })

const render = async () => act(async () => root.render(<AppProvider initialLanguage="en"><Form onSubmit={vi.fn()} /></AppProvider>))
const chips = () => [...container.querySelectorAll('span')].filter(node => node.querySelector('button[aria-label]')).map(node => node.textContent.trim())
const type = async value => {
  const input = container.querySelector('input[role="combobox"]')
  await act(async () => Simulate.change(input, { target: { value } }))
  await act(async () => Simulate.keyDown(input, { key: 'Enter' }))
}

test('Enter completes a half-typed skill and keeps a skill outside the list as typed', async () => {
  await render()
  await type('Statist')
  await type('Haskell')
  expect(chips()).toEqual(['Statistics', 'Haskell'])
})

test('suggestions cover the skills vacancies ask for', () => {
  expect(completeSkill('figm', ['Figma'])).toBe('Figma')
  expect(completeSkill('Go', ['Go', 'Google Analytics'])).toBe('Go')
})

test('choosing a target profession offers the skills its vacancies ask for most', async () => {
  api.getMarket.mockResolvedValue({ series: [], skills: [{ skill: 'sql', share: .6 }, { skill: 'powerbi', share: .4 }] })
  await render()
  const select = container.querySelector('#target-profession')
  await act(async () => Simulate.change(select, { target: { value: 'Data Analyst' } }))
  expect(api.getMarket).toHaveBeenCalledWith('Data Analyst', 30, { place: '', level: '' })
  const text = translations.en.form.target
  const addAll = [...container.querySelectorAll('button')].find(button => button.textContent === text.addAll)
  expect(container.textContent).toContain('+ SQL')
  await act(async () => addAll.click())
  expect(chips()).toEqual(['SQL', 'Power BI'])
})

test.each([[400, 'unreadable'], [503, 'failed']])('a resume the server answers %s to is explained and adds no skills', async (status, key) => {
  api.parseResume.mockRejectedValue(Object.assign(new Error('API error'), { status }))
  await render()
  const file = new File(['%PDF python sql'], 'resume.pdf', { type: 'application/pdf' })
  await act(async () => Simulate.change(container.querySelector('input[type="file"]'), { target: { files: [file] } }))
  expect(container.textContent).toContain(translations.en.form.resume[key])
  expect(chips()).toEqual([])
})

test('the profession of a resume is named in the language of the page and its skills are offered', async () => {
  api.parseResume.mockResolvedValue({ skills: ['SQL'], role: 'Data Analyst' })
  await render()
  await act(async () => Simulate.change(container.querySelector('input[type="file"]'), { target: { files: [new File(['x'], 'resume.pdf')] } }))
  expect(chips()).toEqual(['SQL'])
  expect(container.querySelector('#target-profession').value).toBe('Data Analyst')
})

test.each([[['SQL']], [[]]])('what a resume lists and the site does not know is named and not added (known: %j)', async skills => {
  api.parseResume.mockResolvedValue({ skills, unknown: ['SHAP', 'Optuna'], role: '' })
  await render()
  await act(async () => Simulate.change(container.querySelector('input[type="file"]'), { target: { files: [new File(['x'], 'cv.txt')] } }))
  expect(chips()).toEqual(skills)
  const said = container.textContent
  expect(said).toContain(translations.en.form.resume.unknown('SHAP, Optuna'))
  expect(said).not.toContain(translations.en.form.resume.unsupported)
})

test('the text fallback finds C++ and C# and does not take "the rest" for REST', () => {
  expect(skillsInText('C++, C#, Node.js; the rest of the team')).toEqual(['C++', 'C#'])
  expect(skillsInText('REST API, JS')).toEqual(['JavaScript', 'REST API'])
})


test.each([['питон', 'Python'], ['ML', 'Machine learning'], ['k8s', 'Kubernetes'], ['эксель', 'Excel'], ['c', 'c'], ['R', 'R'], ['ruby', 'ruby'], ['SQ', 'SQ']])(
  'a typed %s becomes %s', (typed, skill) => {
    expect(completeSkill(typed, ['Python', 'CSS', 'R', 'React', 'Ruby on Rails', 'SQL', 'SQLAlchemy'])).toBe(skill)
  })

test('the skill still in the field is sent with the profile', async () => {
  const onSubmit = vi.fn()
  await act(async () => root.render(<AppProvider initialLanguage="en"><Form onSubmit={onSubmit} /></AppProvider>))
  await type('Python')
  await act(async () => Simulate.change(container.querySelector('input[role="combobox"]'), { target: { value: 'эксель' } }))
  await act(async () => Simulate.submit(container.querySelector('form')))
  expect(onSubmit.mock.calls[0][0].skills).toEqual(['Python', 'Excel'])
})

test('the market is Kazakhstan until another is chosen, and the profile carries the choice', async () => {
  api.getMarket.mockResolvedValue({ series: [], skills: [] })
  const onSubmit = vi.fn()
  await act(async () => root.render(<AppProvider initialLanguage="en"><Form onSubmit={onSubmit} /></AppProvider>))
  await type('Python')
  const submit = () => act(async () => Simulate.submit(container.querySelector('form')))
  await submit()
  expect(onSubmit.mock.calls[0][0]).toEqual({ skills: ['Python'], lang: 'en' })
  await act(async () => Simulate.change(container.querySelector('#search-country'), { target: { value: 'RU' } }))
  await act(async () => Simulate.change(container.querySelector('#target-profession'), { target: { value: 'Data Analyst' } }))
  expect(api.getMarket).toHaveBeenLastCalledWith('Data Analyst', 30, { place: '', level: '', country: 'RU' })
  await submit()
  expect(onSubmit.mock.calls[1][0]).toEqual({ skills: ['Python'], lang: 'en', country: 'RU' })
})

test('the form keeps the market of the profile being edited and of the page it was opened from', async () => {
  await act(async () => root.render(<AppProvider initialLanguage="en"><Form onSubmit={vi.fn()} initialProfile={{ skills: ['Go'], country: 'RU' }} /></AppProvider>))
  expect(container.querySelector('#search-country').value).toBe('RU')
  act(() => root.unmount()); root = createRoot(container)
  window.history.replaceState({}, '', '/?country=ru#profile')
  await render()
  expect(container.querySelector('#search-country').value).toBe('RU')
  window.history.replaceState({}, '', '/')
})

test('a pasted list becomes several skills, and a long one is not refused by the server', async () => {
  await render()
  const input = container.querySelector('input[role="combobox"]')
  const paste = text => act(async () => Simulate.paste(input, { clipboardData: { getData: () => text } }))
  await paste('Python, sql;\nExcel\n• Docker, python')
  expect(chips().map(chip => chip.replace(/×$/, '').trim())).toEqual(['Python', 'SQL', 'Excel', 'Docker'])
  await type('x'.repeat(300))
  expect(Math.max(...chips().map(chip => chip.length))).toBeLessThanOrEqual(101)
})

test('suggestions start with the skill typed in full, then those it begins', () => {
  expect(suggestSkills('r', [])[0]).toBe('R')
  // By the name on the page too; the list keeps the English one, which every page and the server know.
  expect(suggestSkills('сет', [], 8, 'ru')).toEqual(['Networking', 'Firewalls'])
  expect(suggestSkills('requirem', [], 8, 'ru')).toEqual(['Requirements analysis'])
  expect(completeSkill('Монитор', ['Monitoring', 'Networking'], 'ru')).toBe('Monitoring')
  expect(completeSkill('Желілер', ['Monitoring', 'Networking'], 'kk')).toBe('Networking')
  expect(suggestSkills('sq', [])[0]).toBe('SQL')
  expect(suggestSkills('sql', ['SQL'])).not.toContain('SQL')
  expect(suggestSkills(' ', [])).toEqual([])
})

test('the profile being filled in is still there after a refresh, and gone after a reset', async () => {
  await render()
  await type('Python')
  await act(async () => root.unmount())
  root = createRoot(container)
  await render()
  expect(chips()).toHaveLength(1)
  await act(async () => [...container.querySelectorAll('button')].find(node => node.textContent === 'Reset form').click())
  expect(sessionStorage.getItem('careerflow-profile-draft')).toBeNull()
})

test('Back to a profile opened from a result finds what was added to it', async () => {
  const container = document.createElement('div'); document.body.appendChild(container)
  sessionStorage.setItem('careerflow-profile-draft', JSON.stringify({ skills: ['Python', 'Docker'], country: 'KZ' }))
  const root = createRoot(container)
  await act(async () => root.render(<AppProvider initialLanguage="en"><Form onSubmit={() => {}} initialProfile={{ skills: ['Python'], country: 'KZ' }} /></AppProvider>))
  expect(container.textContent).toContain('Docker')
  act(() => root.unmount()); container.remove(); sessionStorage.clear()
})

test('without skills the form leads to the chosen profession, until a skill is added', async () => {
  await render()
  const text = translations.en
  const profession = () => container.querySelector('a[href*="/professions/"]')
  const choose = value => act(async () => Simulate.change(container.querySelector('#target-profession'), { target: { value } }))
  const error = () => container.querySelector('#skills-error').textContent
  expect(profession()).toBeNull()
  await act(async () => Simulate.submit(container.querySelector('form')))
  expect(error()).toContain(text.form.noSkills.choose)
  await choose('Data Analyst')
  expect(error()).toBe('')
  expect(profession().getAttribute('href')).toBe('/professions/data-analyst')
  expect(profession().textContent).toBe(text.form.noSkills.open('Data Analyst'))
  await act(async () => Simulate.submit(container.querySelector('form')))
  expect(error()).toContain(text.form.noSkills.see)
  await act(async () => Simulate.change(container.querySelector('#search-country'), { target: { value: 'RU' } }))
  expect(profession().getAttribute('href')).toBe('/professions/data-analyst?country=ru')
  await type('Python')
  expect(profession()).toBeNull()
})

test('the target profession goes along with the profile', async () => {
  const onSubmit = vi.fn()
  await act(async () => root.render(<AppProvider initialLanguage="en"><Form onSubmit={onSubmit} /></AppProvider>))
  await act(async () => Simulate.change(container.querySelector('#target-profession'), { target: { value: 'Data Scientist' } }))
  await type('Python')
  await act(async () => Simulate.submit(container.querySelector('form')))
  expect(onSubmit.mock.calls[0][2]).toBe('Data Scientist')
  expect(onSubmit.mock.calls[0][0]).not.toHaveProperty('target')
})

test('the target profession is still chosen after a refresh', async () => {
  await render()
  await type('Python')
  await act(async () => Simulate.change(container.querySelector('#target-profession'), { target: { value: 'Data Scientist' } }))
  await act(async () => root.unmount())
  root = createRoot(container)
  await render()
  expect(container.querySelector('#target-profession').value).toBe('Data Scientist')
})

test('a misspelled skill is offered in its right spelling, a real one outside the list is left alone', () => {
  const similar = (typed, chosen = []) => similarSkills(typed, chosen, 'ru')
  expect(similar('Pyhton')[0]).toBe('Python')
  expect(similar('pyhto')[0]).toBe('Python')
  expect(similar('Kuberntes')[0]).toBe('Kubernetes')
  expect(similar('postgress')[0]).toBe('PostgreSQL')
  expect(similar('питонн')[0]).toBe('Python')
  expect(similar('Pyhton', ['Python'])).toEqual([])
  for (const typed of ['', 'sq', 'Python', 'Pytho', 'ml', 'питон', 'Dash', 'Perl', 'Haskell', 'Delphi', 'Svelte', 'Solidity', 'Keycloak', 'Erlang', 'Groovy', 'Elixir', 'Matlab', 'Clojure', 'Blender', 'Notion', 'Python, Pyhton'])
    expect([typed, similar(typed)]).toEqual([typed, []])
})

test('the right spelling replaces the word being typed and the one already added', async () => {
  await render()
  const input = container.querySelector('input[role=combobox]')
  const hint = () => container.querySelector('[data-similar]')
  const change = value => act(async () => { input.value = value; Simulate.change(input) })
  await change('Pyhton')
  expect(hint().textContent).toContain('Pyhton')
  await act(async () => hint().querySelector('button').click())
  expect(chips()).toEqual(['Python'])
  expect(input.value).toBe('')
  expect(hint()).toBeNull()
  await change('Kuberntes')
  await act(async () => Simulate.keyDown(input, { key: 'Enter' }))
  expect(chips()).toEqual(['Python', 'Kuberntes'])
  await act(async () => hint().querySelector('button').click())
  expect(chips()).toEqual(['Python', 'Kubernetes'])
  expect(hint()).toBeNull()
})
