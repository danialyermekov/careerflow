import { useState, useRef, useEffect } from 'react'
import { useApp } from '../context/AppContext'
import { parseResume } from '../utils/api'
import { ButtonSpinner } from '../components/Skeleton'
import styles from './Form.module.css'
import { DEMO_PROFILE } from '../utils/demoProfile'
import { CANONICAL_SKILLS } from '../data/skills'
import { SYNONYMS } from '../data/skillSynonyms'
import { PROFESSION_NAMES, professionPath } from '../data/professionPages'
import { ownSkill, skillLabel } from '../data/skillLabels'
import { useMarket } from '../utils/useMarketData'
import { typoDistance } from '../utils/typoDistance'
import { MARKET_COUNTRIES, countryParam, initialCountry, setCountryInAddress } from '../data/marketText'
import { readDraft, rememberDraft } from '../utils/profileDraft'

const QUICK_SKILLS = ['Python', 'SQL', 'React', 'Git', 'PostgreSQL']
const PROFESSION_SKILLS_SHOWN = 10

// Every skill the vacancy collector recognises, then common tools it folds into them (MySQL, Keras...). A skill it does
// not know is no suggestion: nothing could match it (backend/tests/test_skill_suggestions.py).
const EXTRA_SUGGESTIONS = [
  'Python', 'Java', 'JavaScript', 'TypeScript', 'C++', 'C#', 'Go', 'Rust', 'Kotlin', 'Swift',
  'SQL', 'PostgreSQL', 'MySQL', 'MongoDB', 'Redis', 'Elasticsearch',
  'TensorFlow', 'PyTorch', 'Keras', 'scikit-learn', 'XGBoost', 'LightGBM', 'CatBoost',
  'Pandas', 'NumPy',
  'AWS', 'GCP', 'Azure', 'Docker', 'Kubernetes', 'Terraform',
  'CI/CD', 'Git', 'Linux', 'Bash', 'Networking',
  'React', 'Vue', 'Angular', 'FastAPI', 'Django', 'Flask', 'Node.js',
  'Spark', 'Hadoop', 'Kafka', 'Airflow', 'dbt', 'Tableau', 'Power BI', 'Excel',
  'R', 'Scala',
  'REST', 'GraphQL', 'Microservices', 'Agile', 'Scrum',
]
const SKILL_SUGGESTIONS = [...new Map([...CANONICAL_SKILLS.map(skill => skillLabel(skill)), ...EXTRA_SUGGESTIONS]
  .map(skill => [skill.toLowerCase(), skill])).values()]

// A skill can be typed by the name it is stored under or by the one the page shows.
const namesOf = (skill, lang) => [...new Set([skill.toLowerCase(), ownSkill(skill, lang).toLowerCase()])]

// What Enter adds for a typed word: the skill it is another name for ("ML", "питон"), the suggestion it is an unfinished
// spelling of ("Statist" -> "Statistics"), or the word itself. A finished word is never replaced by a longer skill
// ("Test" is not "Test automation"), nor is one that two suggestions continue.
export const completeSkill = (typed, suggestions, lang) => {
  const text = typed.trim().toLowerCase().replace(/\s+/g, ' ')
  if (SYNONYMS[text]) return SYNONYMS[text]
  const exact = suggestions.find(skill => namesOf(skill, lang).includes(text))
  if (exact) return exact
  if (text.length < 4) return typed
  const starts = suggestions.map(skill => [skill, namesOf(skill, lang).find(name => name.startsWith(text))]).filter(([, name]) => name)
  return starts.length === 1 && /[\p{L}\d]/u.test(starts[0][1][text.length]) ? starts[0][0] : typed
}

const NO_RESUME = { skills: [], unknown: [], role: '', fileName: '' }

// For a plain-text resume when the server does not answer. The server's parser knows more skills and formats.
// No lookbehind here: Safari before 16.4 cannot parse it, and the whole bundle would fail to load.
const FALLBACK_RULES = [
  ['Python', /\bpython\b/i],
  ['JavaScript', /\bjavascript\b|(?:^|[^.\w])js\b/i],
  ['TypeScript', /\btypescript\b|(?:^|[^.\w])ts\b/i],
  ['Java', /\bjava\b/i],
  ['C++', /(?:^|[^\w+])c\+\+(?![\w+])|\bcpp\b/i],
  ['C#', /(?:^|[^\w#])c#(?![\w#])|\bcsharp\b/i],
  ['Go', /\bgolang\b|\bgo\s+(developer|engineer|language|programming)\b/i],
  ['R', /\br\s+(programming|language)\b|\brstudio\b|\btidyverse\b|\bggplot2\b|\bdplyr\b/i],
  ['SQL', /\bsql\b/i],
  ['PostgreSQL', /\bpostgres(?:ql)?\b/i],
  ['MongoDB', /\bmongo(?:db)?\b/i],
  ['Machine learning', /\bmachine\s+learning\b|\bml\b/i],
  ['Pandas', /\bpandas\b/i],
  ['NumPy', /\bnumpy\b/i],
  ['scikit-learn', /\bscikit[-\s]?learn\b|\bsklearn\b/i],
  ['TensorFlow', /\btensorflow\b/i],
  ['PyTorch', /\bpytorch\b/i],
  ['React', /\breact(?:\.js|js)?\b(?!\s+native)/i],
  ['FastAPI', /\bfastapi\b/i],
  ['Django', /\bdjango\b/i],
  ['Flask', /\bflask\b/i],
  ['Docker', /\bdocker\b/i],
  ['Kubernetes', /\bkubernetes\b|\bk8s\b/i],
  ['AWS', /\baws\b|\bamazon\s+web\s+services\b/i],
  ['Azure', /\bazure\b/i],
  ['GCP', /\bgcp\b|\bgoogle\s+cloud\b/i],
  ['CI/CD', /\bci\s*\/\s*cd\b/i],
  ['Git', /\bgit(?:hub|lab)?\b/i],
  ['Linux', /\blinux\b/i],
  ['Tableau', /\btableau\b/i],
  ['Power BI', /\bpower\s*bi\b/i],
  ['Excel', /\bexcel\b/i],
  ['Airflow', /\bairflow\b/i],
  ['Spark', /\bspark\b|\bpyspark\b/i],
  ['Kafka', /\bkafka\b/i],
  ['REST API', /\brest(?:ful)?\s+apis?\b|\brestful\b/i],
  ['GraphQL', /\bgraphql\b/i],
]
export const skillsInText = text => FALLBACK_RULES.filter(([, rule]) => rule.test(text)).map(([skill]) => skill)
const readText = file => new Promise(resolve => {
  const reader = new FileReader()
  reader.onload = () => resolve(String(reader.result || ''))
  reader.onerror = () => resolve('')
  reader.readAsText(file)
})
const isTextFile = file => file.type === 'text/plain' || /\.txt$/i.test(file.name || '')

// A pasted list ("Python, SQL; Docker") is several skills. The server takes up to 200 of them.
const MAX_SKILLS = 200
const SKILL_LENGTH = 100
export const splitSkills = text => text.split(/[,;\n\r\t•]+/).map(part => part.trim().slice(0, SKILL_LENGTH)).filter(Boolean)
const withSkills = (current, added) => {
  const seen = new Set(current.map(skill => skill.toLowerCase()))
  return [...current, ...added.filter(skill => !seen.has(skill.toLowerCase()) && seen.add(skill.toLowerCase()))].slice(0, MAX_SKILLS)
}

// The skill typed in full, then those it begins, then those with a word it begins, then the rest.
export const suggestSkills = (typed, chosen, limit = 8, lang) => {
  const text = typed.trim().toLowerCase()
  if (!text) return []
  const has = new Set(chosen.map(skill => skill.toLowerCase()))
  const place = skill => skill === text ? 0 : skill.startsWith(text) ? 1 : skill.split(/[^\p{L}\d+#]+/u).some(word => word.startsWith(text)) ? 2 : 3
  return SKILL_SUGGESTIONS.filter(skill => !has.has(skill.toLowerCase()) && namesOf(skill, lang).some(name => name.includes(text)))
    .map(skill => [Math.min(...namesOf(skill, lang).filter(name => name.includes(text)).map(place)), skill]).sort((a, b) => a[0] - b[0]).slice(0, limit).map(([, skill]) => skill)
}

// "Pyhton" -> Python: the skills a word the list does not know is one typing slip away from, or two when it is long.
// A word still being typed is compared with the beginnings of the names too. It is only offered, never put in by itself:
// the word can be a skill of its own, so the first letter has to match.
export const similarSkills = (typed, chosen, lang, limit = 3) => {
  const text = typed.trim().toLowerCase().replace(/\s+/g, ' ')
  if (text.length < 4 || splitSkills(text).length > 1 || SYNONYMS[text] || suggestSkills(text, [], 1, lang).length) return []
  const slips = text.length < 8 ? 1 : 2
  const has = new Set(chosen.map(skill => skill.toLowerCase()))
  const spellings = [...SKILL_SUGGESTIONS.flatMap(skill => namesOf(skill, lang).map(name => [name, skill])), ...Object.entries(SYNONYMS)]
  const best = new Map()
  for (const [name, skill] of spellings) {
    if (name[0] !== text[0] || name.length < 4) continue
    const distance = Math.min(typoDistance(text, name), name.length > text.length && text.length > 4 ? typoDistance(text, name.slice(0, text.length)) + 0.5 : Infinity)
    if (distance < slips + 1 && distance < (best.get(skill) ?? Infinity)) best.set(skill, distance)
  }
  return [...best].sort((a, b) => a[1] - b[1]).map(([skill]) => skill).filter(skill => !has.has(skill.toLowerCase())).slice(0, limit)
}

const DEFAULT = { skills: [] }

export default function Form({ onSubmit, onPlanFromZero = null, loading, error = '', initialDemo = false, initialProfile }) {
  const { t, lang, link } = useApp()
  const [draft] = useState(() => (initialDemo ? null : readDraft()) || initialProfile)
  const [form,       setForm]       = useState(() => draft ? { skills: [...(draft.skills || [])] } : initialDemo ? { ...DEMO_PROFILE, skills: [...DEMO_PROFILE.skills] } : DEFAULT)
  const [isDemo, setIsDemo] = useState(initialDemo)
  const [skillInput, setSkillInput] = useState('')
  const [errors,     setErrors]     = useState({})
  const [acVisible,  setAcVisible]  = useState(false)  // autocomplete dropdown
  const [acIndex,    setAcIndex]    = useState(-1)      // selected item in dropdown
  const [parsedResume, setParsedResume] = useState(NO_RESUME)
  const [resumeNotice, setResumeNotice] = useState('')
  const [resumeLoading, setResumeLoading] = useState(false)
  // A link from a page about Russia names the market; the draft's own is for coming back.
  const [country, setCountry] = useState(() => draft && !(!initialProfile && initialCountry() === 'RU') ? (draft.country === 'RU' ? 'RU' : 'KZ') : initialCountry())
  const [target, setTarget] = useState(() => PROFESSION_NAMES.includes(draft?.target) ? draft.target : '')
  useEffect(() => { if (!isDemo) rememberDraft({ skills: form.skills, country, target }) }, [form.skills, country, target, isDemo])
  const targetMarket = useMarket(target || null, 30, { country })
  const targetSkills = targetMarket.status === 'done'
    ? targetMarket.data.skills.slice(0, PROFESSION_SKILLS_SHOWN).map(item => skillLabel(item.skill)) : []
  const quickSkills = target ? targetSkills : QUICK_SKILLS

  const acRef      = useRef(null)
  const inputRef   = useRef(null)
  const resumeRef  = useRef(null)

  // Close dropdown when clicked outside
  useEffect(() => {
    const handler = e => {
      if (acRef.current && !acRef.current.contains(e.target)) {
        setAcVisible(false)
      }
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [])

  // Filtered suggestions
  const acFiltered = suggestSkills(skillInput, form.skills, 8, lang)

  // The word being typed, or else the last one added with a slip in it.
  const misspelled = (skillInput.trim() ? [skillInput.trim()] : [...form.skills].reverse()).find(word => similarSkills(word, form.skills, lang).length)
  const similar = misspelled ? similarSkills(misspelled, form.skills, lang) : []

  const set = (key, val) => setForm(f => ({ ...f, [key]: val }))

  const addSkills = added => {
    if (added.length) {
      set('skills', withSkills(form.skills, added))
      setErrors({})
    }
    setSkillInput('')
    setAcVisible(false)
    setAcIndex(-1)
    inputRef.current?.focus()
  }

  const correctSkill = skill => {
    if (skillInput.trim()) return addSkills([skill])
    set('skills', form.skills.map(item => item === misspelled ? skill : item))
    inputRef.current?.focus()
  }

  const typedSkills = text => splitSkills(text).map(part => completeSkill(part, SKILL_SUGGESTIONS, lang).trim())
  const addTyped = () => addSkills(typedSkills(skillInput))
  // One line of a list becomes several skills at once; a single name stays in the field to be finished.
  const handlePaste = event => {
    const text = event.clipboardData?.getData('text') || ''
    if (splitSkills(text).length < 2) return
    event.preventDefault()
    addSkills(typedSkills(`${skillInput}${text}`))
  }

  const mergeSkills = (skills) => {
    setForm(current => {
      const next = withSkills(current.skills, skills)
      if (next.length) setErrors({})
      return { ...current, skills: next }
    })
  }

  const removeSkill = (s) => set('skills', form.skills.filter(x => x !== s))
  // The button goes away with its skill, so the focus returns to the field.
  const removeTag = s => { removeSkill(s); inputRef.current?.focus() }

  const handleSkillKey = (e) => {
    if (acVisible && acFiltered.length > 0) {
      if (e.key === 'ArrowDown') {
        e.preventDefault()
        setAcIndex(i => Math.min(i + 1, acFiltered.length - 1))
        return
      }
      if (e.key === 'ArrowUp') {
        e.preventDefault()
        setAcIndex(i => Math.max(i - 1, -1))
        return
      }
      if (e.key === 'Enter' && acIndex >= 0) {
        e.preventDefault()
        addSkills([acFiltered[acIndex]])
        return
      }
      if (e.key === 'Escape') {
        setAcVisible(false)
        setAcIndex(-1)
        return
      }
    }
    if (['Enter', ',', 'Tab'].includes(e.key)) {
      if (e.key === 'Tab' && !skillInput.trim()) return
      e.preventDefault()
      if (skillInput.trim()) addTyped()
    }
    if (e.key === 'Backspace' && !skillInput && form.skills.length) {
      set('skills', form.skills.slice(0, -1))
    }
  }

  const handleSkillInput = (e) => {
    setSkillInput(e.target.value)
    setAcVisible(true)
    setAcIndex(-1)
  }

  const validate = skills => {
    const e = {}
    if (!skills.length) e.skills = `${t.errors.skills}. ${t.form.noSkills[target ? 'see' : 'choose']}`
    setErrors(e)
    return !Object.keys(e).length
  }

  const handleSubmit = (e) => {
    e.preventDefault()
    // A skill still in the field counts: people type the last one and press the button at once.
    const typed = typedSkills(skillInput)
    const skills = withSkills(form.skills, typed)
    if (typed.length) {
      set('skills', skills)
      setSkillInput('')
      setAcVisible(false)
    }
    if (!validate(skills)) {
      inputRef.current?.focus()
      return
    }
    if (!isDemo) rememberDraft({ skills, country, target })
    onSubmit({ skills, lang, ...countryParam(country) }, isDemo, target)
  }

  const handleResumeUpload = async (file) => {
    if (!file) return
    setResumeNotice('')
    setResumeLoading(true)
    try {
      const parsed = await parseResume(file)
      const detectedSkills = parsed.skills || []
      const unknown = parsed.unknown || []
      const detectedRole = parsed.role || ''
      setParsedResume({ skills: detectedSkills, unknown, role: detectedRole, fileName: file.name })
      if (detectedSkills.length) mergeSkills(detectedSkills)
      // The skills of the resume's profession are offered next to the field, unless another one was chosen.
      if (PROFESSION_NAMES.includes(detectedRole)) setTarget(current => current || detectedRole)
      if (!detectedSkills.length && !unknown.length) setResumeNotice(t.form.resume.unsupported)
    } catch (error) {
      const refused = error.status === 400 || error.status === 413
      const detectedSkills = !refused && isTextFile(file) ? skillsInText(await readText(file)) : []
      setParsedResume({ skills: detectedSkills, unknown: [], role: '', fileName: detectedSkills.length ? file.name : '' })
      if (detectedSkills.length) mergeSkills(detectedSkills)
      else setResumeNotice(refused ? t.form.resume.unreadable : t.form.resume.failed)
    } finally {
      setResumeLoading(false)
      if (resumeRef.current) resumeRef.current.value = '' // so the same file can be chosen again
    }
  }

  const clearParsedResume = () => {
    setParsedResume(NO_RESUME)
    setResumeNotice('')
    if (resumeRef.current) resumeRef.current.value = ''
  }

  const useDemo = () => {
    setForm({ ...DEMO_PROFILE, skills: [...DEMO_PROFILE.skills] })
    setTarget('')
    setIsDemo(true)
    setErrors({})
    setSkillInput('')
    clearParsedResume()
  }

  return (
    <div className={styles.pageLayout}>
      <div className={styles.formMain}>
        <div className={styles.wrap}>
          <div className={styles.header}>
            <p className={styles.step}>{t.form.step}</p>
            <h1 className={styles.title}>{t.form.title}</h1>
            <p className={styles.subtitle}>{t.form.subtitle}</p>
            <div className={styles.demoActions}>
              <button type="button" className={styles.demoButton} disabled={loading} onClick={useDemo}>{t.review.demo}</button>
            </div>
            {isDemo && <div className={styles.demoNotice} role="status">
              <strong>{t.review.demoLabel}</strong><p>{t.review.demoHint}</p>
              {t.review.demoSharedWarning && <p className={styles.requirementNote}>{t.review.demoSharedWarning}</p>}
            </div>}
          </div>

          <form id="career-profile" className={styles.form} onSubmit={handleSubmit}>

            <div className={`${styles.section} ${styles.countryRow}`}>
              <label className={styles.sectionLabel} htmlFor="search-country">{t.form.country.label}</label>
              <select id="search-country" className={styles.targetSelect} aria-describedby="search-country-hint" value={country} onChange={e => { setCountry(e.target.value); setCountryInAddress(e.target.value) }}>
                {MARKET_COUNTRIES.map(code => <option key={code} value={code}>{t.shell.marketPage.countries[code]}</option>)}
              </select>
              <p id="search-country-hint" className={styles.hint}>{t.form.country.hint}</p>
            </div>

            {/* ── Custom Skills with Autocomplete ── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}><h2 className={styles.sectionLabel}>{t.form.skills.label}</h2><span className={styles.badge} role="status">{form.skills.length} {t.form.selected}</span></div>
              <p className={styles.hint}>{t.form.skillsDescription}</p>
              <div className={styles.tagsInputWrap} ref={acRef}>
                <div
                  className={`${styles.tagsInput} ${errors.skills ? styles.error : ''}`}
                  onClick={() => inputRef.current?.focus()}
                >
                  <input
                    ref={inputRef}
                    role="combobox" aria-expanded={acVisible && acFiltered.length > 0} aria-controls="skill-suggestions"
                    aria-autocomplete="list" aria-activedescendant={acVisible && acIndex >= 0 ? `skill-option-${acIndex}` : undefined}
                    aria-label={t.form.skills.label}
                    aria-invalid={!!errors.skills} aria-describedby="skills-error"
                    className={styles.tagsInner}
                    value={skillInput}
                    onChange={handleSkillInput}
                    onKeyDown={handleSkillKey}
                    onPaste={handlePaste}
                    onFocus={() => skillInput.trim() && setAcVisible(true)}
                    onBlur={() => setTimeout(() => setAcVisible(false), 150)}
                    placeholder={form.skills.length ? '' : t.form.skills.placeholder}
                    autoComplete="off"
                  />
                  <button type="button" className={styles.addButton} onClick={addTyped}>{t.form.addSkill}</button>
                </div>

                {/* Autocomplete dropdown */}
                {acVisible && acFiltered.length > 0 && (
                  <div className={styles.acDropdown} id="skill-suggestions" role="listbox" aria-label={t.form.skills.label}>
                    {acFiltered.map((s, i) => (
                      <button
                        key={s}
                        type="button"
                        id={`skill-option-${i}`} role="option" aria-selected={i === acIndex} tabIndex={-1}
                        className={`${styles.acItem} ${i === acIndex ? styles.acItemActive : ''}`}
                        onMouseDown={e => { e.preventDefault(); addSkills([s]) }}
                        onMouseEnter={() => setAcIndex(i)}
                      >
                        <span className={styles.acItemText}>{ownSkill(s, lang)}</span>
                        {/* highlight matching part */}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              <span id="skills-error" className={styles.errorMsg} role={errors.skills ? 'alert' : undefined}>{errors.skills}</span>

              <div role="status">
                {similar.length > 0 && <div className={styles.similar} data-similar>
                  <span className={styles.hint}>{t.form.similar(misspelled)}</span>
                  {similar.map(skill => <button key={skill} type="button" className={styles.skillQuickBtn} onClick={() => correctSkill(skill)}>{ownSkill(skill, lang)}</button>)}
                </div>}
              </div>

              <div className={styles.tags}>
                {form.skills.map(s => <span key={s} className={styles.tag}>{ownSkill(s, lang)}
                  <button type="button" className={styles.tagX} onClick={() => removeTag(s)} aria-label={`${t.review.removeSkill}: ${ownSkill(s, lang)}`}>
                    <svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round"><path d="M18 6L6 18M6 6l12 12"/></svg>
                  </button>
                </span>)}
              </div>

              {/* Quick suggestions: popular skills, or the skills a chosen profession's vacancies ask for most */}
              <div className={styles.targetRow}>
                <label htmlFor="target-profession">{t.form.target.label}</label>
                <select id="target-profession" className={styles.targetSelect} value={target} onChange={e => { setTarget(e.target.value); setErrors({}) }}>
                  <option value="">{t.form.target.none}</option>
                  {PROFESSION_NAMES.map(name => <option key={name} value={name}>{t.professions[name] || name}</option>)}
                </select>
                {target && targetSkills.length > 0 && (
                  <button type="button" className={styles.skillQuickBtn} onClick={() => mergeSkills(targetSkills)}>{t.form.target.addAll}</button>
                )}
              </div>
              {target && !form.skills.length && <div className={styles.noSkills}>
                <span className={styles.hint}>{t.form.noSkills.text}</span>
                {onPlanFromZero && <button type="button" className={styles.zeroPlan} disabled={loading} onClick={() => onPlanFromZero(target, country)}>{t.form.noSkills.plan}</button>}
                <a className={styles.skillQuickBtn} href={`${link(professionPath(target))}${country === 'RU' ? '?country=ru' : ''}`}>{t.form.noSkills.open(t.professions[target] || target)}</a>
              </div>}
              {target && targetMarket.status === 'loading' && <p className={styles.hint}>{t.form.target.loading}</p>}
              {target && targetMarket.status === 'done' && <p className={styles.hint}>{t.form.target.hint}</p>}
              <div className={styles.skillQuick}>
                {quickSkills.map(s => {
                  const already = form.skills.map(x => x.toLowerCase()).includes(s.toLowerCase())
                  return (
                    <button
                      key={s}
                      type="button"
                      aria-pressed={already} aria-label={ownSkill(s, lang)}
                      className={`${styles.skillQuickBtn} ${already ? styles.skillQuickBtnAdded : ''}`}
                      onClick={() => already ? removeSkill(form.skills.find(x => x.toLowerCase() === s.toLowerCase())) : addSkills([s])}
                    >
                      {already ? '✓ ' : '+ '}{ownSkill(s, lang)}
                    </button>
                  )
                })}
              </div>
            </div>

            <section className={`${styles.section} ${styles.resumeBox}`} aria-busy={resumeLoading}>
              <h2 className={styles.sectionLabel}>{t.form.resume.label}</h2>
              <p className={styles.hint}>{t.form.resume.hint}</p>
              <input ref={resumeRef} className={styles.resumeInput} type="file" aria-label={t.form.resume.upload}
                accept=".pdf,.txt,.docx,text/plain,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" onChange={e => handleResumeUpload(e.target.files?.[0])} />
              <button type="button" className={styles.resumeUploadBtn} disabled={resumeLoading} aria-busy={resumeLoading || undefined} onClick={() => resumeRef.current?.click()}>
                {resumeLoading && <ButtonSpinner />}
                {resumeLoading ? t.form.submitting : (parsedResume.fileName || t.form.resume.upload)}
              </button>
              {(parsedResume.skills.length > 0 || parsedResume.unknown.length > 0 || parsedResume.role || resumeNotice) && <div className={styles.resumeParsed} role="status">
                {parsedResume.role && <p>{t.form.resume.role}: <strong>{t.professions[parsedResume.role] || parsedResume.role}</strong></p>}
                <div className={styles.resumeParsedHeader}><span>{t.form.resume.parsed}</span><button type="button" onClick={clearParsedResume}>{t.form.resume.clear}</button></div>
                <div className={styles.tags}>{parsedResume.skills.map(skill => <span key={skill} className={styles.tag}>{ownSkill(skill, lang)}</span>)}</div>
                {parsedResume.skills.length > 0 && <p className={styles.hint}>{t.form.importReview}</p>}
                {!parsedResume.skills.length && <p>{resumeNotice || t.form.resume.empty}</p>}
                {parsedResume.unknown.length > 0 && <p className={styles.hint}>{t.form.resume.unknown(parsedResume.unknown.join(', '))}</p>}
              </div>}
            </section>

            {/* Beside the button that was pressed: the top of the form is far off the screen then. */}
            {error && !loading && <p className={styles.sendError} role="alert">{error}</p>}
            <div className={styles.actions}>
            <button type="button" className={styles.resetButton} disabled={loading || resumeLoading} onClick={() => { setForm(DEFAULT); setTarget(''); setIsDemo(false); setErrors({}); setSkillInput(''); setAcVisible(false); setAcIndex(-1); clearParsedResume() }}>{t.form.reset}</button>
            <button type="submit" className={styles.submit} disabled={loading} aria-busy={loading}>
              {loading && <ButtonSpinner />}
              {loading ? t.form.submitting : t.form.submit}
            </button>
            </div>
          </form>
        </div>
      </div>

      <section className={styles.guide} aria-labelledby="profile-guide-title">
        <div className={styles.guideHead}>
          <h2 id="profile-guide-title">{t.review.guideTitle}</h2>
          <a href={link('/#methodology')}>{t.review.dataTitle} →</a>
        </div>
        <ol className={styles.guideList}>{t.review.guideSteps.map((step, index) => <li key={step}>
          <span className={styles.guideStepNum}>{String(index + 1).padStart(2, '0')}</span>
          <span>{step}</span>
        </li>)}</ol>
      </section>
    </div>
  )
}
