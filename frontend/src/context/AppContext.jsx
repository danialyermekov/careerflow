import { createContext, useContext, useState, useEffect, useRef } from 'react'
import { getTranslations, initialLanguage as firstLanguage, LANGS, loadTranslations } from '../locales/load'
import { getLLMSettings, LLM_SETTINGS_EVENT } from '../utils/llmSettings'

const AppContext = createContext()

const safeGet = (key, fallback) => {
  try { return localStorage.getItem(key) || fallback }
  catch { return fallback }
}
const safeSave = (key, val) => {
  try { localStorage.setItem(key, val) } catch {}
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
  const [theme, setTheme] = useState(() => safeGet('theme', 'dark') === 'light' ? 'light' : 'dark')
  const [lang,  setLang]  = useState(() => initialLanguage || firstLanguage())
  const wanted = useRef(lang)

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme)
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#0A0A0B' : '#FAFAFA')
    safeSave('theme', theme)
  }, [theme])

  useEffect(() => {
    document.documentElement.setAttribute('lang', lang)
    safeSave('lang', lang)
  }, [lang])

  const toggleTheme = () => setTheme(t => t === 'dark' ? 'light' : 'dark')
  // The page keeps its language until the other one has loaded.
  const setLanguage = next => {
    if (!LANGS.includes(next)) return
    wanted.current = next
    if (getTranslations(next)) { setLang(next); return }
    loadTranslations(next).then(() => { if (wanted.current === next) setLang(next) }).catch(() => {})
  }
  const toggleLang = () => setLanguage(LANGS[(LANGS.indexOf(lang) + 1) % LANGS.length])

  const t = getTranslations(lang)

  return (
    <AppContext.Provider value={{ theme, toggleTheme, lang, toggleLang, setLanguage, t, llmProvider }}>
      {children}
    </AppContext.Provider>
  )
}

export const useApp = () => useContext(AppContext)
