import { useState, useRef, useEffect } from 'react'
import { useApp } from '../context/AppContext'
import { parseResume } from '../utils/api'
import { ButtonSpinner } from '../components/Skeleton'
import styles from './Form.module.css'
import { DEMO_PROFILE } from '../utils/demoProfile'
import { CANONICAL_SKILLS } from '../data/skills'
import { PROFESSION_NAMES } from '../data/professionPages'
import { skillLabel } from '../components/VacancyMatches'
import { useMarket } from '../utils/useMarketData'

const QUICK_SKILLS = ['Python', 'SQL', 'React', 'Git', 'PostgreSQL']
const PROFESSION_SKILLS_SHOWN = 10

// Every skill the vacancy collector recognises, then common tools it folds into them (Pandas, Keras...).
const EXTRA_SUGGESTIONS = [
  'Python', 'Java', 'JavaScript', 'TypeScript', 'C++', 'C#', 'Go', 'Rust', 'Kotlin', 'Swift',
  'SQL', 'PostgreSQL', 'MySQL', 'MongoDB', 'Redis', 'Elasticsearch',
  'TensorFlow', 'PyTorch', 'Keras', 'scikit-learn', 'XGBoost', 'LightGBM', 'CatBoost',
  'Pandas', 'NumPy', 'Matplotlib', 'Seaborn',
  'Cloud Computing', 'AWS', 'GCP', 'Azure', 'Docker', 'Kubernetes', 'Terraform',
  'DevOps', 'CI/CD', 'Git', 'Linux', 'Bash', 'Networking', 'Cybersecurity',
  'Web Development', 'React', 'Vue', 'Angular', 'FastAPI', 'Django', 'Flask', 'Node.js',
  'Spark', 'Hadoop', 'Kafka', 'Airflow', 'dbt', 'Tableau', 'Power BI', 'Excel',
  'R', 'MATLAB', 'Scala', 'Julia',
  'API Design', 'REST', 'GraphQL', 'Microservices', 'System Design', 'Agile', 'Scrum',
]
const SKILL_SUGGESTIONS = [...new Map([...CANONICAL_SKILLS.map(skillLabel), ...EXTRA_SUGGESTIONS]
  .map(skill => [skill.toLowerCase(), skill])).values()]

// Enter on a half-typed word takes the suggestion it starts ("Statist" -> "Statistics"); a word that is no
// suggestion's start stays as typed, so skills outside the list can still be added.
export const completeSkill = (typed, suggestions) => {
  const text = typed.trim().toLowerCase()
  if (!text || suggestions.some(skill => skill.toLowerCase() === text)) return typed
  return suggestions.find(skill => skill.toLowerCase().startsWith(text)) || typed
}

const ROLE_PATTERNS = [
  'Data Scientist',
  'Data Analyst',
  'Data Engineer',
  'Business Analyst',
  'Machine Learning Engineer',
  'Software Engineer',
  'Cloud Engineer',
  'Frontend Developer',
  'Backend Developer',
  'Full Stack Developer',
]

const DEFAULT = { skills: [] }

export default function Form({ onSubmit, loading, initialDemo = false, initialProfile }) {
  const { t, lang } = useApp()
  const [form,       setForm]       = useState(() => initialProfile ? { skills: [...(initialProfile.skills || [])] } : initialDemo ? { ...DEMO_PROFILE, skills: [...DEMO_PROFILE.skills] } : DEFAULT)
  const [isDemo, setIsDemo] = useState(initialDemo)
  const [skillInput, setSkillInput] = useState('')
  const [errors,     setErrors]     = useState({})
  const [acVisible,  setAcVisible]  = useState(false)  // autocomplete dropdown
  const [acIndex,    setAcIndex]    = useState(-1)      // selected item in dropdown
  const [parsedResume, setParsedResume] = useState({ skills: [], role: '', fileName: '' })
  const [resumeNotice, setResumeNotice] = useState('')
  const [resumeLoading, setResumeLoading] = useState(false)
  const [target, setTarget] = useState('')
  const targetMarket = useMarket(target || null)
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
  const acFiltered = skillInput.trim().length >= 1
    ? SKILL_SUGGESTIONS.filter(s =>
        s.toLowerCase().includes(skillInput.toLowerCase()) &&
        !form.skills.map(x => x.toLowerCase()).includes(s.toLowerCase())
      ).slice(0, 8)
    : []

  const set = (key, val) => setForm(f => ({ ...f, [key]: val }))

  const addSkill = (raw) => {
    const s = raw.trim()
    if (s && !form.skills.map(x => x.toLowerCase()).includes(s.toLowerCase())) {
      set('skills', [...form.skills, s])
      setErrors({})
    }
    setSkillInput('')
    setAcVisible(false)
    setAcIndex(-1)
    inputRef.current?.focus()
  }

  const mergeSkills = (skills) => {
    const current = new Set(form.skills.map(x => x.toLowerCase()))
    const next = [...form.skills]
    skills.forEach(skill => {
      if (!current.has(skill.toLowerCase())) {
        current.add(skill.toLowerCase())
        next.push(skill)
      }
    })
    set('skills', next)
    if (next.length) setErrors({})
  }

  const removeSkill = (s) => set('skills', form.skills.filter(x => x !== s))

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
        addSkill(acFiltered[acIndex])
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
      if (skillInput.trim()) addSkill(e.key === 'Enter' ? completeSkill(skillInput, acFiltered) : skillInput)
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

  const validate = () => {
    const e = {}
    if (!form.skills.length) e.skills = t.errors.skills
    setErrors(e)
    return !Object.keys(e).length
  }

  const handleSubmit = (e) => {
    e.preventDefault()
    if (!validate()) {
      inputRef.current?.focus()
      return
    }
    onSubmit({ skills: form.skills, lang }, isDemo)
  }

  const parseResumeText = (text) => {
    const normalized = text.replace(/\s+/g, ' ')
    const safeRules = [
      ['Python', /\bpython\b/i],
      ['JavaScript', /\bjavascript\b|\bjs\b/i],
      ['TypeScript', /\btypescript\b|\bts\b/i],
      ['Java', /\bjava\b/i],
      ['C++', /\bc\+\+\b|\bcpp\b/i],
      ['C#', /\bc#\b|\bcsharp\b/i],
      ['Go', /\bgolang\b|\bgo\s+(developer|engineer|language|programming)\b/i],
      ['R', /\br\s+(programming|language)\b|\brstudio\b|\btidyverse\b|\bggplot2\b|\bdplyr\b/i],
      ['SQL', /\bsql\b/i],
      ['PostgreSQL', /\bpostgresql\b|\bpostgres\b/i],
      ['MySQL', /\bmysql\b/i],
      ['MongoDB', /\bmongodb\b|\bmongo\b/i],
      ['Machine Learning', /\bmachine\s+learning\b|\bml\b/i],
      ['Data Analysis', /\bdata\s+analysis\b|\banalytics\b/i],
      ['Pandas', /\bpandas\b/i],
      ['NumPy', /\bnumpy\b/i],
      ['scikit-learn', /\bscikit[-\s]?learn\b|\bsklearn\b/i],
      ['TensorFlow', /\btensorflow\b/i],
      ['PyTorch', /\bpytorch\b/i],
      ['React', /\breact(?:\.js|js)?\b/i],
      ['FastAPI', /\bfastapi\b/i],
      ['Django', /\bdjango\b/i],
      ['Flask', /\bflask\b/i],
      ['Docker', /\bdocker\b/i],
      ['Kubernetes', /\bkubernetes\b|\bk8s\b/i],
      ['AWS', /\baws\b|\bamazon\s+web\s+services\b/i],
      ['Azure', /\bazure\b/i],
      ['GCP', /\bgcp\b|\bgoogle\s+cloud\b/i],
      ['DevOps', /\bdevops\b|\bci\/cd\b|\bci\s*cd\b/i],
      ['Git', /\bgit\b|\bgithub\b|\bgitlab\b/i],
      ['Linux', /\blinux\b/i],
      ['Networking', /\bnetworking\b|\btcp\/ip\b/i],
      ['Cybersecurity', /\bcybersecurity\b|\binformation\s+security\b/i],
      ['Tableau', /\btableau\b/i],
      ['Power BI', /\bpower\s*bi\b/i],
      ['Excel', /\bexcel\b/i],
      ['Airflow', /\bairflow\b/i],
      ['Spark', /\bspark\b|\bpyspark\b/i],
      ['Kafka', /\bkafka\b/i],
      ['REST', /\brest(?:ful)?\b/i],
      ['GraphQL', /\bgraphql\b/i],
    ]
    const detectedSkills = safeRules.filter(([, regex]) => regex.test(normalized)).map(([skill]) => skill)
    const detectedRole = ROLE_PATTERNS.find(role => new RegExp(role.replace(/\s+/g, '\\s+'), 'i').test(normalized)) || ''
    return { detectedSkills, detectedRole }
  }

  const handleResumeUpload = async (file) => {
    if (!file) return
    setResumeNotice('')
    setResumeLoading(true)
    try {
      const parsed = await parseResume(file)
      const detectedSkills = parsed.skills || []
      const detectedRole = parsed.role || ''
      setParsedResume({ skills: detectedSkills, role: detectedRole, fileName: file.name })
      if (detectedSkills.length) mergeSkills(detectedSkills)
      if (!detectedSkills.length) setResumeNotice(t.form.resume.unsupported)
    } catch (error) {
      const reader = new FileReader()
      reader.onload = () => {
        const text = String(reader.result || '')
        const { detectedSkills, detectedRole } = parseResumeText(text)
        setParsedResume({ skills: detectedSkills, role: detectedRole, fileName: file.name })
        if (detectedSkills.length) mergeSkills(detectedSkills)
        if (!detectedSkills.length) setResumeNotice(t.form.resume.unsupported)
      }
      reader.onerror = () => setResumeNotice(t.form.resume.unsupported)
      reader.onloadend = () => setResumeLoading(false)
      reader.readAsText(file)
      return
    }
    setResumeLoading(false)
  }

  const clearParsedResume = () => {
    setParsedResume({ skills: [], role: '', fileName: '' })
    setResumeNotice('')
    if (resumeRef.current) resumeRef.current.value = ''
  }

  const useDemo = () => {
    setForm({ ...DEMO_PROFILE, skills: [...DEMO_PROFILE.skills] })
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

            {/* ── Custom Skills with Autocomplete ── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}><h2 className={styles.sectionLabel}>{t.form.skills.label}</h2><span className={styles.badge}>{form.skills.length} {t.form.selected}</span></div>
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
                    onFocus={() => skillInput.trim() && setAcVisible(true)}
                    onBlur={() => setTimeout(() => setAcVisible(false), 150)}
                    placeholder={form.skills.length ? '' : t.form.skills.placeholder}
                    autoComplete="off"
                  />
                  <button type="button" className={styles.addButton} onClick={() => addSkill(skillInput)}>{t.form.addSkill}</button>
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
                        onMouseDown={e => { e.preventDefault(); addSkill(s) }}
                        onMouseEnter={() => setAcIndex(i)}
                      >
                        <span className={styles.acItemText}>{s}</span>
                        {/* highlight matching part */}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              <span id="skills-error" className={styles.errorMsg} role={errors.skills ? 'alert' : undefined}>{errors.skills}</span>

              <div className={styles.tags}>
                {form.skills.map(s => <span key={s} className={styles.tag}>{s}
                  <button type="button" className={styles.tagX} onClick={() => removeSkill(s)} aria-label={`${t.review.removeSkill}: ${s}`}>
                    <svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round"><path d="M18 6L6 18M6 6l12 12"/></svg>
                  </button>
                </span>)}
              </div>

              {/* Quick suggestions: popular skills, or the skills a chosen profession's vacancies ask for most */}
              <div className={styles.targetRow}>
                <label htmlFor="target-profession">{t.form.target.label}</label>
                <select id="target-profession" className={styles.targetSelect} value={target} onChange={e => setTarget(e.target.value)}>
                  <option value="">{t.form.target.none}</option>
                  {PROFESSION_NAMES.map(name => <option key={name} value={name}>{name}</option>)}
                </select>
                {target && targetSkills.length > 0 && (
                  <button type="button" className={styles.skillQuickBtn} onClick={() => mergeSkills(targetSkills)}>{t.form.target.addAll}</button>
                )}
              </div>
              {target && targetMarket.status === 'loading' && <p className={styles.hint}>{t.form.target.loading}</p>}
              {target && targetMarket.status === 'done' && <p className={styles.hint}>{t.form.target.hint}</p>}
              <div className={styles.skillQuick}>
                {quickSkills.map(s => {
                  const already = form.skills.map(x => x.toLowerCase()).includes(s.toLowerCase())
                  return (
                    <button
                      key={s}
                      type="button"
                      className={`${styles.skillQuickBtn} ${already ? styles.skillQuickBtnAdded : ''}`}
                      onClick={() => already ? removeSkill(form.skills.find(x => x.toLowerCase() === s.toLowerCase())) : addSkill(s)}
                    >
                      {already ? '✓ ' : '+ '}{s}
                    </button>
                  )
                })}
              </div>
            </div>

            <section className={`${styles.section} ${styles.resumeBox}`} aria-busy={resumeLoading}>
              <h2 className={styles.sectionLabel}>{t.form.resume.label}</h2>
              <p className={styles.hint}>{t.form.resume.hint}</p>
              <input ref={resumeRef} className={styles.resumeInput} type="file" aria-label={t.form.resume.upload}
                accept=".pdf,.txt,.doc,.docx,text/plain,application/pdf" onChange={e => handleResumeUpload(e.target.files?.[0])} />
              <button type="button" className={styles.resumeUploadBtn} disabled={resumeLoading} aria-busy={resumeLoading || undefined} onClick={() => resumeRef.current?.click()}>
                {resumeLoading && <ButtonSpinner />}
                {resumeLoading ? t.form.submitting : (parsedResume.fileName || t.form.resume.upload)}
              </button>
              {(parsedResume.skills.length > 0 || parsedResume.role || resumeNotice) && <div className={styles.resumeParsed} role="status">
                {parsedResume.role && <p>{t.form.resume.role}: <strong>{parsedResume.role}</strong></p>}
                <div className={styles.resumeParsedHeader}><span>{t.form.resume.parsed}</span><button type="button" onClick={clearParsedResume}>{t.form.resume.clear}</button></div>
                <div className={styles.tags}>{parsedResume.skills.map(skill => <span key={skill} className={styles.tag}>{skill}</span>)}</div>
                {parsedResume.skills.length > 0 && <p className={styles.hint}>{t.form.importReview}</p>}
                {!parsedResume.skills.length && <p>{resumeNotice || t.form.resume.empty}</p>}
              </div>}
            </section>

            <div className={styles.actions}>
            <button type="button" className={styles.resetButton} disabled={loading || resumeLoading} onClick={() => { setForm(DEFAULT); setIsDemo(false); setErrors({}); setSkillInput(''); setAcVisible(false); setAcIndex(-1); clearParsedResume() }}>{t.form.reset}</button>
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
          <a href="/#methodology">{t.review.dataTitle} →</a>
        </div>
        <ol className={styles.guideList}>{t.review.guideSteps.map((step, index) => <li key={step}>
          <span className={styles.guideStepNum}>{String(index + 1).padStart(2, '0')}</span>
          <span>{step}</span>
        </li>)}</ol>
      </section>
    </div>
  )
}
