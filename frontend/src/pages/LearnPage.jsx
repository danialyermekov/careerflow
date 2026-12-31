import { useEffect, useMemo, useRef, useState } from 'react'
import { useApp } from '../context/AppContext'
import { getLearningPlan, getLearningTaskSolution } from '../utils/api'
import { checkResult, runQuery, tableDefinitions } from '../utils/sqlPractice'
import { DEFAULT_TIMEOUT_MS, preloadPython, runPythonTask } from '../utils/pythonPractice'
import { track } from '../utils/usage'
import { practiceStorageKey as storageKey } from '../utils/practiceProgress'
import { SkeletonCards } from '../components/Skeleton'
import { ErrorState } from '../components/DataState'
import styles from './LearnPage.module.css'

const SKILLS = [
  { id: 'sql', href: '/learn' },
  { id: 'python', href: '/learn/python' },
]
const MAX_ROWS = 20

function skillFromLocation(skillProp, pageProp) {
  if (skillProp === 'python' || skillProp === 'sql') return skillProp
  if (pageProp === 'learn/python') return 'python'
  if (typeof window !== 'undefined') {
    const path = String(window.location.pathname || '').replace(/^\/+|\/+$/g, '')
    if (path === 'learn/python') return 'python'
    const param = new URLSearchParams(window.location.search).get('skill')
    if (param === 'python') return 'python'
  }
  return 'sql'
}

function loadProgress(skill) {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey(skill)) || '{}')
    return {
      skill,
      solved: Array.isArray(saved.solved) ? saved.solved : [],
      topic: typeof saved.topic === 'string' ? saved.topic : null,
      drafts: saved.drafts && typeof saved.drafts === 'object' ? saved.drafts : {},
    }
  } catch {
    return { skill, solved: [], topic: null, drafts: {} }
  }
}

// Practice for SQL or Python: ordered topics with free materials and tasks checked right in the browser.
export default function LearnPage({ skill: skillProp, page }) {
  const { t, lang, link } = useApp()
  const text = t.learn
  const [urlSkill, setUrlSkill] = useState(() => skillFromLocation(skillProp, page))
  const skill = skillProp === 'python' || skillProp === 'sql'
    ? skillProp
    : page === 'learn/python' ? 'python' : urlSkill

  const [plan, setPlan] = useState({ status: 'loading' })
  const [schemaOpen, setSchemaOpen] = useState(true)
  const [filesOpen, setFilesOpen] = useState(true)
  const [attempt, setAttempt] = useState(0)
  const [progress, setProgress] = useState(() => loadProgress(skill))
  const headingRef = useRef(null)

  useEffect(() => {
    if (skillProp || page) return undefined
    const sync = () => setUrlSkill(skillFromLocation())
    window.addEventListener('popstate', sync)
    return () => window.removeEventListener('popstate', sync)
  }, [skillProp, page])

  useEffect(() => {
    setProgress(current => (current.skill === skill ? current : loadProgress(skill)))
  }, [skill])

  useEffect(() => {
    let active = true
    setPlan({ status: 'loading' })
    getLearningPlan(skill, lang).then(data => active && setPlan({ status: 'done', data }))
      .catch(() => active && setPlan({ status: 'error' }))
    return () => { active = false }
  }, [skill, lang, attempt])

  useEffect(() => {
    if (progress.skill !== skill) return
    const { solved, topic, drafts } = progress
    try {
      const stored = loadProgress(skill)
      const mergedSolved = [...new Set([...stored.solved, ...solved])]
      const mergedDrafts = { ...stored.drafts, ...drafts }
      localStorage.setItem(storageKey(skill), JSON.stringify({ solved: mergedSolved, topic, drafts: mergedDrafts }))
    } catch { /* storage may be unavailable */ }
  }, [skill, progress])

  const activeProgress = progress.skill === skill ? progress : loadProgress(skill)
  const data = plan.status === 'done' && plan.data?.skill === skill ? plan.data : null
  const topics = useMemo(() => data?.topics || [], [data])
  const allTasks = topics.flatMap(item => item.tasks)
  const solved = new Set(activeProgress.solved)
  const topic = topics.find(item => item.id === activeProgress.topic) || topics[0]
  const index = topic ? topics.indexOf(topic) : -1

  useEffect(() => {
    if (skill !== 'python') return
    const packages = [...new Set((topic?.tasks || []).flatMap(task => task.packages || []))]
    preloadPython(packages)
  }, [skill, topic])

  const switchSkill = (event, target) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) return
    event.preventDefault()
    if (target.id === skill) return
    window.history.pushState({}, '', link(target.href))
    setUrlSkill(target.id)
    window.dispatchEvent(new PopStateEvent('popstate'))
  }

  const openTopic = id => {
    setProgress(state => ({ ...(state.skill === skill ? state : loadProgress(skill)), topic: id }))
    headingRef.current?.scrollIntoView?.({ block: 'start' })
    headingRef.current?.focus({ preventScroll: true })
  }
  const markSolved = id => {
    if (solved.has(id)) return
    setProgress(state => {
      const base = state.skill === skill ? state : loadProgress(skill)
      return base.solved.includes(id) ? base : { ...base, solved: [...base.solved, id] }
    })
    track('task_solved', 'learn', `${skill}:${id}`)
  }
  const saveDraft = (id, value) => setProgress(state => {
    const base = state.skill === skill ? state : loadProgress(skill)
    return { ...base, drafts: { ...base.drafts, [id]: value } }
  })
  const done = allTasks.filter(task => solved.has(task.id)).length
  const isPython = skill === 'python'
  const title = isPython ? text.python.title : text.title
  const subtitle = isPython ? text.python.subtitle : text.subtitle
  const privacy = isPython ? text.python.privacy : text.privacy

  return <main id="main" className={styles.page}>
    <header className={styles.header}>
      <p className={styles.eyebrow}>{text.eyebrow}</p>
      <nav className={styles.skillSwitch} aria-label={text.skillNav}>
        {SKILLS.map(item => <a key={item.id} href={link(item.href)}
          aria-current={item.id === skill ? 'page' : undefined}
          onClick={event => switchSkill(event, item)}>
          {text.skills[item.id]}
        </a>)}
      </nav>
      <h1>{title}</h1>
      <p>{data?.intro || subtitle}</p>
      {data && <div className={styles.progress}>
        <span>{text.progress(done, allTasks.length)}</span>
        <span className={styles.meter} aria-hidden="true"><i style={{ width: `${allTasks.length ? done / allTasks.length * 100 : 0}%` }} /></span>
      </div>}
    </header>

    {plan.status === 'loading' && <SkeletonCards count={3} rows={3} label={t.shell.loading} />}
    {plan.status === 'error' && <ErrorState message={text.loadError} retryLabel={t.product.retry} onRetry={() => setAttempt(n => n + 1)} />}

    {topic && <div className={styles.layout}>
      <nav className={styles.topics} aria-label={text.topics}>
        <h2>{text.topics}</h2>
        <ol>{topics.map((item, position) => {
          const solvedHere = item.tasks.filter(task => solved.has(task.id)).length
          const complete = item.tasks.length > 0 && solvedHere === item.tasks.length
          return <li key={item.id}>
            <button type="button" aria-current={item.id === topic.id ? 'step' : undefined} data-complete={complete || undefined}
              onClick={() => openTopic(item.id)}>
              <span className={styles.topicNumber} aria-hidden="true">{complete ? '✓' : position + 1}</span>
              <span className={styles.topicName}>{item.title}</span>
              {item.tasks.length > 0 && <span className={styles.topicCount}>{text.topicTasks(solvedHere, item.tasks.length)}</span>}
            </button>
          </li>
        })}</ol>
      </nav>

      <article className={styles.topic} aria-labelledby="learn-topic">
        <header>
          <h2 id="learn-topic" ref={headingRef} tabIndex={-1}>{index + 1}. {topic.title}</h2>
          <p>{topic.summary}</p>
        </header>

        <section aria-labelledby="learn-materials">
          <h3 id="learn-materials">{text.materials}</h3>
          <ul className={styles.materials}>{topic.materials.map(item => <li key={item.url}>
            <a href={item.url} target="_blank" rel="noopener noreferrer">{item.title}</a>
            <span>{item.source} · {text.kinds[item.kind] || item.kind} · {text.langs[item.lang] || item.lang}{item.signup && <> · {text.signup}</>}</span>
          </li>)}</ul>
        </section>

        <section aria-labelledby="learn-tasks">
          <h3 id="learn-tasks">{text.tasks}</h3>
          {data?.dataset?.schema && <section className={styles.database} aria-label={`${text.database} · ${text.tables}`}>
            <div className={styles.databaseHead}>
              <span className={styles.databaseTitle}>{text.database} · {text.tables}</span>
              <button type="button" className={styles.databaseToggle} aria-expanded={schemaOpen} onClick={() => setSchemaOpen(open => !open)}>
                {schemaOpen ? '−' : '+'}
              </button>
            </div>
            {schemaOpen && <div className={styles.databaseBody}>
              <p>{data.dataset.description}</p>
              {tableDefinitions(data.dataset.schema).map(definition => <pre key={definition} tabIndex={0}><code>{definition}</code></pre>)}
            </div>}
          </section>}
          {data?.dataset?.files && Object.keys(data.dataset.files).length > 0 && <section className={styles.database} aria-label={text.python.sampleFiles}>
            <div className={styles.databaseHead}>
              <span className={styles.databaseTitle}>{text.python.sampleFiles}</span>
              <button type="button" className={styles.databaseToggle} aria-expanded={filesOpen} onClick={() => setFilesOpen(open => !open)}>
                {filesOpen ? '−' : '+'}
              </button>
            </div>
            {filesOpen && <div className={styles.databaseBody}>
              <p>{data.dataset.description}</p>
              {Object.entries(data.dataset.files).map(([filename, content]) => <div key={filename}>
                <h4>{filename}</h4>
                <pre tabIndex={0}><code>{content}</code></pre>
              </div>)}
            </div>}
          </section>}
          {topic.tasks.length ? topic.tasks.map((task, position) => isPython
            ? <PythonTask key={task.id} task={task} number={position + 1} topicSummary={topic.summary}
                datasetFiles={data.dataset?.files} solved={solved.has(task.id)} draft={activeProgress.drafts[task.id]}
                onDraft={value => saveDraft(task.id, value)} onSolved={() => markSolved(task.id)} text={text} />
            : <SqlTask key={task.id} task={task} number={position + 1} topicSummary={topic.summary}
                schema={data.dataset.schema} solved={solved.has(task.id)} draft={activeProgress.drafts[task.id]}
                onDraft={value => saveDraft(task.id, value)} onSolved={() => markSolved(task.id)} text={text} />)
            : <p className={styles.muted}>{text.noTasks}</p>}
        </section>

        <div className={styles.pager}>
          {index > 0 && <button type="button" onClick={() => openTopic(topics[index - 1].id)}>← {text.previous}</button>}
          {index < topics.length - 1 && <button type="button" className={styles.primary} onClick={() => openTopic(topics[index + 1].id)}>{text.next} →</button>}
        </div>
      </article>
    </div>}

    <p className={styles.muted}>{privacy} <a href={link('/#profile')}>{t.shell.marketPage.ctaButton} →</a></p>
  </main>
}

function useTaskHelp(skill, task, solved) {
  const [hintOpen, setHintOpen] = useState(false)
  const [attempts, setAttempts] = useState(0)
  const [solutionOpen, setSolutionOpen] = useState(false)
  const [solution, setSolution] = useState({ status: task.solution ? 'done' : 'idle', code: task.solution || '' })
  const canReveal = attempts > 0 || solved

  const toggleSolution = async () => {
    if (!canReveal) return
    if (solutionOpen) {
      setSolutionOpen(false)
      return
    }
    setSolutionOpen(true)
    if (solution.status === 'done' || solution.status === 'loading') return
    setSolution({ status: 'loading', code: '' })
    try {
      const data = await getLearningTaskSolution(skill, task.id)
      setSolution({ status: 'done', code: data.solution || '' })
    } catch {
      setSolution({ status: 'error', code: '' })
    }
  }

  return {
    hintOpen,
    toggleHint: () => setHintOpen(open => !open),
    recordAttempt: () => setAttempts(count => count + 1),
    canReveal,
    solutionOpen,
    solution,
    toggleSolution,
  }
}

function SqlTask({ task, number, topicSummary, schema, solved, draft, onDraft, onSolved, text }) {
  const [query, setQuery] = useState(draft ?? 'SELECT ')
  const [state, setState] = useState({ status: solved ? 'solved' : 'idle' })
  const help = useTaskHelp('sql', task, solved)
  const hintText = task.hint || topicSummary
  const run = async () => {
    if (!query.trim() || state.status === 'running') return
    help.recordAttempt()
    setState({ status: 'running' })
    let result
    try {
      result = await runQuery(schema, query)
    } catch (error) {
      setState({ status: 'error', message: error?.query ? text.error(error.message)
        : error?.message === 'timeout' ? text.timeout(Math.round(DEFAULT_TIMEOUT_MS / 1000)) : text.engineError })
      return
    }
    const verdict = checkResult(task.expected, result, task.ordered)
    setState({ status: verdict === 'correct' ? 'correct' : 'wrong', verdict, result })
    if (verdict === 'correct') onSolved()
  }
  const id = `task-${task.id}`
  const { verdict, result } = state
  const message = state.status === 'wrong' && (verdict === 'columns' ? text.verdict.columns(result.columns.length, task.expected.columns)
    : verdict === 'rows' ? text.verdict.rows(result.total ?? result.rows.length, task.expected.rows.length) : text.verdict[verdict])
  return <div className={styles.task} data-solved={solved || undefined}>
    <div className={styles.taskHead}>
      <h4 id={`${id}-title`}>{text.task(number)}</h4>
      {solved && <span className={styles.badge}>✓ {text.solved}</span>}
    </div>
    <p>{task.prompt}</p>
    <textarea className={styles.editor} aria-label={text.editor(number)} aria-describedby={`${id}-hint`} value={query} spellCheck={false}
      rows={Math.min(12, Math.max(4, query.split('\n').length + 1))}
      onChange={event => { setQuery(event.target.value); onDraft(event.target.value) }}
      onKeyDown={event => { if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') { event.preventDefault(); run() } }} />
    <div className={styles.taskActions}>
      <button type="button" className={styles.primary} onClick={run} disabled={state.status === 'running'}>
        {state.status === 'running' ? text.running : text.run}</button>
      {hintText && <button type="button" onClick={help.toggleHint} aria-expanded={help.hintOpen}>
        {help.hintOpen ? text.hideHint : text.hint}</button>}
      <button type="button" onClick={help.toggleSolution} disabled={!help.canReveal}
        title={!help.canReveal ? text.solutionAfterAttempt : undefined} aria-expanded={help.solutionOpen}>
        {help.solutionOpen ? text.hideSolution : text.showSolution}</button>
      <span id={`${id}-hint`} className={`${styles.muted} ${styles.shortcut}`}>{text.shortcut}</span>
    </div>
    {help.hintOpen && hintText && <p className={styles.hintBox}>{hintText}</p>}
    {help.solutionOpen && <div className={styles.solutionBox}>
      <span className={styles.outputLabel}>{text.solutionTitle}</span>
      {help.solution.status === 'loading' && <p className={styles.muted}>{text.running}</p>}
      {help.solution.status === 'error' && <p className={styles.wrong}>{text.solutionError}</p>}
      {help.solution.status === 'done' && <pre tabIndex={0}><code>{help.solution.code}</code></pre>}
    </div>}
    <div aria-live="polite">
      {state.status === 'correct' && <p className={styles.correct}>{text.correct}</p>}
      {state.status === 'wrong' && <p className={styles.wrong}>{message}</p>}
      {state.status === 'error' && <p className={styles.wrong}>{state.message}</p>}
    </div>
    {result && (result.rows.length ? <ResultTable result={result} text={text} /> : <p className={styles.muted}>{text.noRows}</p>)}
  </div>
}

function PythonTask({ task, number, topicSummary, datasetFiles, solved, draft, onDraft, onSolved, text }) {
  const starter = task.starter || ''
  const [code, setCode] = useState(draft ?? starter)
  const [state, setState] = useState({ status: solved ? 'solved' : 'idle' })
  const help = useTaskHelp('python', task, solved)
  const hintText = task.hint || topicSummary
  const pyText = text.python
  const busy = state.status === 'loading' || state.status === 'running'

  const run = async () => {
    if (!code.trim() || busy) return
    help.recordAttempt()
    setState({ status: 'loading' })
    let result
    try {
      result = await runPythonTask({
        code,
        task,
        datasetFiles,
        onRunning: () => setState(prev => (prev.status === 'loading' ? { status: 'running' } : prev)),
      })
    } catch (error) {
      const msg = error?.message === 'timeout'
        ? pyText.timeout(Math.round(DEFAULT_TIMEOUT_MS / 1000))
        : error?.message === 'engine'
          ? pyText.engineError
          : pyText.error(error?.message || '')
      setState({ status: 'error', message: msg })
      return
    }
    if (result.status === 'error') {
      setState({ status: 'error', message: pyText.error(result.error || ''), stdout: result.stdout })
      return
    }
    if (result.status === 'correct') {
      setState({ status: 'correct', result, stdout: result.stdout })
      onSolved()
      return
    }
    const message = result.verdict === 'missing_function'
      ? pyText.missingFunction(result.functionName || task.function)
      : result.verdict === 'return_none'
        ? pyText.returnedNone(result.passed, result.total, result.call, result.expected)
        : pyText.mismatch(result.passed, result.total, result.call, result.got, result.expected)
    setState({ status: 'wrong', message, result, stdout: result.stdout })
  }

  const reset = () => {
    setCode(starter)
    onDraft(starter)
  }

  const id = `task-${task.id}`
  const buttonLabel = state.status === 'loading' ? pyText.loadingEngine : state.status === 'running' ? text.running : text.run

  return <div className={styles.task} data-solved={solved || undefined}>
    <div className={styles.taskHead}>
      <h4 id={`${id}-title`}>{text.task(number)}</h4>
      {solved && <span className={styles.badge}>✓ {text.solved}</span>}
    </div>
    <p>{task.prompt}</p>
    <textarea className={styles.editor} aria-label={pyText.editor(number)} aria-describedby={`${id}-hint`} value={code} spellCheck={false}
      rows={Math.min(16, Math.max(5, code.split('\n').length + 1))}
      onChange={event => { setCode(event.target.value); onDraft(event.target.value) }}
      onKeyDown={event => { if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') { event.preventDefault(); run() } }} />
    <div className={styles.taskActions}>
      <button type="button" className={styles.primary} onClick={run} disabled={busy}>{buttonLabel}</button>
      {code !== starter && <button type="button" onClick={reset} disabled={busy}>{pyText.reset}</button>}
      {hintText && <button type="button" onClick={help.toggleHint} aria-expanded={help.hintOpen}>
        {help.hintOpen ? text.hideHint : text.hint}</button>}
      <button type="button" onClick={help.toggleSolution} disabled={!help.canReveal}
        title={!help.canReveal ? text.solutionAfterAttempt : undefined} aria-expanded={help.solutionOpen}>
        {help.solutionOpen ? text.hideSolution : text.showSolution}</button>
      <span id={`${id}-hint`} className={`${styles.muted} ${styles.shortcut}`}>{pyText.shortcut}</span>
    </div>
    {help.hintOpen && hintText && <p className={styles.hintBox}>{hintText}</p>}
    {help.solutionOpen && <div className={styles.solutionBox}>
      <span className={styles.outputLabel}>{text.solutionTitle}</span>
      {help.solution.status === 'loading' && <p className={styles.muted}>{text.running}</p>}
      {help.solution.status === 'error' && <p className={styles.wrong}>{text.solutionError}</p>}
      {help.solution.status === 'done' && <pre tabIndex={0}><code>{help.solution.code}</code></pre>}
    </div>}
    <div aria-live="polite">
      {state.status === 'correct' && <p className={styles.correct}>{text.correct} {pyText.passedAll(state.result.total)}</p>}
      {state.status === 'wrong' && <p className={styles.wrong}>{state.message}</p>}
      {state.status === 'error' && <p className={styles.wrong}>{state.message}</p>}
    </div>
    {Boolean(state.stdout) && <div className={styles.output}>
      <span className={styles.outputLabel}>{pyText.stdout}</span>
      <pre tabIndex={0}><code>{state.stdout}</code></pre>
    </div>}
  </div>
}

function ResultTable({ result, text }) {
  const rows = result.rows.slice(0, MAX_ROWS)
  return <div className={styles.result}>
    <table>
      <thead><tr>{result.columns.map((column, position) => <th key={`${column}-${position}`} scope="col">{column}</th>)}</tr></thead>
      <tbody>{rows.map((row, position) => <tr key={position}>{row.map((value, cell) => <td key={cell}>{value === null ? 'NULL' : String(value)}</td>)}</tr>)}</tbody>
    </table>
    {result.rows.length > MAX_ROWS && <p className={styles.muted}>{text.rowsShown(MAX_ROWS, result.rows.length)}</p>}
  </div>
}
