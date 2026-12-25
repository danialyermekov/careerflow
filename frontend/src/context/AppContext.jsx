import { createContext, useContext, useState, useEffect, useRef } from 'react'
import { getTranslations, initialLanguage as firstLanguage, LANGS, loadTranslations } from '../locales/load'
import { pageLink } from '../data/seoLocalized'
import { getLLMSettings, LLM_SETTINGS_EVENT } from '../utils/llmSettings'

const AppContext = createContext()

const safeGet = (key, fallback) => {
  try { return localStorage.getItem(key) || fallback }
  catch { return fallback }
}
const safeSave = (key, val) => {
  try { localStorage.setItem(key, val) } catch {}
}

// The saved choice, then the system's. public/index.html decides the same way before the first paint.
const firstTheme = () => {
  const saved = safeGet('theme', '')
  if (saved === 'light' || saved === 'dark') return saved
  return typeof window !== 'undefined' && window.matchMedia?.('(prefers-color-scheme: light)')?.matches ? 'light' : 'dark'
}

export function AppProvider({ children, initialLanguage }) {
  // Only public metadata enters React context; the secret stays in module memory.
  const [llmProvider, setLLMProvider] = useState(() => getLLMSettings()?.provider || null)
  useEffect(() => {
    const refresh = () => setLLMProvider(getLLMSettings()?.provider || null)
    window.addEventListener(LLM_SETTINGS_EVENT, refresh)
    return () => {
      window.removeEventListener(LLM_SETTINGS_EVENT, refresh)
    }
  }, [])
  const [theme, setTheme] = useState(firstTheme)
  const [lang,  setLang]  = useState(() => initialLanguage || firstLanguage())
  const wanted = useRef(lang)

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme)
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#0A0A0B' : '#FAFAFA')
  }, [theme])

  useEffect(() => {
    document.documentElement.setAttribute('lang', lang)
    safeSave('lang', lang)
  }, [lang])

  // Only a choice is saved: until there is one, every visit starts with the system's theme.
  const toggleTheme = () => {
    const next = theme === 'dark' ? 'light' : 'dark'
    safeSave('theme', next)
    setTheme(next)
  }
  // The page keeps its language until the other one has loaded.
  const setLanguage = next => {
    if (!LANGS.includes(next)) return
    wanted.current = next
    if (getTranslations(next)) { setLang(next); return }
    loadTranslations(next).then(() => { if (wanted.current === next) setLang(next) }).catch(() => {})
  }
  const toggleLang = () => setLanguage(LANGS[(LANGS.indexOf(lang) + 1) % LANGS.length])

  const t = getTranslations(lang)
  // Links between pages keep the language in the address; without it the English page is shown until the app starts.
  const link = route => pageLink(route, lang)

  return (
    <AppContext.Provider value={{ theme, toggleTheme, lang, toggleLang, setLanguage, t, link, llmProvider }}>
      {children}
    </AppContext.Provider>
  )
}

export const useApp = () => useContext(AppContext)
