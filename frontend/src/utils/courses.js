// Courses of the learning plan: languages, prices, filters and links to the provider.

const detectCourseLanguage = course => {
  if (course?.language) return course.language
  const text = `${course?.title || ''} ${course?.description || ''}`
  if (/[ӘәҒғҚқҢңӨөҰұҮүҺһІі]/.test(text)) return 'kk'
  return /[А-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі]/.test(text) ? 'ru' : 'en'
}

export const COURSE_FILTER_DEFAULTS = {
  certificate: 'all',
  price: 'all',
  language: 'all',
  platform: 'all',
  level: 'all',
}
export const COURSE_FILTER_KEYS = Object.keys(COURSE_FILTER_DEFAULTS)
export const normalizeFilterValue = value => String(value ?? '').trim().toLowerCase()
const normalizeCourseLevel = value => {
  const text = normalizeFilterValue(value || 'Mixed')
  if (text.includes('beginner') || text.includes('нач')) return 'Beginner'
  if (text.includes('intermediate') || text.includes('сред')) return 'Intermediate'
  if (text.includes('advanced') || text.includes('продвин') || text.includes('проф')) return 'Advanced'
  return 'Mixed'
}
const courseHasCertificate = course => course?.certificate === true || normalizeFilterValue(course?.certificate) === 'true'
const coursePriceType = course => {
  if (course?.price_type) return normalizeFilterValue(course.price_type)
  const numeric = Number(course?.price)
  if (Number.isFinite(numeric)) return numeric <= 0 ? 'free' : 'paid'
  return normalizeFilterValue(course?.price || 'unknown')
}
export const formatCoursePrice = (course, t) => {
  const type = coursePriceType(course)
  const labels = t.results.courseFilters || {}
  const numeric = Number(course?.price)
  if (type === 'free' && course?.access === 'audit') return t.results.freeAudit
  if (type === 'free') return labels.freeCourse || labels.free || 'Free'
  if ((type === 'paid' || numeric > 0) && Number.isFinite(numeric) && numeric > 0 && /^[A-Z]{3}$/.test(course?.currency || '')) return `${t.review.pointsValue(numeric)} ${course.currency}`
  if (type === 'paid' || numeric > 0) return `${labels.paidCourse || labels.paid || 'Paid'} · ${t.results.verifyPrice}`
  return ''
}
export const normalizeCourse = course => ({
  ...course,
  language: detectCourseLanguage(course),
  level: normalizeCourseLevel(course?.level || course?.difficulty),
  price_type: coursePriceType(course),
  certificate: courseHasCertificate(course),
})
export const courseMatchesFilters = (course, filters = COURSE_FILTER_DEFAULTS) => {
  const c = normalizeCourse(course)
  if (filters.certificate === 'with' && !c.certificate) return false
  if (filters.certificate === 'without' && c.certificate) return false
  if (filters.price === 'free' && c.price_type !== 'free') return false
  if (filters.price === 'paid' && c.price_type !== 'paid') return false
  if (filters.language !== 'all' && c.language !== filters.language) return false
  if (filters.platform !== 'all' && normalizeFilterValue(c.platform) !== normalizeFilterValue(filters.platform)) return false
  if (filters.level !== 'all' && c.level !== filters.level) return false
  return true
}
export const filterCourses = (courses = [], filters) => courses.map(normalizeCourse).filter(course => courseMatchesFilters(course, filters))
export const prioritizeCourses = (courses = []) => {
  const free = courses.filter(course => course.price_type === 'free')
  const rest = courses.filter(course => course.price_type !== 'free')
  return [...free, ...rest]
}
export const getCourseFilterOptions = courses => {
  const normalized = courses.map(normalizeCourse)
  return {
    languages: [...new Set(normalized.map(course => course.language).filter(Boolean))],
    platforms: [...new Set(normalized.map(course => course.platform).filter(Boolean))].sort(),
    levels: [...new Set(normalized.map(course => course.level).filter(Boolean))],
  }
}
export const activeCourseFilterCount = filters => COURSE_FILTER_KEYS.filter(key => filters[key] && filters[key] !== 'all').length

export function getCourseProviderUrl(course) {
  if (!course) return null
  if (course.url && typeof course.url === 'string' && course.url.startsWith('http')) {
    return course.url
  }
  const title = encodeURIComponent(course.title || '')
  const platform = (course.platform || '').toLowerCase().trim()
  if (platform.includes('coursera')) {
    return `https://www.coursera.org/search?query=${title}`
  }
  if (platform.includes('stepik')) {
    return `https://stepik.org/catalog/search?q=${title}`
  }
  if (platform.includes('edx')) {
    return `https://www.edx.org/search?q=${title}`
  }
  if (platform.includes('udacity')) {
    return `https://www.udacity.com/courses/all?search=${title}`
  }
  if (platform.includes('udemy')) {
    return `https://www.udemy.com/courses/search/?q=${title}`
  }
  return `https://www.google.com/search?q=${encodeURIComponent(`${course.platform || ''} ${course.title || ''}`.trim())}`
}

// The course link without scheme, query or fragment: what the weekly usage report lists as a broken link.
export function brokenLinkDetail(url) {
  const bare = String(url || '').replace(/^https?:\/\/(www\.)?/i, '').split(/[?#]/)[0].replace(/[^A-Za-z0-9 ._:/+#-]/g, '')
  return bare.slice(0, 100)
}
