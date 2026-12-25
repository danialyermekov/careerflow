import { useEffect, useRef, useState } from 'react'
import { formatDay } from '../../components/MarketChart'
import { CheckIcon, CloseIcon, CopyIcon } from '../../components/icons'
import { useApp } from '../../context/AppContext'
import {
  COURSE_FILTER_KEYS, activeCourseFilterCount, brokenLinkDetail, formatCoursePrice, getCourseProviderUrl, normalizeFilterValue,
} from '../../utils/courses'
import { isPhone } from '../../utils/isPhone'
import { formatNumber } from '../../utils/scoring'
import { track } from '../../utils/usage'
import styles from '../Results.module.css'

export function CourseCard({ course, t, onOpen, onCopy, copied, primary = false }) {
  const { lang } = useApp()
  const providerUrl = getCourseProviderUrl(course)
  const [reported, setReported] = useState(false)
  const reportBroken = () => {
    track('course_broken', 'results', brokenLinkDetail(course.url))
    setReported(true)
  }
  return (
    <div className={styles.courseWrap}>
      <button type="button" className={styles.course} onClick={() => onOpen(course)}>
        <span className={styles.courseTitle}>{course.title || t.review.courseUntitled}</span>
        <span className={styles.courseMeta}>
          <span className={styles.coursePlatform}>{course.platform}</span>
          {course.rating > 0 && <span className={styles.courseRating}>★ {t.review.pointsValue(Number(course.rating))}</span>}
          {course.reviews > 0 && (
            <span className={styles.courseReviews}>
              {formatNumber(course.reviews, lang)} {t.results.reviews(course.reviews)}
            </span>
          )}
          {course.hasLanguage !== false && <span className={styles.courseReviews}>{t.results.courseLanguages?.[course.language] || course.language}</span>}
          {course.hasLevel !== false && <span className={styles.courseReviews}>{t.results.courseFilters?.levels?.[course.level] || course.level}</span>}
          {formatCoursePrice(course, t) && <span className={styles.coursePrice}>{formatCoursePrice(course, t)}</span>}
          {course.hours > 0 && <span className={styles.courseReviews}>{t.plan.courseHours(course.hours)}</span>}
          {course.checked_at && <span className={styles.courseReviews}>{t.results.courseChecked(formatDay(course.checked_at, lang))}</span>}
        </span>
      </button>
      <div className={styles.roadmapCourseActions}>
        {providerUrl && <a href={providerUrl} target="_blank" rel="noopener noreferrer" className={primary ? styles.courseOpenPrimary : styles.courseOpen} onClick={() => track('course_opened', 'results', course.platform)}>{course.url ? t.results.openCourse : t.results.openCourseSearch.replace('{provider}', course.platform || t.results.courseFilters.platform)} ↗</a>}
        <button type="button" className={styles.courseCopyBtn} aria-label={`${t.results.copy}: ${course.title || t.review.courseUntitled}`} onClick={onCopy}>
        {copied ? <CheckIcon/> : <CopyIcon/>}
        </button>
        {course.url && (reported
          ? <span className={styles.courseBrokenThanks} role="status">{t.results.courseBrokenThanks}</span>
          : <button type="button" className={styles.courseBrokenBtn} onClick={reportBroken}>{t.results.courseBroken}</button>)}
      </div>
    </div>
  )
}

export function ExtraCourses({ courses, cat, skill, t, onOpen, copiedMsg, onCopy }) {
  const [open, setOpen] = useState(false)
  if (!courses.length) return null
  return (
    <div className={styles.moreCourses}>
      <button type="button" className={styles.moreCoursesSummary} aria-expanded={open} onClick={() => setOpen(v => !v)}>
        {open ? t.plan.hideExtraCourses : t.results.moreCourses(courses.length)}
      </button>
      {open && (
        <div className={styles.moreCoursesList}>
          {courses.map((course, index) => {
            const copyKey = `course-${cat}-${skill}-${index + 1}`
            return <CourseCard key={`${course.title}-${index}`} course={course} t={t} onOpen={onOpen} copied={copiedMsg === copyKey} onCopy={e => onCopy(e, course, copyKey)} />
          })}
        </div>
      )}
    </div>
  )
}

export function CourseFilters({ filters, options, onChange, onReset, loading, t }) {
  const labels = t.results.courseFilters
  const languageLabels = t.results.courseLanguages || {}
  const activeCount = activeCourseFilterCount(filters)
  // Five lists take a whole phone screen before the first step, so there they wait behind their title.
  const [open, setOpen] = useState(() => !isPhone())
  const setFilter = (key, value) => onChange({ ...filters, [key]: value })
  const languageOptions = ['en', 'ru', 'kk', 'other', ...(options.languages || [])]
    .filter((value, index, arr) => arr.indexOf(value) === index)
  const levelOptions = ['Beginner', 'Intermediate', 'Advanced', 'Mixed', ...(options.levels || [])]
    .filter((value, index, arr) => arr.indexOf(value) === index)
  const platformOptions = ['Coursera', 'Stepik', 'Udemy', 'edX', 'Udacity', ...(options.platforms || [])]
    .filter(Boolean)
    .filter((value, index, arr) => arr.findIndex(item => normalizeFilterValue(item) === normalizeFilterValue(value)) === index)

  return (
    <details className={styles.courseFilterPanel} aria-busy={loading} open={open} onToggle={event => setOpen(event.currentTarget.open)}>
      <summary className={styles.compareHeader}>
        <span>{labels.title}</span>
        <small role="status">
          {loading
            ? t.review.loadingCourses
            : labels.active(activeCount)}
        </small>
      </summary>
      <div className={styles.courseFilterGrid}>
        <label>
          <span>{labels.certificate}</span>
          <select value={filters.certificate} onChange={e => setFilter('certificate', e.target.value)}>
            <option value="all">{labels.all}</option>
            <option value="with">{labels.withCertificate}</option>
            <option value="without">{labels.withoutCertificate}</option>
          </select>
        </label>
        <label>
          <span>{labels.price}</span>
          <select value={filters.price} onChange={e => setFilter('price', e.target.value)}>
            <option value="all">{labels.all}</option>
            <option value="free">{labels.free}</option>
            <option value="paid">{labels.paid}</option>
          </select>
        </label>
        <label>
          <span>{labels.language}</span>
          <select value={filters.language} onChange={e => setFilter('language', e.target.value)}>
            <option value="all">{labels.all}</option>
            {languageOptions.map(value => (
              <option key={value} value={value}>{languageLabels[value] || value}</option>
            ))}
          </select>
        </label>
        <label>
          <span>{labels.platform}</span>
          <select value={filters.platform} onChange={e => setFilter('platform', e.target.value)}>
            <option value="all">{labels.all}</option>
            {platformOptions.map(value => (
              <option key={value} value={value}>{value}</option>
            ))}
          </select>
        </label>
        <label>
          <span>{labels.level}</span>
          <select value={filters.level} onChange={e => setFilter('level', e.target.value)}>
            <option value="all">{labels.all}</option>
            {levelOptions.map(value => (
              <option key={value} value={value}>{labels.levels?.[value] || value}</option>
            ))}
          </select>
        </label>
      </div>
      {activeCount > 0 && (
        <div className={styles.activeFilters}>
          {COURSE_FILTER_KEYS.filter(key => filters[key] !== 'all').map(key => (
            <button key={key} type="button" onClick={() => setFilter(key, 'all')}>
              <span>{labels[key]}: {labels[filters[key]] || languageLabels[filters[key]] || labels.levels?.[filters[key]] || filters[key]}</span>
              <CloseIcon size={14} />
            </button>
          ))}
          <button type="button" className={styles.resetFilters} onClick={onReset}>{labels.reset}</button>
        </div>
      )}
    </details>
  )
}

export function CourseModal({ course, onClose, t }) {
  const dialog = useRef(null)
  useEffect(() => {
    const trigger = document.activeElement
    dialog.current.querySelector('button').focus()
    const handler = e => {
      if (e.key === 'Escape') onClose()
      if (e.key === 'Tab') {
        const controls = [...dialog.current.querySelectorAll('button, a[href]')]
        const first = controls[0], last = controls[controls.length - 1]
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus() }
        if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus() }
      }
    }
    window.addEventListener('keydown', handler)
    return () => { window.removeEventListener('keydown', handler); trigger?.focus() }
  }, [onClose])

  return (
    <div className={`${styles.modalOverlay} ${styles.roadmapCourseModal}`} onClick={onClose}>
      <div ref={dialog} className={styles.modalBox} role="dialog" aria-modal="true" aria-labelledby="learning-course-title" onClick={e => e.stopPropagation()}>
        <div className={styles.modalHeader}>
          <div className={styles.modalMeta}>
            <span className={styles.modalPlatform}>{course.platform}</span>
            {course.rating > 0 && (
              <span className={styles.modalRating}>★ {t.review.pointsValue(Number(course.rating))}</span>
            )}
          </div>
          <button type="button" className={styles.modalClose} aria-label={t.review.closeCourse} onClick={onClose}>
            <CloseIcon size={16} />
          </button>
        </div>
        <h2 id="learning-course-title" className={styles.modalTitle}>{course.title || t.review.courseUntitled}</h2>
        {course.description ? (
          <p className={styles.modalDesc}>{course.description}</p>
        ) : (
          <p className={styles.modalDescEmpty}>{t.results.noDescription}</p>
        )}
        {(() => {
          const providerUrl = getCourseProviderUrl(course)
          if (!providerUrl) return null
          const linkLabel = course.url
            ? t.results.openCourse
            : (t.results.openCourseSearch?.replace('{provider}', course.platform || 'Provider') || `${t.results.openCourse} (${course.platform})`)
          return (
            <a href={providerUrl} target="_blank" rel="noopener noreferrer" className={styles.modalLink} onClick={() => track('course_opened', 'results', course.platform)}>
              {linkLabel} →
            </a>
          )
        })()}
        <p className={styles.modalCatalogNote}>
          {t.results.courseCatalogNote || t.review.roadmapNote}
        </p>
      </div>
    </div>
  )
}
