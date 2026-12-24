// Every language at once, for the tests and the build-time rendering (scripts/prerender.mjs). The running site loads
// only the visitor's language: locales/load.js. The texts are in locales/<language>/.
import en from './locales/en'
import ru from './locales/ru'
import kk from './locales/kk'
import { registerTranslations } from './locales/load'

export const translations = { en, ru, kk }
registerTranslations(translations)
