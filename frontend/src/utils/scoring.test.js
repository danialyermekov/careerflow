import { getScoreBreakdown, isLiveScoring, formatMatchScore, formatRawValue, formatMatchPoints, formatNumber, formatDate, formatDateTime } from './scoring'
import { formatDay } from '../components/MarketChart'

test('isLiveScoring identifies live two-factor weights and treats trend or classifier results as legacy', () => {
  expect(isLiveScoring({ scoring_weights: { skill_matcher: 0.85, demand_market_share: 0.15 } })).toBe(true)
  expect(isLiveScoring({ scoring_weights: { skill_matcher: 0.85, demand_trend: null, demand_market_share: 0.15 } })).toBe(true)
  expect(isLiveScoring({ weights: { skill_matcher: 0.85, demand_market_share: 0.15 } })).toBe(true)
  expect(isLiveScoring({ scoring_weights: { skill_matcher: 0.7, demand_trend: 0.2, demand_market_share: 0.1 } })).toBe(false)
  expect(isLiveScoring({ scoring_weights: { classifier: 0.38, skill_matcher: 0.35, demand_trend: 0.2, demand_market_share: 0.07 } })).toBe(false)
  expect(isLiveScoring({})).toBe(false)
})

test.each([[0, '0'], [0.9865577206853644, '0.986558'], [0.29306611424689877, '0.293066'], [1e-10, '1e-10'], [Number.MIN_VALUE, '5e-324']])('raw display keeps six significant digits and nonzero values: %s', (value, expected) => {
  expect(formatRawValue(value)).toBe(expected)
  expect(value === 0 || Number(formatRawValue(value)) !== 0).toBe(true)
})

test('current results show three max-normalized signals that sum to the backend score', () => {
  const results = {
    skill_scores: { A: 0.15, B: 0.3 },
    demand_scores: { A: { trend_score: 0.4, market_share: 0.2 }, B: { trend_score: 0.8, market_share: 0.6 } },
    scoring_weights: { skill_matcher: 0.7, demand_trend: 0.2, demand_market_share: 0.1 },
  }
  const breakdown = getScoreBreakdown(results, 'A')
  expect(breakdown.map(item => item.key)).toEqual(['skill_match', 'trend_score', 'market_share'])
  breakdown.forEach((item, index) => expect(item.value).toBeCloseTo([0.5, 0.5, 1 / 3][index], 12))
  expect(breakdown.reduce((sum, item) => sum + item.contribution, 0)).toBeCloseTo(48.333333)
  expect(getScoreBreakdown(results, 'B').reduce((sum, item) => sum + item.contribution, 0)).toBeCloseTo(100)
})

test('live-vacancy results rank by skill fit and the smoothed market signal, without trend', () => {
  const results = {
    skill_scores: { A: 0.2, B: 0.4 },
    demand_scores: { A: { market_share: 0.25, market_signal: 0.5, vacancies: 25 }, B: { market_share: 0.75, market_signal: 0.866, vacancies: 75 } },
    scoring_weights: { skill_matcher: 0.85, demand_market_share: 0.15 },
  }
  const breakdown = getScoreBreakdown(results, 'A')
  expect(breakdown.map(item => item.key)).toEqual(['skill_match', 'market_share'])
  expect(breakdown[1].raw).toBe(0.5)
  expect(breakdown.reduce((sum, item) => sum + item.contribution, 0)).toBeCloseTo(42.5 + 15 * 0.5 / 0.866)
  expect(getScoreBreakdown(results, 'B').reduce((sum, item) => sum + item.contribution, 0)).toBeCloseTo(100)
})

test('saved results with the removed profile classifier keep its signal so they match their stored score', () => {
  const results = {
    classification_scores: { A: 0.2, B: 0.6 }, skill_scores: { A: 0.15, B: 0.3 },
    demand_scores: { A: { trend_score: 0.4, market_share: 0.2 }, B: { trend_score: 0.8, market_share: 0.6 } },
    scoring_weights: { classifier: 0.38, skill_matcher: 0.35, demand_trend: 0.2, demand_market_share: 0.07 },
  }
  const breakdown = getScoreBreakdown(results, 'A')
  breakdown.forEach((item, index) => expect(item.value).toBeCloseTo([0.25, 0.5, 0.5, 1 / 3][index], 12))
  expect(breakdown.reduce((sum, item) => sum + item.contribution, 0)).toBeCloseTo(39.333333)
  expect(getScoreBreakdown(results, 'B').reduce((sum, item) => sum + item.contribution, 0)).toBeCloseTo(90.5)
  expect(formatMatchScore(0.3933)).toBe('39.3 / 100')
  expect(formatMatchScore(0.9435)).toBe('94.4 / 100')
  expect(getScoreBreakdown({ ...results, skill_scores: { A: 0, B: 0 } }, 'A')[1].value).toBe(0)
  expect(getScoreBreakdown({}, 'A').every(item => item.value === 0 && item.contribution === null)).toBe(true)
  expect(getScoreBreakdown({}, 'A').every(item => !item.available)).toBe(true)
  expect(getScoreBreakdown({ ...results, skill_scores: { A: 0, B: 0 } }, 'A')[1].available).toBe(true)
})

test.each([['en', '94.3'], ['ru', '94,3'], ['kk', '94,3']])('localized score keeps one conversion and raw precision in %s', (lang, expected) => {
  expect(formatMatchPoints(.943, lang)).toBe(expected)
  expect(formatMatchScore(.943, lang)).toBe(`${expected} / 100`)
  expect(formatNumber(3, lang, { minimumFractionDigits: 1 })).toBe(lang === 'en' ? '3.0' : '3,0')
  expect(formatNumber(3645, lang)).toBe(lang === 'en' ? '3,645' : '3\u00A0645')
  expect(formatRawValue(.9865577206853644)).toBe('0.986558')
  expect(formatDate('2026-10-15T12:00:00Z', lang, { timeZone: 'UTC' })).toBe(lang === 'en' ? '15/10/2026' : '15.10.2026')
})

test('deterministic Kazakh months and datetimes avoid raw CLDR tokens', () => {
  expect(formatDay('2026-12-16', 'kk', { day: 'numeric', month: 'short' })).toBe('16 жел.')
  expect(formatDay('2026-12-16', 'kk')).toBe('16 желтоқсан')
  expect(formatDay('2026-01-05', 'kk', { day: 'numeric', month: 'short' })).toBe('5 қаң.')
  expect(formatDateTime('2026-12-16T09:05:00Z', 'kk', { timeZone: 'UTC' })).toBe('16 жел. 2026, 09:05')
  expect(formatDateTime('2026-12-16T09:05:00Z', 'ru', { timeZone: 'UTC' })).toBe('16.12.2026, 09:05')
  expect(formatDateTime('2026-12-16T09:05:00Z', 'en', { timeZone: 'UTC' })).toBe('16/12/2026, 09:05')
})
