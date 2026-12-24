import { useEffect, useState } from 'react'

export const VACANCIES_ID = 'market-vacancies' // the heading of the list of vacancies, on every page that has one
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

// The results' wording for a market: locales/*/vacancies.js with its `russia` overrides, and the places of locales/*/shell.js.
export function vacanciesText(text, country) {
  return country === 'RU' && text.russia ? { ...text, ...text.russia, filters: { ...text.filters, country: text.russia.country } } : text
}
export const placeLabels = (shell, country) => ({ ...shell.place, ...(country === 'RU' ? shell.marketPage?.russia?.places : null) })

export const SOURCE_NAMES = { hh: 'hh.kz', freehire: 'freehire.me', himalayas: 'Himalayas', remoteok: 'Remote OK' }
// A source as a market knows it: hh is hh.ru in Russia.
export const sourceName = (source, country) => source === 'hh' && country === 'RU' ? 'hh.ru' : SOURCE_NAMES[source] || source

// Puts the market into the address. The filters that mean something else in the other market go: its cities, who may
// apply, and a salary in its currency.
// `company`: the one clicked in this market's list; the other market starts without it. Typed words stay.
export function setCountryInAddress(country, company) {
  const query = new URLSearchParams(window.location.search)
  if (company && query.get('q') === company) query.delete('q')
  if (country === 'RU') query.set('country', 'ru')
  else query.delete('country')
  for (const name of ['city', 'eligibility', 'min_salary']) query.delete(name)
  const search = query.toString()
  window.history.replaceState(window.history.state, '', `${window.location.pathname}${search ? `?${search}` : ''}${window.location.hash}`)
  window.dispatchEvent(new Event(COUNTRY_EVENT))
}
export const COUNTRY_EVENT = 'careerflow-country' // the page's title names the market (App.jsx)

// The market in the address (?country=ru); Kazakhstan's when absent or unknown.
export function initialCountry() {
  if (typeof window === 'undefined') return 'KZ'
  const value = (new URLSearchParams(window.location.search).get('country') || '').toUpperCase()
  return MARKET_COUNTRIES.includes(value) ? value : 'KZ'
}

// The market of the page around: the menu and the footer lead to the same one.
export function useAddressCountry() {
  const [country, setCountry] = useState(initialCountry)
  useEffect(() => {
    const update = () => setCountry(initialCountry())
    window.addEventListener(COUNTRY_EVENT, update)
    window.addEventListener('popstate', update)
    return () => { window.removeEventListener(COUNTRY_EVENT, update); window.removeEventListener('popstate', update) }
  }, [])
  return route => (country === 'RU' ? `${route}?country=ru` : route)
}

// The profile form, opened from a page that shows Russia's market, starts with it.
export const profileRoute = country => (country === 'RU' ? '/?country=ru#profile' : '/#profile')

// Request parameters for a market: nothing for Kazakhstan, so the API's default (and older servers) keep working.
export const countryParam = country => (country && country !== 'KZ' ? { country } : {})

// The site a posting links to: hh.ru or hh.kz for hh, the source's own name otherwise.
export function sourceSite(job, names) {
  if (job?.source === 'hh' && /^https?:\/\/(?:[\w-]+\.)?hh\.ru\//.test(job.url || '')) return 'hh.ru'
  return names[job?.source] || job?.source || ''
}
