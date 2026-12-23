import { formatCount } from '../components/MarketChart'

export function money(value, currency, lang) {
  try {
    return new Intl.NumberFormat(lang === 'kk' ? 'kk-KZ' : lang, { style: 'currency', currency, maximumFractionDigits: 0 }).format(value)
  } catch { return `${formatCount(value, lang)} ${currency}` }
}
