// Runs practice queries in the browser on SQLite (sql.js) and checks them against the expected result.
// The rule mirrors backend/application/learning.py `matches`: same rows (in order only for ordered tasks),
// numbers to two decimals, text trimmed, column names ignored.

let engine = null
const ENGINE = '/sqljs/'  // copied from the sql.js package by scripts/copy-sqljs.cjs

function loadScript(src) {
  return new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = src
    script.async = true
    script.onload = resolve
    script.onerror = () => reject(new Error('engine'))
    document.head.appendChild(script)
  })
}

// sql.js loads on the first query, so it never weighs on other pages.
export function loadEngine() {
  if (!engine) {
    engine = (window.initSqlJs ? Promise.resolve() : loadScript(`${ENGINE}sql-wasm.js`))
      .then(() => window.initSqlJs({ locateFile: file => `${ENGINE}${file}` }))
      .catch(error => { engine = null; throw error })
  }
  return engine
}

// Every run gets a fresh database, so a DELETE or DROP in one attempt cannot spoil the next.
export async function runQuery(schema, query) {
  const SQL = await loadEngine().catch(() => { throw new Error('engine') })
  const database = new SQL.Database()
  try {
    for (const statement of schema) database.run(statement)
    const results = database.exec(query)
    const last = results[results.length - 1]
    return last ? { columns: last.columns, rows: last.values } : { columns: [], rows: [] }
  } finally {
    database.close()
  }
}

const normal = value => typeof value === 'number' ? Math.round(value * 100) / 100
  : typeof value === 'string' ? value.trim() : value
const key = row => JSON.stringify(row.map(normal))

// 'correct', or why not: 'columns', 'rows', 'order' (right rows, wrong order) or 'values'.
export function checkResult(expected, result, ordered) {
  if (result.rows.length && result.columns.length !== expected.columns) return 'columns'
  if (!result.rows.length && expected.rows.length) return 'rows'
  if (result.rows.length !== expected.rows.length) return 'rows'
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
