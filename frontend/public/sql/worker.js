/* eslint-disable no-restricted-globals */
// Web Worker that runs SQL practice queries on SQLite (sql.js, copied to /sqljs/ by scripts/copy-sqljs.cjs), so a
// query that never ends can be stopped by terminating the worker instead of freezing the tab.
// Messages mirror /python/worker.js: started, then result or query_error; engine_error when SQLite cannot load.

const ENGINE = '/sqljs/'
const MAX_ROWS = 1000 // more would only be sent across to be counted as wrong
let engine = null

function loadEngine() {
  if (!engine) {
    engine = Promise.resolve()
      .then(() => { if (!self.initSqlJs) importScripts(`${ENGINE}sql-wasm.js`) })
      .then(() => self.initSqlJs({ locateFile: file => `${ENGINE}${file}` }))
      .catch(error => { engine = null; throw error })
  }
  return engine
}

self.onmessage = async event => {
  const { id, schema, query } = event.data || {}
  let SQL
  try { SQL = await loadEngine() } catch { self.postMessage({ id, type: 'engine_error' }); return }
  // Every run gets a fresh database, so a DELETE or DROP in one attempt cannot spoil the next.
  const database = new SQL.Database()
  try {
    for (const statement of schema) database.run(statement)
    self.postMessage({ id, type: 'started' })
    const results = database.exec(query)
    const last = results[results.length - 1]
    const rows = last ? last.values : []
    self.postMessage({ id, type: 'result', result: {
      columns: last ? last.columns : [], rows: rows.slice(0, MAX_ROWS), total: rows.length,
    } })
  } catch (error) {
    self.postMessage({ id, type: 'query_error', message: String((error && error.message) || error) })
  } finally {
    database.close()
  }
}
