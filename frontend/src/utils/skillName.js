import { skillLabel } from '../data/skillLabels'

export const cap = (s, lang) => (s ? skillLabel(String(s), lang) : s)
