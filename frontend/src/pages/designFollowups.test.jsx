import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import { translations } from '../i18n'
import * as api from '../utils/api'
import { salaryText } from '../utils/salaryText'
import MarketVacancyList from '../components/MarketVacancyList'
import BestMatchPanel from './results/BestMatchPanel'
import { stepMeta } from './results/LearningRoadmapPanel'

vi.mock('../utils/api')

describe('design report follow-ups', () => {
  beforeEach(() => {
    global.IS_REACT_ACT_ENVIRONMENT = true
    localStorage.clear()
    localStorage.setItem('lang', 'en')
  })

  afterEach(() => {
    vi.clearAllMocks()
  })

  test('stepMeta shows cumulative ready_after counts for first and later steps', () => {
    const t = translations.en
    expect(stepMeta({ gain: 3, ready_after: 19, hours: 10, hours_estimated: true }, null, t, { first: true }))
      .toContain(t.plan.readyAfterFirst(19))
    expect(stepMeta({ gain: 6, ready_after: 25, hours: 5, hours_estimated: true }, null, t, { first: false }))
      .toContain(t.plan.readyAfterLater(25))
    expect(stepMeta({ gain: 2, hours: 4 }, null, t, { first: true }))
      .toContain(t.plan.gain(2))
  })

  test('salaryText appends gross/net labels only when salary_gross is boolean', () => {
    const t = translations.ru.vacancies
    const base = { salary_min: 500000, salary_max: 700000, salary_currency: 'KZT', salary_period: 'month' }
    expect(salaryText({ ...base, salary_gross: true }, 'ru', t)).toContain('(до вычета)')
    expect(salaryText({ ...base, salary_gross: false }, 'ru', t)).toContain('(на руки)')
    expect(salaryText({ ...base, salary_gross: null }, 'ru', t)).not.toMatch(/до вычета|на руки/)
    expect(salaryText(base, 'ru', t)).not.toMatch(/до вычета|на руки/)
  })

  test('BestMatchPanel uses native dialog, moves focus inside on open, and restores it on close', async () => {
    api.getMarketSalaries.mockResolvedValue({ groups: [] })
    const container = document.createElement('div')
    document.body.appendChild(container)
    const root = createRoot(container)
    const prof = {
      name: 'Data Analyst',
      final_score: 0.85,
      vacancy_count: 10,
      skillCoverage: { known: ['sql'], missing: ['python'], total: 2 },
    }
    await act(async () => root.render(
      <AppProvider>
        <BestMatchPanel profession={prof} rank={1} total={2} isTop name="Data Analyst" t={translations.en}
          scoring={<p>Breakdown</p>} matches={{ status: 'done', data: { ready: [{ missing_skills: [] }], market: { skills: [] } } }}
          market={{ status: 'done', data: { series: [], snapshot: { open: 10 } } }}
          missingSkills={[{ skill: 'python' }]} alternatives={[]} ranks={{ 'Data Analyst': 1 }}
          profLabel={x => x} onSelect={() => {}} onRoadmap={() => {}} onCompare={() => {}} onVacancies={() => {}} />
      </AppProvider>,
    ))
    const trigger = container.querySelector('.formulaTrigger')
    await act(async () => { trigger.focus(); trigger.click() })
    const dialog = container.querySelector('dialog[aria-labelledby="formula-dialog-title"]')
    expect(dialog).not.toBeNull()
    expect(dialog.textContent).toContain(translations.en.shell.scoring.salaryMixNote)
    expect(document.activeElement).toBe(dialog.querySelector('.formulaClose'))
    await act(async () => { dialog.querySelector('.formulaClose').click() })
    expect(container.querySelector('dialog')).toBeNull()
    expect(document.activeElement).toBe(trigger)
    act(() => root.unmount())
    container.remove()
  })

  test('MarketVacancyList shows seniority tag when known and hides unknown values', async () => {
    api.getMarketVacancies.mockResolvedValue({
      total: 2,
      cities: [],
      items: [
        { url: 'https://hh.kz/vacancy/1', title: 'Senior Analyst', company: 'Acme', source: 'hh', seniority: 'Senior', location_country: 'KZ', skills: ['sql'] },
        { url: 'https://hh.kz/vacancy/2', title: 'Analyst', company: 'Beta', source: 'hh', seniority: 'unknown', location_country: 'KZ', skills: ['sql'] },
      ],
    })
    const container = document.createElement('div')
    document.body.appendChild(container)
    const root = createRoot(container)
    await act(async () => root.render(<AppProvider><MarketVacancyList country="KZ" /></AppProvider>))
    const rows = [...container.querySelectorAll('ul.jobs > li')]
    expect(rows).toHaveLength(2)
    expect(rows[0].querySelector('.jobTags').textContent).toContain(translations.en.vacancies.seniority.Senior)
    expect(rows[1].querySelector('.jobTags').textContent).not.toMatch(/unknown|Senior|Mid|Entry/i)
    act(() => root.unmount())
    container.remove()
  })

  test('BestMatchPanel breakdown shows unified level labels and explains how Junior differs from Market', async () => {
    api.getMarketSalaries.mockResolvedValue({ groups: [] })
    localStorage.setItem('lang', 'ru')
    const container = document.createElement('div')
    document.body.appendChild(container)
    const root = createRoot(container)
    const prof = {
      name: 'Data Analyst',
      final_score: 0.85,
      vacancy_count: 10,
      skillCoverage: { known: ['sql'], missing: ['python'], total: 2 },
    }
    await act(async () => root.render(
      <AppProvider>
        <BestMatchPanel profession={prof} rank={1} total={2} isTop name="Аналитик данных" t={translations.ru}
          scoring={<p>Breakdown</p>}
          matches={{
            status: 'done',
            data: {
              total: 10,
              ready: [{ missing_skills: [] }],
              market: { skills: [] },
              breakdown: { seniority: { junior: 2, middle: 3, senior: 2, lead: 1, unknown: 2 }, place: { country: 8, remote: 2 }, sources: { hh: 10 } },
            },
          }}
          market={{ status: 'done', data: { series: [], snapshot: { open: 10 } } }}
          missingSkills={[{ skill: 'python' }]} alternatives={[]} ranks={{ 'Data Analyst': 1 }}
          profLabel={x => x} onSelect={() => {}} onRoadmap={() => {}} onCompare={() => {}} onVacancies={() => {}} />
      </AppProvider>,
    ))
    const text = container.textContent
    expect(text).toContain('Junior')
    expect(text).toContain('Middle')
    expect(text).toContain('Senior')
    expect(text).toContain('Lead')
    expect(text).toContain('Не указан')
    expect(text).toContain(translations.ru.shell.seniorityJuniorNote)
    expect(text).not.toMatch(/Начальный|Средний|Старший|Ведущий/)
    act(() => root.unmount())
    container.remove()
  })

  test('BestMatchPanel Bold layout leads with matching vacancies, median pay note, and places chart last', async () => {
    api.getMarketSalaries.mockResolvedValue({ groups: [{ currency: 'KZT', median: 800000, count: 7 }] })
    localStorage.setItem('lang', 'ru')
    const container = document.createElement('div')
    document.body.appendChild(container)
    const root = createRoot(container)
    const prof = {
      name: 'Data Analyst',
      final_score: 0.85,
      vacancy_count: 66,
      skillCoverage: { known: ['sql', 'python'], missing: ['stats'], total: 3 },
    }
    await act(async () => root.render(
      <AppProvider>
        <BestMatchPanel profession={prof} rank={1} total={18} isTop name="Аналитик данных" t={translations.ru}
          scoring={<p>Breakdown</p>}
          vacancies={<section data-testid="vacancies-slot">Вакансии под ваши навыки</section>}
          matches={{
            status: 'done',
            data: {
              total: 66,
              ready: [{ missing_skills: [] }, { missing_skills: ['stats'] }, { missing_skills: ['stats'] }],
              market: { sample: 66, reliable: true, skills: [{ skill: 'sql', share: 0.7, known: true, unlocks: 0 }] },
              breakdown: { seniority: { junior: 3, middle: 22 }, place: { country: 36, remote: 30 }, sources: { hh: 33 } },
            },
          }}
          market={{ status: 'done', data: { series: [], snapshot: { open: 66 } } }}
          missingSkills={[{ skill: 'stats' }]} alternatives={[]} ranks={{ 'Data Analyst': 1 }}
          profLabel={x => x} onSelect={() => {}} onRoadmap={() => {}} onCompare={() => {}} onVacancies={() => {}} />
      </AppProvider>,
    ))
    const head = container.querySelector('.head').textContent
    expect(head).toContain('Аналитик данных: по навыкам подходят 3 вакансии')
    expect(head).toContain('В 1 у вас есть все навыки, в 2 не хватает одного')
    expect(head).toContain('800')
    expect(head).toContain('7')
    expect(head).not.toContain('можно откликнуться')
    const allText = container.textContent
    expect(allText.indexOf('Вакансии под ваши навыки')).toBeLessThan(allText.indexOf('Ваши навыки: 2 из 3 ключевых'))
    expect(allText.indexOf('Ваши навыки: 2 из 3 ключевых')).toBeLessThan(allText.indexOf('Открытые вакансии: 66'))
    act(() => root.unmount())
    container.remove()
  })

  test('Hero Neat layout shows KZ snapshot matching MarketPage and live vacancy/salary numbers for professions', async () => {
    const { default: Hero } = await import('./Hero')
    api.getMarket.mockResolvedValue({
      snapshot: { open: 1805, country: 737, remote: 1068 },
      updated: '2026-12-30',
      counted_since: '2026-12-16',
      compared_from: '2026-12-26',
      series: [{ day: '2026-12-30', open: 1805, new: 10, reconstructed: false }],
      notes: [],
      everywhere: [{ day: '2026-12-30', kazakhstan: 735, russia: 10900, remote: 2968 }],
      professions: [
        { profession: 'Data Analyst', open: 66 },
        { profession: 'Backend Developer', open: 109 },
      ],
    })
    api.getMarketSalariesOverview.mockResolvedValue({
      currency: 'KZT',
      levels: {},
      professions: [
        { profession: 'Backend Developer', salary: { median: 700000, count: 12 } },
        { profession: 'Data Analyst', salary: { median: 800000, count: 4 } },
      ],
    })
    api.getVacancyMatches.mockResolvedValue({ total: 66, ready: [], market: { skills: [] } })
    localStorage.setItem('lang', 'ru')
    const container = document.createElement('div')
    document.body.appendChild(container)
    const root = createRoot(container)
    await act(async () => root.render(<AppProvider><Hero onStart={() => {}} onDemo={() => {}} /></AppProvider>))
    const marketSection = container.querySelector('#market').textContent
    expect(marketSection).toContain('1')
    expect(marketSection).toContain('805')
    expect(marketSection).toContain('737')
    expect(marketSection).toContain('10')
    const tracksSection = container.querySelector('#career-tracks')
    expect(tracksSection.querySelectorAll('article')).toHaveLength(20)
    const rows = [...tracksSection.querySelectorAll('article')].map(el => el.textContent)
    expect(rows[0]).toContain('109')
    expect(rows[0]).toContain('700')
    expect(rows[1]).toContain('66')
    expect(rows[1]).not.toContain('800')
    act(() => root.unmount())
    container.remove()
  })

  test('MarketPage keeps small profession deltas neutral and colors notable changes (>=5 vacancies and >=5%)', async () => {
    const { default: MarketPage } = await import('./MarketPage')
    api.getMarket.mockResolvedValue({
      days: 14,
      updated: '2026-12-30',
      counted_since: '2026-12-16',
      compared_from: '2026-12-26',
      skills_compared_from: '2026-12-26',
      snapshot: { open: 1805, country: 737, remote: 1068 },
      series: Array.from({ length: 6 }, (_, i) => ({ day: `2026-12-${25 + i}`, open: 1810 - i, new: 5, reconstructed: false })),
      notes: [],
      professions: [
        { profession: 'Security Engineer', open: 160, series: [161, 161, 161, 161, 161, 160] },
        { profession: 'Backend Developer', open: 109, series: [125, 125, 120, 115, 112, 109] },
        { profession: 'Data Analyst', open: 66, series: [58, 58, 60, 62, 64, 66] },
      ],
      skills: [],
    })
    api.getMarketVacancies.mockResolvedValue({ total: 0, cities: [], items: [] })
    api.getMarketCompanies.mockResolvedValue({ items: [] })
    localStorage.setItem('lang', 'ru')
    const container = document.createElement('div')
    document.body.appendChild(container)
    const root = createRoot(container)
    await act(async () => root.render(<AppProvider><MarketPage /></AppProvider>))
    const deltas = [...container.querySelectorAll('#market-professions + table tbody td[data-change]')].map(td => td.getAttribute('data-change'))
    expect(deltas).toEqual(['0', '-1', '1'])
    act(() => root.unmount())
    container.remove()
  })
})




