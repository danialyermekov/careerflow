import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import { translations } from '../i18n'
import { plural } from '../locales/plural'
import SkillDemand from './SkillDemand'
import MarketChart from './MarketChart'

let root, container
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
})
afterEach(() => { act(() => root.unmount()); container.remove() })

const render = async (node, lang = 'en') => act(async () => root.render(<AppProvider initialLanguage={lang}>{node}</AppProvider>))
const skills = count => Array.from({ length: count }, (_, index) => ({
  skill: `skill${index}`, share: (count - index) / 20, known: index % 2 === 0, vacancies: count - index, unlocks: index % 2 ? index : 0,
}))
const matches = (items, extra = {}) => ({ status: 'done', data: { total: 40, market: { sample: 40, reliable: true, coverage: .5, skills: items, ...extra } } })

test.each(['en', 'ru', 'kk'])('lists required skills with shares, owned and missing status in %s', async lang => {
  const text = translations[lang].shell
  await render(<SkillDemand matches={matches([
    { skill: 'sql', share: .82, known: true, vacancies: 33, unlocks: 0 },
    { skill: 'airflow', share: .54, known: false, vacancies: 22, unlocks: 9 },
  ])} country="RU" />, lang)
  const rows = [...container.querySelectorAll('tbody tr')]
  expect(rows[0].querySelector('a').getAttribute('href')).toBe(`${lang === 'en' ? '' : `/${lang}`}/skills/sql?country=ru`)
  expect(rows.map(row => row.querySelector('th').firstChild.textContent)).toEqual(['SQL', 'Airflow'])
  expect(rows.map(row => row.dataset.known)).toEqual(['true', 'false'])
  expect(rows[0].textContent).toContain('82%')
  expect(rows[0].textContent).toContain(text.have)
  expect(rows[1].textContent).toContain(text.missing)
  expect(rows[1].textContent).toContain(text.onlyGap(9))
  expect([...container.querySelectorAll('tbody i')].map(bar => bar.style.width)).toEqual(['82%', '54%'])
  expect(container.textContent).toContain(text.skillDemandNote('40'))
})

test('shows eight skills until the reader asks for all of them', async () => {
  await render(<SkillDemand matches={matches(skills(12))} />)
  expect(container.querySelectorAll('tbody tr')).toHaveLength(8)
  const more = container.querySelector('button[aria-expanded]')
  expect(more.textContent).toBe(translations.en.shell.showAll(12))
  await act(async () => more.click())
  expect(container.querySelectorAll('tbody tr')).toHaveLength(12)
  expect(more.getAttribute('aria-expanded')).toBe('true')
})

test('marks a small sample and stays empty without data', async () => {
  await render(<SkillDemand matches={matches(skills(2), { sample: 7, reliable: false })} />)
  expect(container.textContent).toContain(translations.en.vacancies.unreliable(7))
  await render(<SkillDemand matches={{ status: 'error' }} />)
  expect(container.textContent).toBe('')
})

test('the chart names real dates, ends on the latest value and moves with the keyboard', async () => {
  const series = [
    { day: '2026-12-15', open: 3751, new: 3751, reconstructed: true },
    { day: '2026-12-16', open: 3645, new: 9, reconstructed: false },
    { day: '2026-12-17', open: 3700, new: 80, reconstructed: false },
  ]
  await render(<MarketChart series={series} title="Open vacancies" countedSince="2026-12-16" />)
  const caption = container.querySelector('figcaption strong')
  expect(caption.textContent).toBe('Dec 17 · 3,700')
  expect(container.textContent).toContain('History since Dec 15')
  expect(container.textContent).toContain(translations.en.shell.chartReconstructed)
  const plot = container.querySelector('svg')
  expect(plot.getAttribute('aria-label')).toContain('December 15 · 3751')
  await act(async () => plot.dispatchEvent(new KeyboardEvent('keydown', { key: 'Home', bubbles: true })))
  expect(caption.textContent).toBe('Dec 15 · 3,751')
  await act(async () => plot.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true })))
  expect(caption.textContent).toBe('Dec 16 · 3,645')
})

test('the chart explains a missing history', async () => {
  await render(<MarketChart series={[]} title="Open vacancies" />)
  expect(container.textContent).toContain(translations.en.shell.chartEmpty)
})

test('counts agree with each language', () => {
  expect([1, 2, 5, 11, 21, 22, 25].map(n => plural('ru', n, ['вакансия', 'вакансии', 'вакансий'])))
    .toEqual(['вакансия', 'вакансии', 'вакансий', 'вакансий', 'вакансия', 'вакансии', 'вакансий'])
  expect(translations.ru.shell.nextUnlock('Tableau', 9)).toBe('Выучите навык «Tableau»: это единственный недостающий навык ещё в 9 вакансиях.')
  expect(translations.ru.shell.nextUnlock('Tableau', 1)).toContain('в 1 вакансии')
  expect(translations.en.shell.vacanciesCount(1)).toBe('1 vacancy')
  for (const lang of ['ru', 'kk']) {
    expect(Object.keys(translations[lang].shell).sort()).toEqual(Object.keys(translations.en.shell).sort())
  }
})

test.each(['en', 'ru', 'kk'])('the chart marks days when a source joined or the rules changed in %s', async lang => {
  const text = translations[lang].shell
  const series = [
    { day: '2026-12-17', open: 3440, new: 0, reconstructed: false },
    { day: '2026-12-18', open: 2992, new: 0, reconstructed: false },
    { day: '2026-12-19', open: 2200, new: 0, reconstructed: false },
    { day: '2026-12-25', open: 2300, new: 0, reconstructed: false },
  ]
  const notes = [{ day: '2026-12-25', kind: 'rules', source: null }, { day: '2026-12-18', kind: 'source', source: 'hh' }, { day: '2026-12-19', kind: 'rules', source: null },
    { day: '2026-12-17', kind: 'source', source: 'freehire' }]
  await render(<MarketChart series={series} title="Open" countedSince="2026-12-17" notes={notes} />, lang)
  expect(container.querySelectorAll('svg line[class*="noteLine"]')).toHaveLength(3)
  expect(container.querySelector('details summary').textContent).toBe(text.chartWhy(3))
  expect(container.querySelector('details').open).toBe(false)
  expect(container.textContent).toContain(text.chartNoteSource('hh.kz'))
  const rules = ['2026-12-19', '2026-12-25', '2026-12-26', '2027-01-01'].map(text.chartNoteRules)
  expect(new Set(rules).size).toBe(4)
  expect(container.textContent).toContain(rules[0])
  expect(container.textContent).toContain(rules[1])
  expect(container.textContent).not.toContain(text.chartNoteSource('freehire.me'))
})

test('a skill whose job another one does is not called missing', async () => {
  const text = translations.en.shell
  await render(<SkillDemand matches={matches([
    { skill: 'php', share: 0.1, known: true, unlocks: 0 }, { skill: 'java', share: 0.3, known: false, unlocks: 0 }, { skill: 'git', share: 0.3, known: false, unlocks: 0 },
  ])} instead={{ java: 'php' }} />)
  const rows = [...container.querySelectorAll('tbody tr')].map(row => row.textContent)
  expect(rows[1]).toContain(text.instead('PHP'))
  expect(rows[1]).not.toContain(text.missing)
  expect(rows[2]).toContain(text.missing)
})

test('"X instead" is said only when the person has X', async () => {
  const text = translations.en.shell
  await render(<SkillDemand matches={matches([
    { skill: 'python', share: 0.4, known: false, unlocks: 0 }, { skill: 'c++', share: 0.3, known: false, unlocks: 0 },
  ])} instead={{ 'c++': 'python' }} />)
  const rows = [...container.querySelectorAll('tbody tr')].map(row => row.textContent)
  expect(rows[1]).toContain(text.missing)
  expect(container.textContent).not.toContain(text.instead('Python'))
})

test('the chart starts at comparedFrom, waits when fewer than five comparable days exist, and toggles full history with notes', async () => {
  const series = Array.from({ length: 10 }, (_, index) => ({ day: `2026-12-${20 + index}`, open: index < 5 ? 3000 : 1900 - index, new: 1, reconstructed: false }))
  const notes = [{ day: '2026-12-22', kind: 'rules', source: null }, { day: '2026-12-25', kind: 'rules', source: null }]
  const shown = () => container.querySelector('svg')?.getAttribute('aria-label') || ''
  await render(<MarketChart series={series} title="Open" comparedFrom="2026-12-25" notes={notes} />)
  expect(shown()).not.toContain('3000')
  expect(container.textContent).not.toContain(translations.en.shell.chartNoteRules('2026-12-25'))
  await act(async () => container.querySelector('figure button').click())
  expect(shown()).toContain('3000')
  expect(container.textContent).toContain(translations.en.shell.chartNoteRules('2026-12-25'))
  await render(<MarketChart key="few" series={series} title="Open" comparedFrom="2026-12-28" notes={notes} country="RU" />)
  expect(container.querySelector('svg')).toBeNull()
  expect(container.textContent).toContain(translations.en.shell.chartFewDays)
  expect(container.textContent).toContain('1,891')
  await act(async () => container.querySelector('figure button').click())
  expect(shown()).toContain('3000')
  expect(container.textContent).toContain(translations.en.shell.chartNoteRules('2026-12-25'))
})

