import { preloadPython, runPythonTask, setWorkerFactory, terminatePythonWorker } from './pythonPractice'

afterEach(() => {
  terminatePythonWorker()
  jest.useRealTimers()
})

test('spawns the worker lazily and executes a task through started -> result lifecycle', async () => {
  let created = 0
  setWorkerFactory(() => {
    created += 1
    const worker = {
      onmessage: null,
      onerror: null,
      terminate: jest.fn(),
      postMessage(msg) {
        if (msg.type === 'preload') {
          setTimeout(() => worker.onmessage?.({ data: { id: msg.id, type: 'preloaded' } }), 0)
        } else if (msg.type === 'run') {
          setTimeout(() => {
            worker.onmessage?.({ data: { id: msg.id, type: 'started' } })
            worker.onmessage?.({
              data: {
                id: msg.id,
                type: 'result',
                result: { status: 'correct', verdict: 'correct', passed: 2, total: 2, stdout: 'hello\n' },
              },
            })
          }, 0)
        }
      },
    }
    return worker
  })

  expect(created).toBe(0)
  await expect(preloadPython()).resolves.toBe(true)
  expect(created).toBe(1)

  const states = []
  const out = await runPythonTask({
    code: 'def f(x): return x + 1',
    task: { function: 'f', cases: [{ args: [1], expected: 2 }] },
    onRunning: () => states.push('running'),
  })
  expect(created).toBe(1)
  expect(states).toEqual(['running'])
  expect(out).toEqual({ status: 'correct', verdict: 'correct', passed: 2, total: 2, stdout: 'hello\n' })
})

test('terminates a wedged worker on execution timeout and recovers with a fresh worker on the next run', async () => {
  jest.useFakeTimers()
  const workers = []
  setWorkerFactory(() => {
    const index = workers.length
    const worker = {
      onmessage: null,
      onerror: null,
      terminate: jest.fn(),
      postMessage(msg) {
        // First worker enters an infinite loop after emitting 'started'; second worker succeeds.
        worker.onmessage?.({ data: { id: msg.id, type: 'started' } })
        if (index > 0) {
          worker.onmessage?.({
            data: { id: msg.id, type: 'result', result: { status: 'correct', verdict: 'correct', passed: 1, total: 1, stdout: '' } },
          })
        }
      },
    }
    workers.push(worker)
    return worker
  })

  const stuck = runPythonTask({
    code: 'def f():\n    while True: pass',
    task: { function: 'f', cases: [{ args: [], expected: 1 }] },
    timeoutMs: 3000,
  })
  await Promise.resolve()
  jest.advanceTimersByTime(3001)
  await expect(stuck).rejects.toThrow('timeout')
  expect(workers[0].terminate).toHaveBeenCalledTimes(1)

  jest.useRealTimers()
  const recovered = await runPythonTask({
    code: 'def f(): return 1',
    task: { function: 'f', cases: [{ args: [], expected: 1 }] },
  })
  expect(workers).toHaveLength(2)
  expect(recovered.status).toBe('correct')
})

test('reports engine error when Pyodide cannot load', async () => {
  setWorkerFactory(() => {
    const worker = {
      onmessage: null,
      onerror: null,
      terminate: jest.fn(),
      postMessage(msg) {
        worker.onmessage?.({ data: { id: msg.id, type: 'engine_error' } })
      },
    }
    return worker
  })

  await expect(runPythonTask({
    code: 'def f(): return 1',
    task: { function: 'f', cases: [] },
  })).rejects.toThrow('engine')
})
