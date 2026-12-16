import { useEffect, useMemo, useRef, useState } from 'react'
import { useApp } from '../context/AppContext'
import { getLearningPlan } from '../utils/api'
import { checkResult, runQuery, tableDefinitions } from '../utils/sqlPractice'
import { track } from '../utils/usage'
import { SkeletonCards } from '../components/Skeleton'
import { ErrorState } from '../components/DataState'
import styles from './LearnPage.module.css'

const SKILL = 'sql'
const STORAGE = 'careerflow-learn-sql'
const MAX_ROWS = 20

function loadProgress() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE) || '{}')
    return { solved: Array.isArray(saved.solved) ? saved.solved : [], topic: typeof saved.topic === 'string' ? saved.topic : null,
      drafts: saved.drafts && typeof saved.drafts === 'object' ? saved.drafts : {} }
  } catch {
    return { solved: [], topic: null, drafts: {} }
  }
}

// Practice for one skill: ordered topics with free materials and tasks checked in the browser.
export default function LearnPage() {
  const { t, lang } = useApp()
  const text = t.learn
  const [plan, setPlan] = useState({ status: 'loading' })
  const [attempt, setAttempt] = useState(0)
  const [progress, setProgress] = useState(loadProgress)
  const headingRef = useRef(null)

  useEffect(() => {
    let active = true
    setPlan({ status: 'loading' })
    getLearningPlan(SKILL, lang).then(data => active && setPlan({ status: 'done', data }))
      .catch(() => active && setPlan({ status: 'error' }))
    return () => { active = false }
  }, [lang, attempt])

  useEffect(() => {
    try { localStorage.setItem(STORAGE, JSON.stringify(progress)) } catch { /* storage may be unavailable */ }
  }, [progress])

  const data = plan.status === 'done' ? plan.data : null
  const topics = useMemo(() => data?.topics || [], [data])
  const allTasks = topics.flatMap(topic => topic.tasks)
  const solved = new Set(progress.solved)
  const topic = topics.find(item => item.id === progress.topic) || topics[0]
  const index = topic ? topics.indexOf(topic) : -1
  const openTopic = id => {
    setProgress(state => ({ ...state, topic: id }))
    headingRef.current?.scrollIntoView?.({ block: 'start' })
    headingRef.current?.focus({ preventScroll: true })
  }
  const markSolved = id => {
    if (solved.has(id)) return
    setProgress(state => ({ ...state, solved: [...state.solved, id] }))
    track('task_solved', 'learn', `${SKILL}:${id}`)
  }
  const saveDraft = (id, value) => setProgress(state => ({ ...state, drafts: { ...state.drafts, [id]: value } }))
  const done = allTasks.filter(task => solved.has(task.id)).length

  return <main className={styles.page}>
    <header className={styles.header}>
      <p className={styles.eyebrow}>{text.eyebrow}</p>
      <h1>{text.title}</h1>
      <p>{data?.intro || text.subtitle}</p>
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
          {topic.tasks.length ? topic.tasks.map((task, position) => <Task key={task.id} task={task} number={position + 1}
            schema={data.dataset.schema} solved={solved.has(task.id)} draft={progress.drafts[task.id]}
            onDraft={value => saveDraft(task.id, value)} onSolved={() => markSolved(task.id)} text={text} />)
            : <p className={styles.muted}>{text.noTasks}</p>}
        </section>

        <div className={styles.pager}>
          {index > 0 && <button type="button" onClick={() => openTopic(topics[index - 1].id)}>← {text.previous}</button>}
          {index < topics.length - 1 && <button type="button" className={styles.primary} onClick={() => openTopic(topics[index + 1].id)}>{text.next} →</button>}
        </div>
      </article>
    </div>}

    {data && <details className={styles.database}>
      <summary>{text.database}</summary>
      <p>{data.dataset.description}</p>
      <h3>{text.tables}</h3>
      {tableDefinitions(data.dataset.schema).map(definition => <pre key={definition}><code>{definition}</code></pre>)}
    </details>}
    <p className={styles.muted}>{text.privacy} <a href="/#profile">{t.shell.marketPage.ctaButton} →</a></p>
  </main>
}

function Task({ task, number, schema, solved, draft, onDraft, onSolved, text }) {
  const [query, setQuery] = useState(draft ?? 'SELECT ')
  const [state, setState] = useState({ status: solved ? 'solved' : 'idle' })
  const run = async () => {
    if (!query.trim() || state.status === 'running') return
    setState({ status: 'running' })
    let result
    try {
      result = await runQuery(schema, query)
    } catch (error) {
      setState({ status: 'error', message: error?.message === 'engine' ? text.engineError : text.error(error?.message || '') })
      return
    }
    const verdict = checkResult(task.expected, result, task.ordered)
    setState({ status: verdict === 'correct' ? 'correct' : 'wrong', verdict, result })
    if (verdict === 'correct') onSolved()
  }
  const id = `task-${task.id}`
  const { verdict, result } = state
  const message = state.status === 'wrong' && (verdict === 'columns' ? text.verdict.columns(result.columns.length, task.expected.columns)
    : verdict === 'rows' ? text.verdict.rows(result.rows.length, task.expected.rows.length) : text.verdict[verdict])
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
      <span id={`${id}-hint`} className={styles.muted}>{text.shortcut}</span>
    </div>
    <div aria-live="polite">
      {state.status === 'correct' && <p className={styles.correct}>{text.correct}</p>}
      {state.status === 'wrong' && <p className={styles.wrong}>{message}</p>}
      {state.status === 'error' && <p className={styles.wrong}>{state.message}</p>}
    </div>
    {result && (result.rows.length ? <ResultTable result={result} text={text} /> : <p className={styles.muted}>{text.noRows}</p>)}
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
