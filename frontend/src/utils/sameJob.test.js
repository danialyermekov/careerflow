import { expect, test } from 'vitest'
import { jobKey } from './sameJob'

const key = jobKey({ company: 'ТОО «Kaspi Bank»', title: 'Программист 1С' })

test('one job published again has one key', () => {
  expect(key).toBeTruthy()
  expect(jobKey({ company: 'Kaspi Bank. ИТ Департамент', title: 'программист 1C' })).toBe(key) // Latin C
  expect(jobKey({ company: 'KASPI BANK (Алматы)', title: 'Программист, 1С' })).toBe(key)
})

test('another title or employer is another job', () => {
  expect(jobKey({ company: 'Kaspi Bank', title: 'Программист 1С junior' })).not.toBe(key)
  expect(jobKey({ company: 'Halyk Bank', title: 'Программист 1С' })).not.toBe(key)
  expect(jobKey({ company: 'Acme', title: 'C++ developer' })).not.toBe(jobKey({ company: 'Acme', title: 'C# developer' }))
})

test('without a company or a title there is no key', () => {
  expect(jobKey({ company: null, title: 'Аналитик' })).toBe('')
  expect(jobKey({ company: 'ТОО', title: 'Аналитик' })).toBe('')
  expect(jobKey({ company: 'Acme' })).toBe('')
  expect(jobKey()).toBe('')
})
