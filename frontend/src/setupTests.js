import { webcrypto } from 'crypto'
import './i18n' // every language, so that a test can render in any
Object.defineProperty(global, 'crypto', { value: webcrypto, configurable: true })
