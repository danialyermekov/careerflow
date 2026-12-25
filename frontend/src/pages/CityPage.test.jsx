import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import { translations } from '../i18n'
import * as api from '../utils/api'
import CityPage from './CityPage'
import { CITY_PAGES, CITY_ROUTES, cityFromPage, cityPath, inCity } from '../data/cityPages'
import { pageMetadata } from '../data/seoLocalized'

vi.mock('../utils/api')

let root, container
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  window.history.replaceState({}, '', '/')
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
  api.getMarketVacancies.mockResolvedValue({ total: 2, offset: 0, items: [], cities: [{ city: 'almaty', count: 2 }] })
  api.getMarketCompanies.mockResolvedValue({ total: 0, items: [] })
})
afterEach(() => { act(() => root.unmount()); container.remove(); vi.resetAllMocks(); window.history.replaceState({}, '', '/') })

const render = async (node, lang = 'ru') => act(async () => root.render(<AppProvider initialLanguage={lang}>{node}</AppProvider>))
const almaty = {
  country: 'KZ', updated: '2026-12-24', city: 'almaty', total: 4000, open: 2500, share: .625, new_7d: 600, junior: 300,
  formats: [{ format: 'office', open: 1800, share: .72 }, { format: 'hybrid', open: 700, share: .28 }, { format: 'remote', open: 0, share: 0 }],
  professions: [{ profession: 'QA Engineer', slug: 'qa-engineer', open: 200, share: .08 }], skills: [{ skill: 'ci/cd', open: 500, share: .2 }],
  country_salary: { currency: 'KZT', count: 900, median: 500000, p25: 400000, p75: 700000 },
  with_salary: 700, period: 'month', groups: [{ currency: 'KZT', count: 700, median: 600000, p25: 450000, p75: 800000 }], levels: [{ level: 'junior', open: 300, groups: [] }],
  history: { counted_since: '2026-12-23', notes: [], series: [{ day: '2026-12-23', open: 2400, reconstructed: false }, { day: '2026-12-24', open: 2500, reconstructed: false }] },
}

test('every city has an address, a name in the sentence and its own metadata in every language', () => {
  for (const lang of ['en', 'ru', 'kk']) {
    const titles = ['/cities', ...CITY_ROUTES.map(route => `/${route}`)].map(route => pageMetadata(route, lang, translations[lang]).title)
    expect(new Set(titles).size).toBe(CITY_ROUTES.length + 1)
  }
  expect([inCity('almaty', 'en'), inCity('moscow', 'ru'), inCity('astana', 'kk')]).toEqual(['in Almaty', 'в Москве', 'Астанадағы'])
  expect(cityFromPage('cities/ridder')).toBeNull()
  expect(cityPath('ridder')).toBeNull()
})

test('shows who is wanted in the city, what is paid next to the country, and only its vacancies', async () => {
  api.getMarketCity.mockResolvedValue(almaty)
  await render(<CityPage page="cities/almaty" />)
  const text = translations.ru.shell.cityPage
  expect(container.querySelector('h1').textContent).toBe('IT-вакансии в Алматы')
  expect(container.querySelector('dl').textContent).toContain('63%')
  const href = id => container.querySelector(`[aria-labelledby="${id}"] a`).getAttribute('href')
  expect(href('city-professions')).toBe('/ru/market?city=almaty&profession=qa-engineer#market-vacancies')
  expect(href('city-skills')).toBe('/ru/market?city=almaty&skill=ci%2Fcd#market-vacancies')
  expect(href('market-levels')).toBe('/ru/market?city=almaty&level=junior#market-vacancies')
  expect([...container.querySelectorAll('[aria-labelledby="city-formats"] tbody th')].map(row => row.textContent)).toEqual(['Офис', 'Гибрид'])
  expect(container.querySelector('[aria-labelledby="city-salaries"]').textContent).toMatch(/Медиана по всей стране: 500.000/)
  expect(api.getMarketVacancies).toHaveBeenCalledWith(expect.objectContaining({ city: 'almaty' }))
  expect(api.getMarketCompanies).toHaveBeenCalledWith(expect.objectContaining({ city: 'almaty' }))
  // The page's own city is not a filter to take off, and the address does not repeat it.
  expect([...container.querySelectorAll('select')].map(select => select.getAttribute('aria-label'))).not.toContain(translations.ru.shell.marketPage.cityLabel)
  expect(window.location.search).toBe('')
  expect(text.none('в Алматы')).not.toBe('')
})

test('a Russian city keeps its market in the links, and one without vacancies says so', async () => {
  api.getMarketCity.mockResolvedValue({ ...almaty, country: 'RU', city: 'kazan' })
  await render(<CityPage page="cities/kazan" />)
  expect(container.querySelector('[aria-labelledby="city-professions"] a').getAttribute('href')).toBe('/ru/market?city=kazan&profession=qa-engineer&country=ru#market-vacancies')
  expect(api.getMarketVacancies).toHaveBeenCalledWith(expect.objectContaining({ city: 'kazan', country: 'RU' }))
  api.getMarketCity.mockResolvedValue({ ...almaty, city: 'semey', open: 0, share: 0, professions: [], skills: [], history: null })
  await render(<CityPage page="cities/semey" />)
  expect(container.textContent).toContain('Сейчас в Семее нет открытых IT-вакансий.')
})

test('the list shows the numbers of one country and links the cities of the other', async () => {
  api.getMarketCities.mockResolvedValue({ total: 4000, items: [{ city: 'almaty', open: 2500, share: .625, junior: 700, profession: 'Data Analyst', salary: { currency: 'KZT', median: 650000 } }, { city: 'astana', open: 900, share: .225, junior: 0, profession: 'QA Engineer', salary: null }, { city: 'taraz', open: 0, share: 0 }] })
  await render(<CityPage page="cities" />, 'en')
  expect([...container.querySelectorAll('[aria-labelledby="cities-list"] tbody tr')].map(row => [...row.children].map(cell => cell.textContent)))
    .toEqual([['Almaty', '2,500', '63%', '700', 'Data Analyst', '₸650,000'], ['Astana', '900', '23%', '0', 'QA Engineer', '—'], ['Taraz', '0', '', '', '', '—']])
  expect(container.querySelector('a[href="/cities/moscow"]').textContent).toBe('Moscow')
  await act(async () => [...container.querySelectorAll('button')].find(button => button.textContent === translations.en.shell.marketPage.countries.RU).click())
  expect(api.getMarketCities).toHaveBeenLastCalledWith('RU')
  expect(container.querySelector('h1').textContent).toBe(translations.en.shell.cityPage.russia.indexTitle)
  expect(Object.keys(CITY_PAGES.KZ).every(city => container.querySelector(`a[href="/cities/${city}"]`))).toBe(true)
})
