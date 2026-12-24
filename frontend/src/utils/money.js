import { formatNumber } from './scoring'

const formatCount = (value, lang) => formatNumber(value, lang, { maximumFractionDigits: 0 })

// Browsers write Kazakh sums the English way (₸ 700,000); the rest of the site has 700 000 ₸, as Russian does.
export const moneyFormat = (currency, lang) => new Intl.NumberFormat(lang === 'kk' ? 'ru' : lang, { style: 'currency', currency, currencyDisplay: 'narrowSymbol', maximumFractionDigits: 0 })

export function money(value, currency, lang) {
  try { return moneyFormat(currency, lang).format(value) } catch { return `${formatCount(value, lang)} ${currency}` }
}

// The sign once, where the language puts it: 500 000–₸ is not a sum.
export const moneyRange = (from, to, currency, lang) =>
  lang === 'en' ? `${money(from, currency, lang)}–${money(to, currency, lang)}` : `${formatCount(from, lang)}–${money(to, currency, lang)}`
