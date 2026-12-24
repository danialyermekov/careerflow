import { money, moneyRange } from './money'
import { salaryText } from './salaryText'

const plain = text => text.replace(/[\u00A0\u202F]/g, ' ')

test('Kazakh sums are written like the other numbers of the site', () => {
  expect(plain(money(700000, 'KZT', 'kk'))).toBe('700 000 ₸')
  expect(plain(money(700000, 'KZT', 'ru'))).toBe('700 000 ₸')
  expect(plain(salaryText({ salary_min: 500000, salary_currency: 'KZT', salary_period: 'month' }, 'kk', { perMonth: '/ай' }))).toBe('500 000 ₸/ай')
})

test('a range has the sign where the language puts it', () => {
  expect(plain(moneyRange(500000, 1000000, 'KZT', 'kk'))).toBe('500 000–1 000 000 ₸')
  expect(plain(moneyRange(500000, 1000000, 'KZT', 'en'))).toBe('₸500,000–₸1,000,000')
})
