// Runs practice queries in the browser on SQLite (sql.js) and checks them against the expected result.
// The rule mirrors backend/application/learning.py `matches`: same rows (in order only for ordered tasks),
// numbers to two decimals, text trimmed, column names ignored.

import { practiceWorker } from './practiceWorker'

// SQLite loads on the first query, in /sql/worker.js, so it never weighs on other pages.
const worker = practiceWorker('/sql/worker.js')

export const setSqlWorkerFactory = worker.setFactory
export const terminateSqlWorker = worker.terminate

// { columns, rows, total } of the last statement. Rejects with 'engine', 'timeout' or SQLite's own message.
export function runQuery(schema, query, options) {
  return worker.send({ schema, query }, options)
}

const normal = value => typeof value === 'number' ? Math.round(value * 100) / 100
  : typeof value === 'string' ? value.trim() : value
const key = row => JSON.stringify(row.map(normal))

// 'correct', or why not: 'columns', 'rows', 'order' (right rows, wrong order) or 'values'.
export function checkResult(expected, result, ordered) {
  if (result.rows.length && result.columns.length !== expected.columns) return 'columns'
  if (!result.rows.length && expected.rows.length) return 'rows'
  if ((result.total ?? result.rows.length) !== expected.rows.length) return 'rows'
  const want = expected.rows.map(key)
  const got = result.rows.map(key)
  const same = (a, b) => a.every((item, index) => item === b[index])
  if (ordered && same(got, want)) return 'correct'
  if (same([...got].sort(), [...want].sort())) return ordered ? 'order' : 'correct'
  return 'values'
}

// Table definitions without the data, for the "Training database" panel.
export function tableDefinitions(schema) {
  return schema.filter(statement => /^\s*CREATE\s+TABLE/i.test(statement))
    .map(statement => statement.replace(/\(\s*/, '(\n  ').replace(/,\s*(?![^()]*\))/g, ',\n  ').replace(/\s*\)\s*;?\s*$/, '\n)'))
}
