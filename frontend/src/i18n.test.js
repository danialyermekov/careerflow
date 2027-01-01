import { translations } from './i18n'
import { marketText as textFor } from './data/marketText'

test('public beta elements and policy content have complete EN/RU/KZ translations', () => {
  for (const lang of ['ru', 'kk']) {
    expect(Object.keys(translations[lang].beta).sort()).toEqual(Object.keys(translations.en.beta).sort())
    for (const key of Object.keys(translations.en.beta)) expect(translations[lang].beta[key]).toBeTruthy()
  }
})

test('public product pages have matching translated keys and roadmap items', () => {
  for (const lang of ['ru', 'kk']) {
    expect(Object.keys(translations[lang].product).sort()).toEqual(Object.keys(translations.en.product).sort())
    expect(Object.keys(translations[lang].product.roadmapItems).sort()).toEqual(Object.keys(translations.en.product.roadmapItems).sort())
    expect(translations[lang].product.howSteps).toHaveLength(4)
    expect(translations[lang].product.mvpChanges).toHaveLength(4)
  }
})

const supportedLanguages = ['en', 'ru', 'kk']

test.each(supportedLanguages)('%s uses the same demand and historical trend labels in controls and explanations', lang => {
  const t = translations[lang]
  expect(t.results.sortOptions.market).toBe(t.review.demandShare)
  expect(t.results.marketShare).toBe(t.review.demandShare)
  expect(t.results.sortOptions.trend).toBe(t.review.historicalTrend)
  expect(t.results.trend).toBe(t.review.historicalTrend)
  expect(t.review.signals).toHaveLength(2)
  expect(t.review.signals[1][0]).toBe(t.review.demandShare)
})

test.each(['en', 'ru', 'kk'])('%s supplies the complete four-step editorial landing and form labels', lang => {
  expect(translations[lang].review.steps).toHaveLength(4)
  for (const profession of supportedProfessions) {
    expect(translations[lang].hero.professionDescriptions[profession]).toBeTruthy()
  }
  for (const key of ['previewTitle', 'previewPending', 'methodology', 'tracksTitle', 'privacyText']) {
    expect(translations[lang].hero[key]).toBeTruthy()
  }
  for (const key of ['addSkill', 'reset', 'selected', 'step']) {
    expect(translations[lang].form[key]).toBeTruthy()
  }
})

test.each(['en', 'ru', 'kk'])('%s translates the demo and the free preview', lang => {
  expect(Object.keys(translations[lang].experience).sort()).toEqual(Object.keys(translations.en.experience).sort())
  expect(translations[lang].experience.steps).toBeUndefined()
  expect(translations[lang].experience.suggestions).toHaveLength(3)
  expect(translations[lang].experience.remaining(2, 3)).toContain('2')
})

const supportedProfessions = [
  'Data Scientist',
  'Data Analyst',
  'Data Engineer',
  'Business Analyst',
  'Machine Learning Engineer',
  'Software Engineer',
  'Cloud Engineer',
  'Backend Developer',
  'Frontend Developer',
  'Full-stack Developer',
  'Mobile Developer',
  'QA Engineer',
  '1C Developer',
  'Security Engineer',
  'System Administrator',
  'IT Support Specialist',
  'Solutions Architect',
  'Product Manager',
  'Project Manager',
  'UI/UX Designer',
]

const roadmapCategories = [
  'programming',
  'libraries',
  'analyst_tools',
  'cloud',
  'databases',
  'webframeworks',
  'other',
  'os',
  'devops',
  'infrastructure',
  'design',
  'testing',
  'security',
  'management',
]

describe('translations', () => {
  test.each(supportedLanguages)('%s has navigation, hero, form, and results dictionaries', lang => {
    expect(translations[lang].nav.steps).toHaveLength(4)
    expect(translations[lang].hero.title).toBeTruthy()
    expect(translations[lang].form.submit).toBeTruthy()
    expect(translations[lang].results.tabs.best).toBeTruthy()
  })

  test.each(supportedLanguages)('%s translates every supported profession', lang => {
    for (const profession of supportedProfessions) {
      expect(translations[lang].professions[profession]).toBeTruthy()
    }
  })

  test.each(supportedLanguages)('%s translates roadmap categories', lang => {
    for (const category of roadmapCategories) {
      expect(translations[lang].categories[category]).toBeTruthy()
    }
  })

  test.each(supportedLanguages)('%s translates chart modes', lang => {
    expect(translations[lang].results.chartModes.bars).toBeTruthy()
    expect(translations[lang].results.chartModes.radar).toBeTruthy()
    expect(translations[lang].results.chartModes.gap).toBeTruthy()
  })
})

test.each(['en', 'ru', 'kk'])('the privacy page has no notes to ourselves in %s', lang => {
  const text = [...translations[lang].beta.privacyText, translations[lang].experience.privacy].join(' ')
  expect(text).not.toMatch(/wider release|billing.tier|расширения релиза|требуют проверки|billing деңгейі|кеңейтілген шығарылым/i)
})

// backend/domain/postings.py: STALE_AFTER is 60 days. Only the profession profiles and demand shares take 30.
test.each(supportedLanguages)('%s names the same period for open vacancies as the backend counts', lang => {
  const shell = { ...translations[lang].shell }
  const found = []
  const visit = value => {
    if (typeof value === 'function') { try { visit(value('X', 'X', 'X')) } catch { /* asks for other arguments */ } }
    else if (typeof value === 'string') { if (/(30|60)[ -](days|дней|күн)/.test(value) && /(postings|Считаем|саналады)/.test(value)) found.push(value) }
    else if (value && typeof value === 'object') Object.values(value).forEach(visit)
  }
  visit(shell)
  expect(found).toHaveLength(7)
  for (const text of found) expect(text).toMatch(/60[ -](days|дней|күн)/)
  expect(translations[lang].results.pdfOpen).not.toMatch(/30/)
})

// The landing lists every profession, also the ones below the 25 vacancies a result asks for.
test('the note over the landing list does not say every profession there has 25 vacancies', () => {
  expect(translations.en.review.tracksNote).toMatch(/track.*result.*only while.*25/)
  expect(translations.ru.review.tracksNote).toMatch(/следим.*подбор.*только пока.*25/)
  expect(translations.kk.review.tracksNote).toMatch(/бақылаймыз.*25.*ғана.*нәтижеде/)
})

describe.each(supportedLanguages)('texts that say what the numbers and lists are (%s)', lang => {
  const t = translations[lang]
  test('the résumé import says that only skills of vacancies are recognised', () => {
    expect(t.form.importReview).toMatch({ en: /Only skills that vacancies ask for/, ru: /только навыки, которые встречаются в вакансиях/, kk: /Тек бос орындарда кездесетін/ }[lang])
  })
  test('the project is not said to be made of the skills of the plan', () => {
    expect(t.plan.projectNote).toMatch({ en: /typical of this profession/, ru: /для этой профессии/, kk: /мамандыққа тән/ }[lang])
  })
  test('every list of sources names hh.ru', () => {
    for (const text of [t.shell.landing.sources, t.shell.marketPage.sourcesNote, textFor(t.shell.marketPage, 'RU').sourcesNote, t.vacancies.sourceNote]) expect(text).toContain('hh.ru')
  })
  test('the filters by missing skills all count what is missing', () => {
    const word = { en: /missing/, ru: /Не хватает/, kk: /жетпейді/ }[lang]
    for (const key of ['allMatched', 'oneAway', 'almost']) expect(t.vacancies[key](4)).toMatch(word)
    expect(t.vacancies.exact(4)).not.toBe(t.vacancies.allMatched(4))
  })
  test('the terms carry the day of their last change', () => {
    expect(t.beta.termsUpdated).toMatch(/2026/)
  })
  test('vacancy and breakdown levels use unified Junior/Middle/Senior/Lead/Intern labels while course levels stay localized', () => {
    expect(t.shell.seniority).toMatchObject({ junior: 'Junior', middle: 'Middle', senior: 'Senior', lead: 'Lead' })
    expect(t.shell.seniority.unknown).toBeTruthy()
    expect(t.shell.seniorityJuniorNote).toBeTruthy()
    expect(t.vacancies.seniority).toMatchObject({ 'Entry-level': 'Junior', 'Mid-level': 'Middle', Senior: 'Senior', Intern: 'Intern' })
    expect(t.shell.juniorsPage.columns.junior).toBe('Junior')
    expect(t.results.courseFilters.levels.Beginner).toBe({ en: 'Beginner', ru: 'Начальный', kk: 'Бастапқы' }[lang])
    expect(t.results.courseFilters.levels.Intermediate).toBe({ en: 'Intermediate', ru: 'Средний', kk: 'Орта' }[lang])
  })
})


test('a lead posting has one name everywhere, as the market counts it', () => {
  for (const lang of ['en', 'ru', 'kk']) {
    expect(translations[lang].vacancies.seniority).toMatchObject({ Manager: 'Lead', Director: 'Lead' })
  }
})
