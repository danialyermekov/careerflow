import { useApp } from '../context/AppContext'
import { formatCount } from './MarketChart'
import { skillLabel } from '../data/skillLabels'
import { LANGUAGE_NAMES, LANGUAGE_PROFESSIONS, professionPath, professionSlug } from '../data/professionPages'
import { useMarketProfessions } from '../utils/useMarketData'
import { relatedProfessions } from '../utils/relatedProfessions'
import page from '../pages/MarketPage.module.css'
import styles from './RelatedProfessions.module.css'

// Where else the skills of this profession are asked for, and what is missing for it. Nothing when no profession is close.
export default function RelatedProfessions({ profession, country, withCountry }) {
  const { t, lang, link } = useApp()
  const text = t.shell.professionPage.related
  const compare = t.shell.professionPage.compare.checkbox
  const overview = useMarketProfessions(country)
  if (overview.status !== 'done') return null
  // A language is a part of two professions: that they are alike says nothing.
  const skip = LANGUAGE_NAMES.includes(profession) ? LANGUAGE_PROFESSIONS : []
  const rows = overview.data.items
  const found = relatedProfessions([...rows, ...(overview.data.languages || []).filter(row => row.profession === profession)], profession, { skip })
  if (!found.length) return null
  const names = skills => skills.map(skill => skillLabel(skill, lang)).join(', ')
  return <section className={page.card} aria-labelledby="profession-related">
    <h2 id="profession-related">{text.title}</h2>
    <p className={page.muted}>{text.note}</p>
    <ul className={styles.list}>{found.map(row => <li key={row.profession}>
      <h3><a href={withCountry(link(professionPath(row.profession)))}>{t.professions[row.profession] || row.profession}</a>
        <span>{t.shell.vacanciesCount(row.open, formatCount(row.open, lang))}</span>
        <a className={styles.compare} href={withCountry(`${link('/professions/compare')}?p=${professionSlug(profession)},${professionSlug(row.profession)}`)} aria-label={`${compare}: ${t.professions[row.profession] || row.profession}`}>{compare}</a></h3>
      <dl>
        <div><dt>{text.shared(row.shared.length, row.shared.length + row.toLearn.length)}</dt><dd>{names(row.shared)}</dd></div>
        {row.toLearn.length > 0 && <div><dt>{text.toLearn}</dt><dd>{names(row.toLearn)}</dd></div>}
      </dl>
    </li>)}</ul>
  </section>
}
