// The market page's wording for a country: Kazakhstan's as written in locales/*/shell.js, Russia's with its `russia` overrides.
export const MARKET_COUNTRIES = ['KZ', 'RU']

export function marketText(text, country) {
  if (country !== 'RU' || !text.russia) return text
  const ru = text.russia
  return {
    ...text, ...ru,
    places: { ...text.places, ...ru.places },
    eligibility: { ...text.eligibility, ...ru.eligibility },
    extraFilters: { ...text.extraFilters, ...ru.extraFilters },
  }
}

// The market in the address (?country=ru); Kazakhstan's when absent or unknown.
export function initialCountry() {
  if (typeof window === 'undefined') return 'KZ'
  const value = (new URLSearchParams(window.location.search).get('country') || '').toUpperCase()
  return MARKET_COUNTRIES.includes(value) ? value : 'KZ'
}

// Request parameters for a market: nothing for Kazakhstan, so the API's default (and older servers) keep working.
export const countryParam = country => (country && country !== 'KZ' ? { country } : {})

// The site a posting links to: hh.ru or hh.kz for hh, the source's own name otherwise.
export function sourceSite(job, names) {
  if (job?.source === 'hh' && /^https?:\/\/(?:[\w-]+\.)?hh\.ru\//.test(job.url || '')) return 'hh.ru'
  return names[job?.source] || job?.source || ''
}
