import { relatedProfessions } from './relatedProfessions'

const row = (profession, skills, open = 10) => ({ profession, skills, open })
const rows = [
  row('Support', ['linux', 'windows', 'networking', 'sql']),
  row('Admin', ['linux', 'networking', 'windows', 'vmware']),
  row('Security', ['siem', 'linux', 'networking', 'windows']),
  row('Designer', ['figma', 'linux']),
  row('Tester', ['sql', 'linux', 'jira']),
]

test('the closest professions come first, with what is in common and what to learn', () => {
  expect(relatedProfessions(rows, 'Support').map(({ profession, shared, toLearn }) => [profession, shared, toLearn])).toEqual([
    ['Admin', ['linux', 'networking', 'windows'], ['vmware']], ['Security', ['linux', 'networking', 'windows'], ['siem']]])
  expect(relatedProfessions(rows, 'Support', { skip: ['Admin'], limit: 1 })[0].profession).toBe('Security')
})

test('nothing is close to a profession with skills of its own, or without any', () => {
  expect(relatedProfessions(rows, 'Designer')).toEqual([])
  expect(relatedProfessions(rows, 'Unknown')).toEqual([])
})
