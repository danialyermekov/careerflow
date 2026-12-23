// One dictionary is about 110 KB of source, so a visitor gets the one for their language, and another only when they
// switch to it.
import { loadChunk } from '../utils/loadChunk'

export const LANGS = ['ru', 'en', 'kk']
const loaders = {
  en: () => import(/* webpackChunkName: "lang-en" */ './en'),
  ru: () => import(/* webpackChunkName: "lang-ru" */ './ru'),
  kk: () => import(/* webpackChunkName: "lang-kk" */ './kk'),
}
const loaded = {}

export const registerTranslations = dictionaries => { Object.assign(loaded, dictionaries) }
export const getTranslations = lang => loaded[lang]
export const loadTranslations = async lang => {
  if (!loaded[lang]) loaded[lang] = (await loadChunk(loaders[lang])).default
  return loaded[lang]
}

export function initialLanguage() {
  // /ru/... and /kk/... are those languages' public pages: the address wins over the saved choice.
  const fromAddress = typeof window !== 'undefined' && window.location.pathname.match(/^\/(ru|kk)(?=\/|$)/)?.[1]
  if (fromAddress) return fromAddress
  let stored = null
  try { stored = localStorage.getItem('lang') } catch {}
  return LANGS.includes(stored) ? stored : 'en'
}
