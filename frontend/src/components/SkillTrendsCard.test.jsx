import React, { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import { translations } from '../i18n'
import * as api from '../utils/api'
import SkillTrendsCard, { skillColor } from './SkillTrendsCard'

jest.mock('../utils/api')

let root, container
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  container = document.createElement('div')
  document.body.appendChild(container)
  root = createRoot(container)
})
afterEach(() => {
  act(() => root.unmount())
  container.remove()
  jest.resetAllMocks()
})

const render = async (node, lang = 'ru') => act(async () => root.render(<AppProvider initialLanguage={lang}>{node}</AppProvider>))

const SAMPLE_SKILLS = [
  { skill: 'python', open: 220, share: 0.22, change: 0.04 },
  { skill: 'sql', open: 200, share: 0.20, change: 0.01 },
  { skill: 'git', open: 150, share: 0.15, change: -0.02 },
  { skill: 'docker', open: 120, share: 0.12, change: 0 },
  { skill: 'aws', open: 110, share: 0.11, change: 0.01 },
  { skill: 'linux', open: 100, share: 0.10, change: 0 },
]

const SAMPLE_HISTORY = {
  days: 30,
  dates: ['2026-12-15', '2026-12-16', '2026-12-17'],
  totals: [1000, 1000, 1000],
  reconstructed: [false, false, false],
  notes: [{ day: '2026-12-16', kind: 'source', source: 'hh' }],
  skills: [
    { skill: 'python', open: 220, share: 0.22, change: 0.04, series: [180, 200, 220], shares: [0.18, 0.20, 0.22] },
    { skill: 'sql', open: 200, share: 0.20, change: 0.01, series: [190, 195, 200], shares: [0.19, 0.195, 0.20] },
    { skill: 'git', open: 150, share: 0.15, change: -0.02, series: [170, 160, 150], shares: [0.17, 0.16, 0.15] },
    { skill: 'docker', open: 120, share: 0.12, change: 0, series: [120, 120, 120], shares: [0.12, 0.12, 0.12] },
    { skill: 'aws', open: 110, share: 0.11, change: 0.01, series: [100, 105, 110], shares: [0.10, 0.105, 0.11] },
    { skill: 'linux', open: 100, share: 0.10, change: 0, series: [100, 100, 100], shares: [0.10, 0.10, 0.10] },
  ],
}

test('renders sparklines with screen-reader summary and switches to multi-skill chart with notes', async () => {
  api.getMarketSkillsHistory.mockResolvedValue(SAMPLE_HISTORY)
  await render(<SkillTrendsCard title="Навыки" skills={SAMPLE_SKILLS} days={30} />, 'ru')
  const st = translations.ru.shell.marketPage.skillTrends

  expect(container.querySelectorAll('table svg polyline').length).toBe(6)
  expect(container.textContent).toContain(st.sparklineSummary(18, 22))
  expect(container.textContent).toContain(st.colDays(30))

  // Switch to Trend mode.
  const trendBtn = [...container.querySelectorAll('button')].find(btn => btn.textContent === st.trend)
  await act(async () => trendBtn.click())
  expect(container.querySelectorAll('svg path').length).toBe(3) // top 3 selected by default
  expect(container.textContent).toContain('hh.kz') // source note marker

  // Select up to 5 skills; 6th becomes disabled.
  const pill = label => [...container.querySelectorAll('.skillPill')].find(btn => btn.textContent === label)
  await act(async () => pill('Docker').click())
  await act(async () => pill('AWS').click())
  expect(container.querySelectorAll('svg path').length).toBe(5)
  expect(pill('Linux').disabled).toBe(true)

  // Colors stay fixed per skill independent of order.
  expect(skillColor('python')).toBe(skillColor('Python'))
  const pathsBefore = [...container.querySelectorAll('svg path')].map(p => p.getAttribute('stroke'))
  await act(async () => pill('Python').click())
  await act(async () => pill('Python').click())
  const pythonPath = [...container.querySelectorAll('svg path')].find(p => p.getAttribute('stroke') === skillColor('python'))
  expect(pythonPath).toBeTruthy()
  expect(pathsBefore).toContain(skillColor('python'))
})

test('tapping a sparkline opens Trend mode focused on that skill', async () => {
  api.getMarketSkillsHistory.mockResolvedValue(SAMPLE_HISTORY)
  await render(<SkillTrendsCard title="Skills" skills={SAMPLE_SKILLS} days={30} />, 'en')
  const sqlSpark = [...container.querySelectorAll('.sparkBtn')].find(btn => btn.getAttribute('aria-label').includes('SQL'))
  await act(async () => sqlSpark.click())
  expect(container.querySelectorAll('svg path').length).toBe(1)
  expect(container.textContent).toContain('SQL: 20%')
})

test('handles empty skill history gracefully in both Now and Trend modes', async () => {
  api.getMarketSkillsHistory.mockResolvedValue({ days: 30, dates: [], totals: [], reconstructed: [], notes: [], skills: [] })
  await render(<SkillTrendsCard title="Навыки" skills={SAMPLE_SKILLS.slice(0, 2)} days={30} />, 'ru')
  const st = translations.ru.shell.marketPage.skillTrends
  expect(container.querySelectorAll('table svg')).toHaveLength(0)

  const trendBtn = [...container.querySelectorAll('button')].find(btn => btn.textContent === st.trend)
  await act(async () => trendBtn.click())
  expect(container.textContent).toContain(st.empty)
})
