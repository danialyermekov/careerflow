import { checkResult, runQuery, setSqlWorkerFactory, tableDefinitions, terminateSqlWorker } from './sqlPractice'

afterEach(() => { terminateSqlWorker() })

const expected = { columns: 2, rows: [['Almaty', 4], ['Astana', 3]] }
const result = rows => ({ columns: ['city', 'n'], rows })

test('matches rows like the server rule: order only when asked, numbers to two decimals, text trimmed', () => {
  expect(checkResult(expected, result([['Almaty', 4.001], ['Astana ', 3]]), true)).toBe('correct')
  expect(checkResult(expected, result([['Astana', 3], ['Almaty', 4]]), false)).toBe('correct')
  expect(checkResult(expected, result([['Astana', 3], ['Almaty', 4]]), true)).toBe('order')
  expect(checkResult(expected, result([['Almaty', 4]]), false)).toBe('rows')
  expect(checkResult(expected, result([]), false)).toBe('rows')
  expect(checkResult(expected, { columns: ['a', 'b', 'c'], rows: [[1, 2, 3], [4, 5, 6]] }, false)).toBe('columns')
  expect(checkResult(expected, result([['Almaty', 5], ['Astana', 3]]), false)).toBe('values')
  expect(checkResult({ columns: 1, rows: [[null]] }, { columns: ['email'], rows: [[null]] }, false)).toBe('correct')
})

test('shows table definitions without the data', () => {
  const tables = tableDefinitions(['CREATE TABLE t (id INTEGER PRIMARY KEY, price REAL NOT NULL, CHECK (price > 0))', "INSERT INTO t VALUES (1, 2)"])
  expect(tables).toHaveLength(1)
  expect(tables[0]).toContain('id INTEGER PRIMARY KEY,\n  price REAL NOT NULL')
  expect(tables[0]).not.toContain('INSERT')
})


test('a query that never ends stops its worker, and the next query runs in a new one', async () => {
  const workers = []
  setSqlWorkerFactory(() => {
    const worker = { terminate: jest.fn(), postMessage({ id, query }) {
      Promise.resolve().then(() => {
        worker.onmessage({ data: { id, type: 'started' } })
        if (query === 'bad') worker.onmessage({ data: { id, type: 'query_error', message: 'no such table: bad' } })
        else if (query !== 'endless') worker.onmessage({ data: { id, type: 'result', result: { columns: ['n'], rows: [[1]], total: 1 } } })
      })
    } }
    workers.push(worker)
    return worker
  })
  await expect(runQuery([], 'endless', { timeoutMs: 20 })).rejects.toThrow('timeout')
  expect(workers[0].terminate).toHaveBeenCalled()
  await expect(runQuery([], 'SELECT 1')).resolves.toEqual({ columns: ['n'], rows: [[1]], total: 1 })
  expect(workers).toHaveLength(2)
  await expect(runQuery([], 'bad')).rejects.toMatchObject({ message: 'no such table: bad', query: true })
})

test('a result cut for display is still compared by its real size', () => {
  expect(checkResult({ columns: 1, rows: [[1]] }, { columns: ['n'], rows: [[1]], total: 5000 }, false)).toBe('rows')
})
