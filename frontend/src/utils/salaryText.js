import { moneyFormat } from './money'

// The salary a posting states, with its period (locales/*/vacancies.js). Apart from VacancyMatches, which the market page does not need.
export function salaryText(job, lang, t) {
  if (!job.salary_min && !job.salary_max) return null
  const format = value => {
    try {
      return moneyFormat(job.salary_currency || 'USD', lang).format(value)
    } catch { return `${value} ${job.salary_currency || ''}`.trim() }
  }
  const range = job.salary_min && job.salary_max && job.salary_min !== job.salary_max
    ? `${format(job.salary_min)} – ${format(job.salary_max)}` : format(job.salary_min || job.salary_max)
  const period = { annual: t.perYear, year: t.perYear, month: t.perMonth, monthly: t.perMonth, hour: t.perHour, hourly: t.perHour }[job.salary_period] || ''
  const tax = job.salary_gross === true && t.salaryGross ? ` (${t.salaryGross})` : job.salary_gross === false && t.salaryNet ? ` (${t.salaryNet})` : ''
  return `${range}${period}${tax}`
}
