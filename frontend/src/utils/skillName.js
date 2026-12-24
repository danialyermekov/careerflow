import { skillLabel } from '../components/VacancyMatches'

export const cap = s => (s ? skillLabel(String(s)) : s)
