// Mirrors backend/domain/ranking.py. API values stay untouched; these are display values.
// Results saved before the profile classifier was removed still carry its weight and scores,
// so their breakdown keeps that signal to stay consistent with their stored final score.
// Rankings from live vacancies have no trend weight and rank by `market_signal` (a smoothed share).
export function isLiveScoring(results) {
  const weights = results?.scoring_weights || results?.weights
  if (!weights || typeof weights !== 'object') return false
  const keys = Object.keys(weights).filter(key => weights[key] != null)
  return keys.length === 2 && weights.skill_matcher != null && weights.demand_market_share != null
}

export function getScoreBreakdown(results, profession) {
  const scoringWeights = results?.scoring_weights || results?.weights
  const legacyProfile = scoringWeights?.classifier != null
    ? [['profile_match', 'classifier', results.classification_scores || {}, true]] : []
  const sources = [
    ...legacyProfile,
    ['skill_match', 'skill_matcher', results.skill_scores || {}, false],
    ['trend_score', 'demand_trend', Object.fromEntries(Object.entries(results.demand_scores || {}).map(([name, data]) => [name, data.trend_score])), false],
    ['market_share', 'demand_market_share', Object.fromEntries(Object.entries(results.demand_scores || {}).map(([name, data]) => [name, data.market_signal ?? data.market_share])), false],
  ].filter(([key, weightKey]) => key !== 'trend_score' || scoringWeights?.[weightKey] != null || !scoringWeights)
  return sources.map(([key, weightKey, values, bySum]) => {
    const numbers = Object.values(values)
    const divisor = (bySum ? numbers.reduce((sum, value) => sum + value, 0) : Math.max(0, ...numbers)) || 1
    const raw = values[profession] || 0
    const value = raw / divisor
    const weight = scoringWeights?.[weightKey]
    return { key, raw, divisor, value, weight, available: values[profession] != null, contribution: weight == null ? null : value * weight * 100 }
  })
}

export const KK_MONTHS_SHORT = ['қаң.', 'ақп.', 'нау.', 'сәу.', 'мам.', 'мау.', 'шіл.', 'там.', 'қыр.', 'қаз.', 'қар.', 'жел.']
export const KK_MONTHS_LONG = ['қаңтар', 'ақпан', 'наурыз', 'сәуір', 'мамыр', 'маусым', 'шілде', 'тамыз', 'қыркүйек', 'қазан', 'қараша', 'желтоқсан']

function getDateParts(value, timeZone) {
  const date = value instanceof Date ? value : new Date(value)
  if (Number.isNaN(date.getTime())) return null
  const parts = new Intl.DateTimeFormat('en-GB', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
    ...(timeZone ? { timeZone } : {}),
  }).formatToParts(date)
  const byType = Object.fromEntries(parts.map(p => [p.type, p.value]))
  return {
    day: byType.day,
    month: byType.month,
    year: byType.year,
    hour: byType.hour === '24' ? '00' : byType.hour,
    minute: byType.minute,
  }
}

export const formatNumber = (value, lang = 'en', options = {}) => {
  const num = Number(value)
  if (Number.isNaN(num)) return String(value ?? '')
  const formatted = new Intl.NumberFormat('en-US', { useGrouping: true, ...options }).format(num)
  if (lang !== 'ru' && lang !== 'kk') return formatted
  const [intPart, fracPart] = formatted.split('.')
  const groupedInt = intPart.replace(/,/g, '\u00A0')
  return fracPart != null ? `${groupedInt},${fracPart}` : groupedInt
}

export const formatDate = (value, lang = 'en', options = {}) => {
  const parts = getDateParts(value, options?.timeZone)
  if (!parts) return String(value ?? '')
  return lang === 'en' ? `${parts.day}/${parts.month}/${parts.year}` : `${parts.day}.${parts.month}.${parts.year}`
}

export const formatDateTime = (value, lang = 'en', options = {}) => {
  const parts = getDateParts(value, options?.timeZone)
  if (!parts) return String(value ?? '')
  if (lang === 'kk') {
    const monthLabel = KK_MONTHS_SHORT[Number(parts.month) - 1] || parts.month
    return `${Number(parts.day)} ${monthLabel} ${parts.year}, ${parts.hour}:${parts.minute}`
  }
  if (lang === 'ru') return `${parts.day}.${parts.month}.${parts.year}, ${parts.hour}:${parts.minute}`
  return `${parts.day}/${parts.month}/${parts.year}, ${parts.hour}:${parts.minute}`
}

export const formatMatchPoints = (value, lang = 'en') => formatNumber(Math.round(Number(value || 0) * 1000) / 10, lang, { minimumFractionDigits: 1, maximumFractionDigits: 1 })
export const formatMatchScore = (value, lang = 'en') => `${formatMatchPoints(value, lang)} / 100`
export const formatRawValue = value => Number(value.toPrecision(6)).toString()
