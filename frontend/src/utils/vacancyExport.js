import { cityName } from '../data/cities'
import { skillLabel } from '../components/VacancyMatches'

export const EXPORT_PAGE_SIZE = 50
export const MAX_EXPORT_ROWS = 500
export const UTF8_BOM = '\uFEFF'

const SOURCE_NAMES = { hh: 'hh.kz', freehire: 'freehire.me', himalayas: 'Himalayas', remoteok: 'Remote OK' }

export function escapeCsvCell(value) {
  let str = value == null ? '' : String(value)
  // Titles and companies come from other sites: a spreadsheet would run a cell that starts like a formula.
  if (typeof value === 'string' && /^[=+\-@\t\r]/.test(str)) str = `'${str}`
  if (/[",\r\n]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`
  }
  return str
}

export function escapeMarkdownCell(value) {
  const str = value == null ? '' : String(value)
  return str.replace(/\r?\n/g, ' ').replace(/\|/g, '\\|').trim()
}

export function exportFilename(format, now = new Date()) {
  const day = now.toISOString().slice(0, 10)
  return `careerflow-vacancies-${day}.${format === 'md' ? 'md' : 'csv'}`
}

function buildRow(job, { lang, marketText, professionsMap, skillMatch }) {
  const skills = Array.isArray(job.skills) ? job.skills.map(skillLabel).join(', ') : ''
  const city = job.location_city ? cityName(job.location_city, lang) : ''
  const format = job.work_format ? (marketText?.formats?.[job.work_format] || job.work_format) : ''
  const eligibility = job.eligibility ? (marketText?.eligibility?.[job.eligibility] || job.eligibility) : ''
  const profession = professionsMap?.[job.profession] || job.profession || ''
  const row = [
    job.title || '',
    job.company || '',
    profession,
    city,
    format,
    eligibility,
    job.salary_min ?? '',
    job.salary_max ?? '',
    job.salary_currency || '',
    job.salary_period || '',
    SOURCE_NAMES[job.source] || job.source || '',
    job.published_at ? String(job.published_at).slice(0, 10) : '',
    job.url || '',
    skills,
  ]
  if (skillMatch) {
    const matchedCount = Array.isArray(job.matched_skills) ? job.matched_skills.length : ''
    const missingCount = Array.isArray(job.missing_skills) ? job.missing_skills.length : ''
    row.push(matchedCount, missingCount)
  }
  return row
}

export function exportColumns(labels, skillMatch = false) {
  const cols = [
    labels.title,
    labels.company,
    labels.profession,
    labels.city,
    labels.format,
    labels.eligibility,
    labels.salaryMin,
    labels.salaryMax,
    labels.currency,
    labels.period,
    labels.source,
    labels.date,
    labels.url,
    labels.skills,
  ]
  if (skillMatch) {
    cols.push(labels.matchedCount, labels.missingCount)
  }
  return cols
}

export function serializeVacanciesCsv(items, options) {
  const headers = exportColumns(options.labels, options.skillMatch)
  const lines = [
    headers.map(escapeCsvCell).join(','),
    ...items.slice(0, MAX_EXPORT_ROWS).map(job => buildRow(job, options).map(escapeCsvCell).join(',')),
  ]
  return `${UTF8_BOM}${lines.join('\r\n')}\r\n`
}

export function serializeVacanciesMarkdown(items, options) {
  const headers = exportColumns(options.labels, options.skillMatch)
  const headerLine = `| ${headers.map(escapeMarkdownCell).join(' | ')} |`
  const sepLine = `| ${headers.map(() => '---').join(' | ')} |`
  const rows = items.slice(0, MAX_EXPORT_ROWS).map(job => `| ${buildRow(job, options).map(escapeMarkdownCell).join(' | ')} |`)
  return `${[headerLine, sepLine, ...rows].join('\n')}\n`
}

export async function fetchVacanciesForExport(fetchPage, { filterItem = null, maxRows = MAX_EXPORT_ROWS } = {}) {
  const collected = []
  let offset = 0
  let total = Infinity
  const cap = Math.min(maxRows, MAX_EXPORT_ROWS)

  while (collected.length < cap && offset < total) {
    const data = await fetchPage(offset, EXPORT_PAGE_SIZE)
    const batch = Array.isArray(data?.items) ? data.items : []
    total = Number.isFinite(data?.total) ? data.total : offset + batch.length
    if (!batch.length) break
    for (const item of batch) {
      if (filterItem && !filterItem(item)) continue
      collected.push(item)
      if (collected.length >= cap) break
    }
    offset += batch.length
    if (batch.length < EXPORT_PAGE_SIZE) break
  }
  return collected
}

export function triggerFileDownload(content, filename, mimeType) {
  const blob = new Blob([content], { type: mimeType })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
