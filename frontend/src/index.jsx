import React from 'react'
import ReactDOM from 'react-dom/client'
import App, { firstPage } from './App'
import { initialLanguage, loadTranslations } from './locales/load'
import { preloadPage } from './pages'

const render = () => ReactDOM.createRoot(document.getElementById('root')).render(<React.StrictMode><App /></React.StrictMode>)

// The page built in advance stays on the screen until the same page can replace it. Without its language there is
// nothing to replace it with; a page that failed to load shows its own error.
const language = loadTranslations(initialLanguage())
const page = preloadPage(firstPage()).catch(() => {})
language.then(() => page).then(render)
