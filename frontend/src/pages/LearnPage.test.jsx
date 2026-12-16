import React, { act } from 'react'
import { createRoot } from 'react-dom/client'
import { AppProvider } from '../context/AppContext'
import { translations } from '../i18n'
import * as api from '../utils/api'
import * as practice from '../utils/sqlPractice'
import LearnPage from './LearnPage'

jest.mock('../utils/api')
jest.mock('../utils/sqlPractice', () => ({ ...jest.requireActual('../utils/sqlPractice'), runQuery: jest.fn() }))

let root, container
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true
  localStorage.clear()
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
const render = async (lang = 'en') => act(async () => root.render(<AppProvider initialLanguage={lang}><LearnPage /></AppProvider>))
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
  expect(container.querySelector('h1').textContent).toBe(text.title)
  expect(container.textContent).toContain(text.progress(0, 1))
  expect(container.querySelector('#learn-topic').textContent).toBe('1. SELECT')
  const materials = [...container.querySelectorAll('ul li a')].map(link => link.getAttribute('href'))
  expect(materials).toEqual(['https://stepik.org/lesson/1/step/1', 'https://www.postgresql.org/docs/current/queries.html'])
  expect(container.textContent).toContain(text.signup)
  expect(container.querySelector('details pre').textContent).toContain('CREATE TABLE customers')
  expect(container.querySelector('details').textContent).not.toContain('INSERT')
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

  practice.runQuery.mockRejectedValueOnce(new Error('no such column: nam'))
  await act(async () => button(text.run).click())
  expect(container.textContent).toContain(text.error('no such column: nam'))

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
