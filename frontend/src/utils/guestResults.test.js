import { forgetGuestProfile, readGuestProfile, rememberGuestProfile, rememberGuestProgress } from './guestResults'

beforeEach(() => {
  sessionStorage.clear()
})

test('stores and updates guest doneSkills alongside profile in sessionStorage', () => {
  const profile = { skills: ['Python', 'SQL'], lang: 'en' }
  rememberGuestProfile('sess-1', profile, true)
  expect(readGuestProfile('sess-1')).toEqual({ profile, demo: true })

  const progress = {
    doneSkills: ['analyst_tools::powerbi'],
    categoryOrder: ['analyst_tools'],
    skillOrders: { analyst_tools: ['powerbi'] },
    selectedProfession: 'Data Analyst',
  }
  rememberGuestProgress('sess-1', progress)
  expect(readGuestProfile('sess-1')).toEqual({ profile, demo: true, progress })

  // Migrating to a newly calculated session after server restart preserves progress.
  const saved = readGuestProfile('sess-1')
  forgetGuestProfile('sess-1')
  rememberGuestProfile('sess-2', saved.profile, saved.demo, saved.progress)
  expect(readGuestProfile('sess-1')).toBeNull()
  expect(readGuestProfile('sess-2')).toEqual({ profile, demo: true, progress })
})
