import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import { translations } from '../i18n'
import * as api from '../utils/api'
import SalariesPage from './SalariesPage'
import { salaryLimit } from '../components/SalaryBand'
import { verdict } from '../components/SalaryCheck'

vi.mock('../utils/api')

let root, container
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  window.history.replaceState({}, '', '/')
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
})
afterEach(() => { act(() => root.unmount()); container.remove(); vi.resetAllMocks(); window.history.replaceState({}, '', '/') })

const render = async () => act(async () => root.render(<AppProvider initialLanguage="ru"><SalariesPage /></AppProvider>))
const pay = (median, count = 9) => ({ count, median, p25: median - 100000, p75: median + 200000 })
const levels = { junior: null, 'junior-1-3': null, middle: null, senior: null, lead: null }
const overview = {
  country: 'KZ', updated: '2026-12-24', currency: 'KZT', open: 1000, with_salary: 200, salary: pay(600000, 200), levels: { ...levels, senior: pay(1100000, 12) },
  professions: [
    { profession: 'Backend Developer', slug: 'backend-developer', salary: pay(900000), levels: { ...levels, senior: pay(1000000) } },
    { profession: 'QA Engineer', slug: 'qa-engineer', salary: pay(500000), levels },
    { profession: 'Data Analyst', slug: 'data-analyst', salary: pay(400000), levels: { ...levels, senior: pay(1300000) } },
  ],
  skills: [{ skill: 'sql', ...pay(700000, 40) }], cities: [{ city: 'almaty', ...pay(650000, 80) }],
}
const names = () => [...container.querySelectorAll('[aria-labelledby=salaries-professions] tbody th')].map(cell => cell.textContent)

test('the scale ends at a round number above the largest salary', () => {
  expect([salaryLimit([]), salaryLimit([1100000]), salaryLimit([1500000]), salaryLimit([280000, null])]).toEqual([1, 1500000, 1500000, 300000])
})

test('compares professions, and for a level only those with enough salaries, the best paid first', async () => {
  api.getMarketSalariesOverview.mockResolvedValue(overview)
  await render()
  const job = translations.ru.professions
  expect(names()).toEqual([job['Backend Developer'], job['QA Engineer'], job['Data Analyst']])
  const band = () => container.querySelector('[aria-labelledby=salaries-professions] tbody b').style.left
  expect(band()).toBe('60%')  // 900 thousand of the 1.5 million at the end of the scale
  const button = name => [...container.querySelectorAll('button')].find(node => node.textContent === name)
  await act(async () => button('Senior').click())
  expect(names()).toEqual([job['Data Analyst'], job['Backend Developer']])
  expect(container.querySelector('[aria-live] strong').textContent.replace(/\D/g, '')).toBe('1100000')
  await act(async () => button('Lead').click())
  expect(names()).toEqual([])
  expect(container.textContent).toContain(translations.ru.shell.salariesPage.noneAtLevel)
  expect(container.querySelector('[aria-labelledby=salaries-skills] a').getAttribute('href')).toBe('/ru/skills/sql')
  expect(container.querySelector('[aria-labelledby=salaries-cities] a').getAttribute('href')).toBe('/ru/cities/almaty')
})

test('says so when too few vacancies state a salary', async () => {
  api.getMarketSalariesOverview.mockResolvedValue({ ...overview, salary: null, levels, professions: [], skills: [], cities: [], with_salary: 2 })
  await render()
  expect(container.textContent).toContain(translations.ru.shell.salariesPage.none)
  expect(container.querySelector('table')).toBeNull()
})

test('a sum is placed among the quartiles, no closer than they allow', () => {
  const salary = pay(500000)
  expect([399999, 400000, 498000, 550000, 700000, 700001].map(sum => verdict(sum, salary)))
    .toEqual([{ key: 'low' }, { key: 'below', percent: 20 }, { key: 'equal' }, { key: 'above', percent: 10 }, { key: 'above', percent: 40 }, { key: 'high' }])
})

test('checks an offer against a profession and a level, and leads to the vacancies that pay as much', async () => {
  api.getMarketSalariesOverview.mockResolvedValue(overview)
  await render()
  const text = translations.ru.shell.salariesPage.check
  const card = container.querySelector('[aria-labelledby=salary-check]')
  const [profession, level] = card.querySelectorAll('select')
  const change = (node, value) => act(async () => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(node), 'value').set.call(node, value)
    node.dispatchEvent(new Event(node.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }))
  })
  await change(card.querySelector('input'), '600')
  expect(card.querySelector('[role=status]').textContent).toBe(text.partial((600000).toLocaleString('ru')))
  await change(card.querySelector('input'), '1 200 000 ₸')
  expect(card.querySelector('strong').textContent).toBe(text.verdicts.high())
  await change(profession, 'data-analyst')
  await change(level, 'senior')
  expect(card.querySelector('strong').textContent).toBe(text.verdicts.below(8))  // 1.2 of 1.3 million
  expect(card.textContent).toContain(text.few)
  expect(card.querySelector('a').getAttribute('href')).toBe('/ru/market?profession=data-analyst&level=senior&min_salary=1200000#market-vacancies')
  await change(profession, 'qa-engineer')  // has no salaries at that level
  expect(level.value).toBe('')
  expect(card.querySelector('strong').textContent).toBe(text.verdicts.high())
})

test('marks a median of few vacancies, for a profession, a level and a city, and says what it is worth', async () => {
  const text = translations.ru.shell.salariesPage
  const only = { ...overview, levels: { ...levels, lead: pay(700000, 5) },
    professions: [{ ...overview.professions[0], salary: pay(900000, 40), levels: { ...levels, lead: pay(700000, 5) } }],
    cities: [{ city: 'almaty', ...pay(650000, 80) }, { city: 'astana', ...pay(600000, 6) }] }
  api.getMarketSalariesOverview.mockResolvedValue(only)
  await render()
  const card = id => container.querySelector(`[aria-labelledby=${id}]`)
  const rows = id => [...card(id).querySelectorAll('tbody tr')].map(row => row.textContent.includes(text.few))
  expect(rows('salaries-professions')).toEqual([false])
  expect(card('salaries-professions').textContent).not.toContain(text.fewNote(10))
  expect(rows('salaries-cities')).toEqual([false, true])
  expect(card('salaries-cities').textContent).toContain(text.fewNote(10))
  await act(async () => [...container.querySelectorAll('button')].find(node => node.textContent === 'Lead').click())
  expect(rows('salaries-professions')).toEqual([true])
  expect(card('salaries-professions').textContent).toContain(text.fewNote(10))
  // The audit's case: the level as a whole rests on five salaries, and no profession has enough of them.
  act(() => root.unmount()); root = createRoot(container)
  api.getMarketSalariesOverview.mockResolvedValue({ ...only, professions: [{ ...only.professions[0], levels }] })
  await render()
  await act(async () => [...container.querySelectorAll('button')].find(node => node.textContent === 'Lead').click())
  expect(card('salaries-professions').textContent).toContain(text.fewNote(10))
})

test('puts the overall median in the page heading and separates low-sample professions below reliable ones', async () => {
  const mixed = {
    ...overview,
    professions: [
      { profession: 'Backend Developer', slug: 'backend-developer', salary: pay(700000, 15), levels },
      { profession: 'Machine Learning Engineer', slug: 'ml-engineer', salary: pay(975000, 6), levels },
    ],
  }
  api.getMarketSalariesOverview.mockResolvedValue(mixed)
  await render()
  expect(container.querySelector('h1').textContent).toMatch(/600\s?000/)
  expect(container.querySelector('[aria-labelledby=salaries-professions] [aria-live=polite]')).toBeNull() // said once, in the heading
  const tables = container.querySelectorAll('[aria-labelledby=salaries-professions] table')
  expect(tables).toHaveLength(2)
  expect(tables[0].textContent).toContain(translations.ru.professions['Backend Developer'])
  expect(tables[1].textContent).toContain(translations.ru.professions['Machine Learning Engineer'])
  expect(container.querySelector('[aria-labelledby=salaries-professions] h3').textContent)
    .toBe(translations.ru.shell.salariesPage.fewGroupTitle(10))
})

