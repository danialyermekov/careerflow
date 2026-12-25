import { useApp } from '../context/AppContext'
import { skillLabel } from '../data/skillLabels'
import { skillPath } from '../data/skillPages'

// A skill by its usual spelling, leading to its page in the same market when it has one.
export default function SkillName({ skill, country = 'KZ', className }) {
  const { lang, link } = useApp()
  const path = skillPath(skill)
  return path ? <a className={className} href={link(`${path}${country === 'RU' ? '?country=ru' : ''}`)}>{skillLabel(skill, lang)}</a> : skillLabel(skill, lang)
}
