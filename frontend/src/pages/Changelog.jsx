import { useApp } from '../context/AppContext'
import { productUpdates } from '../data/productUpdates'
import { KK_MONTHS_LONG } from '../utils/scoring'

// Browsers have no Kazakh month names: Chrome writes "2026 M12 24".
export function releaseDay(day, lang) {
  if (lang === 'kk') {
    const [year, month, date] = day.split('-').map(Number)
    return `${year} жылғы ${date} ${KK_MONTHS_LONG[month - 1]}`
  }
  return new Date(`${day}T12:00:00Z`).toLocaleDateString(lang, { year: 'numeric', month: 'long', day: 'numeric', timeZone: 'UTC' })
}

export default function Changelog() {
  const { t, lang } = useApp()
  const text = t.product
  return <main id="main" className="betaPage productPage maintenancePage readingPage"><header className="publicHeading"><div><h1>{text.changelog}</h1><p>{text.changelogSubtitle}</p></div></header>
    <p className="publicNote">{text.releaseNote}</p>
    <ol className="releaseTimeline">{productUpdates.map(update => <li key={update.commit}>
      <p className="releaseDate">{text[update.dateLabel]}: <time dateTime={update.date}>{releaseDay(update.date, lang)}</time></p>
      <h2>{text[update.title]}</h2><ul>{text[update.changes].map(change => <li key={change}>{change}</li>)}</ul>
      <a href={`https://github.com/danialyermekov/careerflow/commit/${update.commit}`} target="_blank" rel="noopener noreferrer">{text.sourceCommit}</a>
    </li>)}</ol>
  </main>
}
