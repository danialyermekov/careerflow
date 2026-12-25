import {
  MAX_EXPORT_ROWS,
  UTF8_BOM,
  escapeCsvCell,
  escapeMarkdownCell,
  exportFilename,
  fetchVacanciesForExport,
  serializeVacanciesCsv,
  serializeVacanciesMarkdown,
} from './vacancyExport'
import { translations } from '../i18n'

const job = (title, extra = {}) => ({
  title,
  company: 'Kaspi, "Holding"',
  profession: 'Data Analyst',
  location_city: 'almaty',
  work_format: 'office',
  eligibility: 'kz',
  salary_min: 700000,
  salary_max: 900000,
  salary_currency: 'KZT',
  salary_period: 'month',
  source: 'hh',
  published_at: '2026-12-18T06:00:00+00:00',
  url: 'https://hh.kz/vacancy/123',
  skills: ['sql', 'python'],
  ...extra,
})

test('CSV includes UTF-8 BOM, RFC 4180 escapes quotes/commas/newlines and omits descriptions', () => {
  const text = translations.ru.shell.marketPage
  const csv = serializeVacanciesCsv([job('Аналитик данных, "Senior"\nBI', { description: 'NEVER EXPORT' })], {
    lang: 'ru',
    marketText: text,
    professionsMap: translations.ru.professions,
    labels: text.export.columns,
    skillMatch: false,
  })
  expect(csv.startsWith(UTF8_BOM)).toBe(true)
  expect(csv).toContain('"Аналитик данных, ""Senior""\nBI"')
  expect(csv).toContain('"Kaspi, ""Holding"""')
  expect(csv).not.toContain('NEVER EXPORT')
  expect(escapeCsvCell('plain')).toBe('plain')
  expect(escapeCsvCell('a,b')).toBe('"a,b"')
})

test('Markdown table escapes pipe characters and includes skill-match counts when active', () => {
  const text = translations.en.shell.marketPage
  const md = serializeVacanciesMarkdown(
    [job('Data | BI Analyst', { matched_skills: ['sql', 'python'], missing_skills: ['airflow'] })],
    {
      lang: 'en',
      marketText: text,
      professionsMap: translations.en.professions,
      labels: text.export.columns,
      skillMatch: true,
    },
  )
  expect(md).toContain('Data \\| BI Analyst')
  expect(md).toContain(text.export.columns.matchedCount)
  expect(md).toContain(text.export.columns.missingCount)
  expect(md).toContain('| 2 | 1 |')
  expect(escapeMarkdownCell('A | B\nC')).toBe('A \\| B C')
})

test('fetchVacanciesForExport pages by 50 and caps at 500 rows', async () => {
  const calls = []
  const fetchPage = async (offset, limit) => {
    calls.push({ offset, limit })
    const items = Array.from({ length: limit }, (_, idx) => job(`Job ${offset + idx}`))
    return { total: 1200, offset, items }
  }
  const rows = await fetchVacanciesForExport(fetchPage)
  expect(rows).toHaveLength(MAX_EXPORT_ROWS)
  expect(calls).toHaveLength(10)
  expect(calls[0]).toEqual({ offset: 0, limit: 50 })
  expect(calls[9]).toEqual({ offset: 450, limit: 50 })
})

test('exportFilename follows careerflow-vacancies-YYYY-MM-DD.{csv,md}', () => {
  const date = new Date('2026-12-18T12:00:00Z')
  expect(exportFilename('csv', date)).toBe('careerflow-vacancies-2026-12-18.csv')
  expect(exportFilename('md', date)).toBe('careerflow-vacancies-2026-12-18.md')
})


test('a title that starts like a formula is written as text, a number stays a number', () => {
  expect(escapeCsvCell('=HYPERLINK("https://evil.example")')).toBe('"\'=HYPERLINK(""https://evil.example"")"')
  for (const start of ['+', '-', '@', '\t']) expect(escapeCsvCell(`${start}cmd`)).toBe(`'${start}cmd`)
  expect(escapeCsvCell(-5)).toBe('-5')
})

test('a job open in several cities names each of them', () => {
  const text = translations.ru.shell.marketPage
  const md = serializeVacanciesMarkdown([job('DevOps', { other_cities: ['astana', 'moscow'] })],
    { lang: 'ru', marketText: text, professionsMap: {}, labels: text.export.columns, skillMatch: false })
  expect(md).toContain('| Алматы, Астана, Москва |')
})
