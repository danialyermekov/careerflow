import { useEffect, useState } from 'react'
import { useApp } from '../context/AppContext'
import { deleteSavedSearch, getSavedSearches, updateSavedSearch } from '../utils/api'
import { marketText, sourceName } from '../data/marketText'
import { cityName } from '../data/cities'
import { skillLabel } from '../data/skillLabels'
import { professionPath } from '../data/professionPages'
import { localizedPath } from '../data/seoLocalized'
import { formatCount } from './MarketChart'
import { ErrorState } from './DataState'
import { SkeletonLines } from './Skeleton'
import own from './SavedSearches.module.css'


export function savedSearchHref(search, lang) {
  const filters = search?.filters || {}
  const russia = filters.country === 'RU'
  const useProfessionRoute = Boolean(filters.profession && !filters.place && !filters.level && !russia)
  const baseRoute = useProfessionRoute ? professionPath(filters.profession) : '/market'
  const path = localizedPath(baseRoute, lang)
  const query = new URLSearchParams()
  if (russia) query.set('country', 'ru')
  if (!useProfessionRoute && filters.profession) query.set('profession', filters.profession)
  for (const key of ['place', 'level', 'city', 'work_format', 'eligibility', 'source', 'skill', 'q', 'exclude', 'sort']) {
    if (filters[key]) query.set(key, String(filters[key]))
  }
  if (filters.has_salary) query.set('has_salary', '1')
  if (filters.fresh_days) query.set('fresh', String(filters.fresh_days))
  if (filters.min_salary) query.set('min_salary', String(filters.min_salary))
  if (search?.id) query.set('search_id', search.id)
  if (search?.last_seen_at) query.set('new_since', search.last_seen_at)
  const qs = query.toString()
  return `${path}${qs ? `?${qs}` : ''}`
}

export function formatSearchFilters(filters, { t, lang }) {
  const mp = marketText(t.shell.marketPage, filters?.country)
  const ef = mp.extraFilters
  const parts = []
  if (filters?.country === 'RU') parts.push(mp.countries.RU)
  if (filters?.profession) parts.push(t.professions[filters.profession] || filters.profession)
  if (filters?.skill) parts.push(skillLabel(filters.skill, lang))
  if (filters?.place && mp.places[filters.place]) parts.push(mp.places[filters.place])
  if (filters?.level && mp.levels[filters.level]) parts.push(mp.levels[filters.level])
  if (filters?.city) parts.push(cityName(filters.city, lang))
  if (filters?.work_format && mp.formats[filters.work_format]) parts.push(mp.formats[filters.work_format])
  if (filters?.eligibility && ef.eligibilityOptions[filters.eligibility]) parts.push(ef.eligibilityOptions[filters.eligibility])
  if (filters?.source) parts.push(sourceName(filters.source, filters.country))
  if (filters?.fresh_days) parts.push(ef.freshDays(Number(filters.fresh_days)))
  if (filters?.min_salary) parts.push(ef.minSalaryChip(formatCount(filters.min_salary, lang)))
  if (filters?.has_salary) parts.push(mp.withSalary)
  if (filters?.q) parts.push(`«${filters.q}»`)
  if (filters?.exclude) {
    for (const w of String(filters.exclude).split(',').map(s => s.trim()).filter(Boolean)) {
      parts.push(ef.excludeChip(w))
    }
  }
  return parts.length ? parts.join(' · ') : mp.savedSearches.defaultNameAll
}

export default function SavedSearches({ telegramLinked = false, telegramAvailable = telegramLinked }) {
  const { t, lang } = useApp()
  const ss = t.shell.marketPage.savedSearches
  const [state, setState] = useState({ status: 'loading', items: [], limit: 10 })
  const [busyId, setBusyId] = useState('')
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let active = true
    setState(previous => ({ ...previous, status: 'loading' }))
    if (typeof getSavedSearches !== 'function') {
      setState({ status: 'done', items: [], limit: 10 })
      return () => { active = false }
    }
    Promise.resolve(getSavedSearches())
      .then(data => {
        if (!active) return
        if (data && Array.isArray(data.items)) {
          setState({ status: 'done', items: data.items, limit: data.limit || 10 })
        } else {
          setState({ status: 'done', items: [], limit: 10 })
        }
      })
      .catch(() => active && setState(prev => ({ ...prev, status: 'error' })))
    return () => { active = false }
  }, [attempt])

  const toggleTelegram = async item => {
    if (!telegramLinked) return
    setBusyId(item.id)
    setError('')
    try {
      const updated = await updateSavedSearch(item.id, { notify_telegram: !item.notify_telegram })
      setState(prev => ({ ...prev, items: prev.items.map(row => (row.id === item.id ? updated : row)) }))
    } catch {
      setError(ss.changeError)
    } finally {
      setBusyId('')
    }
  }

  const remove = async item => {
    if (!window.confirm(ss.deleteConfirm)) return
    setBusyId(item.id)
    setError('')
    try {
      await deleteSavedSearch(item.id)
      setState(prev => ({ ...prev, items: prev.items.filter(row => row.id !== item.id) }))
    } catch {
      setError(ss.changeError)
    } finally {
      setBusyId('')
    }
  }

  return (
    <section className="betaCard" aria-labelledby="account-saved-searches">
      <div className={own.head}>
        <h2 id="account-saved-searches">{ss.accountTitle}</h2>
        {state.status === 'done' && (
          <span className={own.counter}>{ss.limitCounter(state.items.length, state.limit)}</span>
        )}
      </div>

      {state.status === 'loading' && <SkeletonLines lines={2} label={t.beta.loading} />}
      {state.status === 'error' && <ErrorState message={ss.loadError} retryLabel={t.product.retry} onRetry={() => setAttempt(n => n + 1)} />}
      {error && <p className="betaAlert" role="alert">{error}</p>}

      {state.status === 'done' && state.items.length === 0 && (
        <p className={own.hint}>{ss.accountEmpty}</p>
      )}

      {state.status === 'done' && state.items.length > 0 && (
        <>
          <ul className={own.list}>
            {state.items.map(item => (
              <li key={item.id} className={own.item}>
                <div className={own.info}>
                  <div className={own.nameRow}>
                    <span className={own.name}>{item.name}</span>
                    <span className={own.openTag}>{ss.openCount(formatCount(item.open || 0, lang))}</span>
                    {item.new > 0 && <span className={own.newBadge}>{ss.newCount(formatCount(item.new, lang), item.new)}</span>}
                  </div>
                  <p className={own.summary}>{formatSearchFilters(item.filters, { t, lang })}</p>
                </div>
                <div className={own.controls}>
                  {(telegramLinked || telegramAvailable) && <label className={`${own.tgCheck}${!telegramLinked ? ` ${own.tgCheckDisabled}` : ''}`}>
                    <input
                      type="checkbox"
                      checked={Boolean(item.notify_telegram)}
                      disabled={!telegramLinked || busyId === item.id}
                      onChange={() => toggleTelegram(item)}
                    />
                    <span>{ss.telegramToggle}</span>
                  </label>}
                  <a href={savedSearchHref(item, lang)} className={own.openBtn}>{ss.openBtn}</a>
                  <button
                    type="button"
                    className={own.deleteBtn}
                    disabled={busyId === item.id}
                    onClick={() => remove(item)}
                  >
                    {ss.deleteBtn}
                  </button>
                </div>
              </li>
            ))}
          </ul>
          {!telegramLinked && telegramAvailable && <p className={own.hint}>{ss.telegramNeedLink}</p>}
        </>
      )}
    </section>
  )
}
