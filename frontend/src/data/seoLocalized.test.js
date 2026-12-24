import { translations } from '../i18n'
import seo from './seo.json'
import { alternates, localizedPath, pageLink, pageMetadata, splitLangPath } from './seoLocalized'

test('splits and builds language addresses', () => {
  expect(splitLangPath('/ru/market')).toEqual({ lang: 'ru', route: '/market' })
  expect(splitLangPath('/kk')).toEqual({ lang: 'kk', route: '/' })
  expect(splitLangPath('/market')).toEqual({ lang: null, route: '/market' })
  expect(splitLangPath('/russia')).toEqual({ lang: null, route: '/russia' })
  expect(localizedPath('/', 'ru')).toBe('/ru')
  expect(localizedPath('/professions/data-analyst', 'kk')).toBe('/kk/professions/data-analyst')
  expect(localizedPath('/market', 'en')).toBe('/market')
  expect(alternates('/market').map(item => item.hreflang)).toEqual(['en', 'ru', 'kk', 'x-default'])
})

test('links keep the language, and private views open on the home page without loading it again', () => {
  window.history.replaceState({}, '', '/ru/market')
  expect(pageLink('/professions', 'ru')).toBe('/ru/professions')
  expect(pageLink('/#login', 'ru')).toBe('/ru#login')
  window.history.replaceState({}, '', '/#results/abc')
  expect(pageLink('/#login', 'ru')).toBe('/#login')
  window.history.replaceState({}, '', '/kk')
  expect(pageLink('/#profile', 'kk')).toBe('/kk#profile')
  expect(pageLink('/market', 'en')).toBe('/market')
  window.history.replaceState({}, '', '/')
})

test('every public page has its own title and description in each language', () => {
  for (const lang of ['ru', 'kk']) {
    const titles = new Set(), descriptions = new Set()
    for (const route of Object.keys(seo.pages)) {
      const { title, description } = pageMetadata(route, lang, translations[lang])
      expect(title).toMatch(/\| CareerFlow$/)
      titles.add(title); descriptions.add(description)
    }
    expect(titles.size).toBe(Object.keys(seo.pages).length)
    expect(descriptions.size).toBe(Object.keys(seo.pages).length)
  }
  expect(pageMetadata('/professions/data-analyst', 'ru', translations.ru).title).toBe('Аналитик данных: вакансии в Казахстане, навыки и зарплаты | CareerFlow')
  expect(pageMetadata('/market', 'en', translations.en)).toEqual(seo.pages['/market'])
})
