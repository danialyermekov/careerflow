import { releaseDay } from './Changelog'

test.each([['kk', '2026 жылғы 24 желтоқсан'], ['ru', '24 декабря 2026 г.'], ['en', 'December 24, 2026']])('the day of a release is written in %s', (lang, text) => {
  expect(releaseDay('2026-12-24', lang)).toBe(text)
})
