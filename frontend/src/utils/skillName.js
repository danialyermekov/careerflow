import { skillLabel } from '../data/skillLabels'

export const cap = s => (s ? skillLabel(String(s)) : s)
