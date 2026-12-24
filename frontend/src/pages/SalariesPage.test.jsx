import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import { translations } from '../i18n'
import * as api from '../utils/api'
import SalariesPage, { salaryLimit } from './SalariesPage'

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
