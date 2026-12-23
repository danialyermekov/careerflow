import React, { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import { translations } from '../i18n'
import * as api from '../utils/api'
import * as practice from '../utils/sqlPractice'
import * as pyPractice from '../utils/pythonPractice'
import LearnPage from './LearnPage'

jest.mock('../utils/api')
jest.mock('../utils/sqlPractice', () => ({ ...jest.requireActual('../utils/sqlPractice'), runQuery: jest.fn() }))
jest.mock('../utils/pythonPractice', () => ({
  ...jest.requireActual('../utils/pythonPractice'),
  preloadPython: jest.fn(() => Promise.resolve(true)),
  runPythonTask: jest.fn(),
}))

let root, container
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  localStorage.clear()
  window.history.replaceState({}, '', '/learn')
  pyPractice.preloadPython.mockResolvedValue(true)
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
})
afterEach(() => { act(() => root.unmount()); container.remove(); jest.resetAllMocks() })

const plan = {
  skill: 'sql', title: 'SQL', intro: 'Intro from the plan.',
  dataset: { description: 'A small shop.', schema: ['CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT)', "INSERT INTO customers VALUES (1, 'Aigerim')"] },
  topics: [
    { id: 'select', title: 'SELECT', summary: 'Pick columns.', materials: [
      { title: 'Lesson', url: 'https://stepik.org/lesson/1/step/1', lang: 'ru', kind: 'lesson', source: 'Stepik', signup: true },
      { title: 'Docs', url: 'https://www.postgresql.org/docs/current/queries.html', lang: 'en', kind: 'docs', source: 'PostgreSQL' }],
      tasks: [{ id: 'names', prompt: 'List names.', ordered: true, expected: { columns: 1, rows: [['Aigerim']] } }] },
    { id: 'design', title: 'Keys', summary: 'Design.', materials: [{ title: 'Keys', url: 'https://example.org/keys', lang: 'en', kind: 'docs', source: 'Docs' }], tasks: [] },
  ],
}

const pythonPlan = {
  skill: 'python',
  title: 'Python',
  intro: 'Python intro from the plan.',
  dataset: {
    description: 'Sample files in folder.',
    files: { 'orders.csv': 'order_id,city,amount\n1,Almaty,15000\n' },
  },
  topics: [
    {
      id: 'variables-and-types',
      title: 'Variables and numbers',
      summary: 'Work with int and float.',
      materials: [{ title: 'Python Tutorial', url: 'https://docs.python.org/3/tutorial/introduction.html', lang: 'en', kind: 'docs', source: 'Python Docs' }],
      tasks: [
        {
          id: 'types-total-with-vat',
          prompt: 'Return price with VAT.',
          function: 'total_with_vat',
          starter: 'def total_with_vat(price, vat_percent=12):\n    pass\n',
          cases: [{ args: [10000], expected: 11200 }, { args: [35000, 0], expected: 35000 }],
        },
      ],
    },
  ],
}

const render = async (lang = 'en', props = {}) => act(async () => root.render(<AppProvider initialLanguage={lang}><LearnPage {...props} /></AppProvider>))
const button = label => [...container.querySelectorAll('button')].find(node => node.textContent.includes(label))
const type = async (field, value) => act(async () => {
  Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(field, value)
  field.dispatchEvent(new Event('input', { bubbles: true }))
})

test('shows topics, materials in order and the schema without data', async () => {
  api.getLearningPlan.mockResolvedValue(plan)
  await render('ru')
  const text = translations.ru.learn
  expect(api.getLearningPlan).toHaveBeenCalledWith('sql', 'ru')
  expect(pyPractice.preloadPython).not.toHaveBeenCalled()
  expect(container.querySelector('h1').textContent).toBe(text.title)
  expect(container.textContent).toContain(text.progress(0, 1))
  expect(container.querySelector('#learn-topic').textContent).toBe('1. SELECT')
  const materials = [...container.querySelectorAll('article ul li a')].map(link => link.getAttribute('href'))
  expect(materials).toEqual(['https://stepik.org/lesson/1/step/1', 'https://www.postgresql.org/docs/current/queries.html'])
  expect(container.textContent).toContain(text.signup)
  expect(container.querySelector('.database pre').textContent).toContain('CREATE TABLE customers')
  expect(container.querySelector('.database').textContent).not.toContain('INSERT')
  await act(async () => button(text.next).click())
  expect(container.querySelector('#learn-topic').textContent).toBe('2. Keys')
  expect(container.textContent).toContain(text.noTasks)
})

test('checks a query, explains a wrong answer and remembers a solved task', async () => {
  api.getLearningPlan.mockResolvedValue(plan)
  await render()
  const text = translations.en.learn
  const editor = container.querySelector('textarea')
  practice.runQuery.mockResolvedValueOnce({ columns: ['name'], rows: [['Aigerim'], ['Askar']] })
  await type(editor, 'SELECT name FROM customers')
  await act(async () => button(text.run).click())
  expect(practice.runQuery).toHaveBeenCalledWith(plan.dataset.schema, 'SELECT name FROM customers')
  expect(container.textContent).toContain(text.verdict.rows(2, 1))
  expect(container.querySelectorAll('table tbody tr')).toHaveLength(2)

  practice.runQuery.mockRejectedValueOnce(Object.assign(new Error('no such column: nam'), { query: true }))
  await act(async () => button(text.run).click())
  expect(container.textContent).toContain(text.error('no such column: nam'))

  practice.runQuery.mockRejectedValueOnce(new Error('timeout'))
  await act(async () => button(text.run).click())
  expect(container.textContent).toContain(text.timeout(3))

  practice.runQuery.mockResolvedValueOnce({ columns: ['name'], rows: [['Aigerim']] })
  await act(async () => editor.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', ctrlKey: true, bubbles: true })))
  expect(container.textContent).toContain(text.correct)
  expect(container.textContent).toContain(text.progress(1, 1))
  const saved = JSON.parse(localStorage.getItem('careerflow-learn-sql'))
  expect(saved.solved).toEqual(['names'])
  expect(saved.drafts.names).toBe('SELECT name FROM customers')
})

test('reports a failed plan load and retries', async () => {
  api.getLearningPlan.mockRejectedValueOnce(new Error('down')).mockResolvedValue(plan)
  await render()
  expect(container.querySelector('[role="alert"]').textContent).toContain(translations.en.learn.loadError)
  await act(async () => container.querySelector('[role="alert"] button').click())
  expect(container.querySelector('#learn-topic')).not.toBeNull()
})

test('runs Python tasks, displays print output, handles timeouts, and isolates progress from SQL', async () => {
  localStorage.setItem('careerflow-learn-sql', JSON.stringify({ solved: ['names'], topic: 'select', drafts: {} }))
  api.getLearningPlan.mockImplementation(skill => Promise.resolve(skill === 'python' ? pythonPlan : plan))

  await render('en')
  const pyLink = [...container.querySelectorAll('nav a')].find(a => a.getAttribute('href') === '/learn/python')
  await act(async () => pyLink.click())

  expect(window.location.pathname).toBe('/learn/python')
  expect(api.getLearningPlan).toHaveBeenCalledWith('python', 'en')
  expect(pyPractice.preloadPython).toHaveBeenCalled()

  const text = translations.en.learn
  expect(container.querySelector('h1').textContent).toBe(text.python.title)
  expect(container.textContent).toContain(text.progress(0, 1))
  expect(container.querySelector('.database').textContent).toContain('orders.csv')

  const editor = container.querySelector('textarea')
  expect(editor.value).toContain('def total_with_vat')

  // Wrong answer + captured print() output
  pyPractice.runPythonTask.mockResolvedValueOnce({
    status: 'wrong',
    verdict: 'mismatch',
    passed: 1,
    total: 2,
    call: 'total_with_vat(35000, 0)',
    got: '39200',
    expected: '35000',
    stdout: 'debug price=35000\n',
  })
  await type(editor, 'def total_with_vat(price, vat_percent=12):\n    print("debug")\n    return round(price * 1.12)\n')
  await act(async () => button(text.run).click())
  expect(container.textContent).toContain('Passed 1 of 2 checks')
  expect(container.textContent).toContain('debug price=35000')

  // Infinite loop timeout
  pyPractice.runPythonTask.mockRejectedValueOnce(new Error('timeout'))
  await act(async () => button(text.run).click())
  expect(container.textContent).toContain(text.python.timeout(3))

  // Correct solution saves to careerflow-learn-python without touching careerflow-learn-sql
  pyPractice.runPythonTask.mockResolvedValueOnce({
    status: 'correct',
    verdict: 'correct',
    passed: 2,
    total: 2,
    stdout: 'done\n',
  })
  await act(async () => editor.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', ctrlKey: true, bubbles: true })))
  expect(container.textContent).toContain(text.correct)
  expect(container.textContent).toContain(text.python.passedAll(2))
  expect(container.textContent).toContain('done')

  const pySaved = JSON.parse(localStorage.getItem('careerflow-learn-python'))
  const sqlSaved = JSON.parse(localStorage.getItem('careerflow-learn-sql'))
  expect(pySaved.solved).toEqual(['types-total-with-vat'])
  expect(sqlSaved.solved).toEqual(['names'])
})

test('shows table schema beside SQL tasks, toggles hints, and unlocks Show solution after one attempt', async () => {
  const planWithHint = {
    ...plan,
    topics: [
      { ...plan.topics[0], tasks: [{ ...plan.topics[0].tasks[0], hint: 'Select name from customers.' }] },
      plan.topics[1],
    ],
  }
  api.getLearningPlan.mockResolvedValue(planWithHint)
  api.getLearningTaskSolution.mockResolvedValue({ task_id: 'names', solution: 'SELECT name FROM customers;' })
  await render('ru')
  const text = translations.ru.learn

  // Table schema is rendered inside the tasks section, open by default.
  const tasksSection = container.querySelector('section[aria-labelledby="learn-tasks"]')
  const schemaPanel = tasksSection.querySelector('.database')
  expect(schemaPanel).not.toBeNull()
  expect(schemaPanel.querySelector('button').getAttribute('aria-expanded')).toBe('true')
  expect(schemaPanel.textContent).toContain('CREATE TABLE customers')

  // Hint toggles open/closed.
  const hintBtn = button(text.hint)
  expect(container.textContent).not.toContain('Select name from customers.')
  await act(async () => hintBtn.click())
  expect(container.textContent).toContain('Select name from customers.')

  // Show solution is locked before the first attempt.
  const solBtn = button(text.showSolution)
  expect(solBtn.disabled).toBe(true)
  expect(api.getLearningTaskSolution).not.toHaveBeenCalled()

  // One attempt unlocks Show solution and loads the reference solution on click.
  practice.runQuery.mockResolvedValueOnce({ columns: ['name'], rows: [['Wrong']] })
  await act(async () => button(text.run).click())
  expect(solBtn.disabled).toBe(false)
  await act(async () => solBtn.click())
  expect(api.getLearningTaskSolution).toHaveBeenCalledWith('sql', 'names')
  expect(container.textContent).toContain('SELECT name FROM customers;')
})

test('Python tasks support hints and unlock Show solution after one attempt', async () => {
  const pyWithHint = {
    ...pythonPlan,
    topics: [{
      ...pythonPlan.topics[0],
      tasks: [{ ...pythonPlan.topics[0].tasks[0], hint: 'Multiply by (1 + vat_percent / 100).' }],
    }],
  }
  api.getLearningPlan.mockResolvedValue(pyWithHint)
  api.getLearningTaskSolution.mockResolvedValue({ task_id: 'types-total-with-vat', solution: 'def total_with_vat(price, vat_percent=12):\n    return round(price * (1 + vat_percent / 100))\n' })
  await render('en', { skill: 'python' })
  const text = translations.en.learn

  await act(async () => button(text.hint).click())
  expect(container.textContent).toContain('Multiply by (1 + vat_percent / 100).')

  const solBtn = button(text.showSolution)
  expect(solBtn.disabled).toBe(true)
  pyPractice.runPythonTask.mockResolvedValueOnce({ status: 'wrong', verdict: 'mismatch', passed: 0, total: 2, call: 'total_with_vat(10000)', got: 'None', expected: '11200', stdout: '' })
  await act(async () => button(text.run).click())
  expect(solBtn.disabled).toBe(false)
  await act(async () => solBtn.click())
  expect(api.getLearningTaskSolution).toHaveBeenCalledWith('python', 'types-total-with-vat')
  expect(container.textContent).toContain('return round(price * (1 + vat_percent / 100))')
})
