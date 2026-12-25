// Employers publish one job again under a new id, and the market counts such postings once. This is the same loose
// comparison (backend/domain/postings.py), so a job applied to is recognised in its new posting.
const LOOK_ALIKES = { а: 'a', с: 'c', е: 'e', о: 'o', р: 'p', х: 'x', у: 'y', к: 'k', н: 'h', в: 'b', м: 'm', т: 't' }
const LEGAL_FORMS = new Set(['ао', 'тоо', 'ооо', 'оао', 'зао', 'ип', 'кгу', 'ркп', 'гу', 'llp', 'llc', 'jsc', 'inc', 'ltd', 'limited', 'plc', 'gmbh', 'тм', 'tm'])

const words = text => text.toLowerCase().split(/[^\p{L}\p{N}_+#]+/u).filter(Boolean)
const loose = list => list.join(' ').replace(/[асеорхукнвмт]/g, letter => LOOK_ALIKES[letter])

// Empty without a company: the title alone does not tell two employers apart.
export function jobKey({ company, title } = {}) {
  const name = (company || '').replace(/\([^)]*\)|[«»"“”]/g, ' ').trim().replace(/[.,]\s.*$/, '') // a department after the name
  const employer = loose(words(name).filter(word => !LEGAL_FORMS.has(word)))
  const job = loose(words(title || ''))
  return employer && job ? `${employer}|${job}` : ''
}

// The list is the same object until an application changes: every row on the page asks for its keys.
const keysOf = new WeakMap()
export function hasSameJob(items, job) {
  if (!keysOf.has(items)) keysOf.set(items, new Set(items.map(jobKey)))
  const key = jobKey(job)
  return !!key && keysOf.get(items).has(key)
}
