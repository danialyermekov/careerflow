import { ensureReturn, rememberReturn, safeReturn, takeReturn } from './authReturn'

beforeEach(() => sessionStorage.clear())
afterEach(() => window.history.replaceState({}, '', '/'))

test.each([
  ['/market?country=ru&city=moscow', '/market?country=ru&city=moscow'],
  ['/ru/professions/data-analyst', '/ru/professions/data-analyst'],
  ['/market#login', '/market'],
  ['#applications', '/#applications'],
  ['#results/abc-1', '/#results/abc-1'],
  ['/', '/#account'], ['/ru', '/#account'], ['/kk/', '/#account'], ['#login', '/#account'], ['', '/#account'],
  ['https://evil.example/', '/#account'], ['//evil.example', '/#account'], ['/\\evil.example', '/#account'],
  ['/..//evil.example', '/#account'], ['javascript:alert(1)', '/#account'], ['/auth/callback?code=1', '/#account'],
])('after signing in %s leads to %s', (intended, target) => expect(safeReturn(intended)).toBe(target))

test('the page left for the login form is the page to come back to, once', () => {
  window.history.replaceState({}, '', '/market?profession=Data+Analyst')
  rememberReturn()
  window.history.replaceState({}, '', '/#login')
  rememberReturn()
  ensureReturn()
  expect(takeReturn()).toBe('/market?profession=Data+Analyst')
  expect(takeReturn()).toBe('/#account')
})
