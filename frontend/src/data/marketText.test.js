import { countryParam, marketText, sourceSite } from './marketText'
import { translations } from '../i18n'

test("Russia's wording replaces Kazakhstan's only where it differs", () => {
  const text = translations.ru.shell.marketPage
  expect(marketText(text, 'KZ')).toBe(text)
  const ru = marketText(text, 'RU')
  expect(ru.title).toBe('IT-вакансии в России')
  expect(ru.places).toEqual({ ...text.places, country: 'В России' })
  expect(ru.extraFilters.eligibilityOptions.ru_listed).toBe('Удалённо в России')
  expect(ru.extraFilters.freshLabel).toBe(text.extraFilters.freshLabel)
})

test('Kazakhstan sends no country; hh links name their own site', () => {
  expect(countryParam('KZ')).toEqual({})
  expect(countryParam('RU')).toEqual({ country: 'RU' })
  const names = { hh: 'hh.kz', freehire: 'freehire.me' }
  expect(sourceSite({ source: 'hh', url: 'https://hh.ru/vacancy/1' }, names)).toBe('hh.ru')
  expect(sourceSite({ source: 'hh', url: 'https://hh.kz/vacancy/1' }, names)).toBe('hh.kz')
  expect(sourceSite({ source: 'freehire', url: 'https://freehire.me/jobs/x' }, names)).toBe('freehire.me')
})
