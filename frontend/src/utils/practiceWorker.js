// A Web Worker that runs one practice task at a time under an execution timeout: a task that never ends terminates the
// worker, not the tab, and the next task starts a fresh one. The worker answers `started` when the task begins to run,
// then `result`, `query_error` (the learner's mistake) or `engine_error` (the engine did not load).

export const DEFAULT_TIMEOUT_MS = 3000
const LOAD_TIMEOUT_MS = 60000

export function practiceWorker(url) {
  let workerInstance = null
  let nextMessageId = 1
  let queue = Promise.resolve()
  const pending = new Map()

  let createWorker = () => {
    if (typeof window === 'undefined' || typeof window.Worker !== 'function') throw new Error('engine')
    return new window.Worker(url)
  }

  const stop = worker => {
    if (workerInstance === worker) workerInstance = null
    try { worker.terminate() } catch { /* already stopped */ }
  }

  function terminate() {
    if (workerInstance) stop(workerInstance)
    for (const [, entry] of pending) {
      clearTimeout(entry.timer)
      entry.reject(new Error('engine'))
    }
    pending.clear()
    queue = Promise.resolve()
  }

  function getWorker() {
    if (workerInstance) return workerInstance
    const worker = createWorker()
    worker.onmessage = event => {
      const data = event.data || {}
      const entry = pending.get(data.id)
      if (!entry) return
      clearTimeout(entry.timer)
      if (data.type === 'started') {
        entry.onRunning?.()
        entry.timer = setTimeout(() => {
          pending.delete(data.id)
          stop(worker)
          entry.reject(new Error('timeout'))
        }, entry.timeoutMs)
        return
      }
      pending.delete(data.id)
      if (data.type === 'engine_error') entry.reject(new Error('engine'))
      else if (data.type === 'query_error') entry.reject(Object.assign(new Error(data.message), { query: true }))
      else if (data.type === 'preloaded') entry.resolve(true)
      else if (data.type === 'result') entry.resolve(data.result)
    }
    worker.onerror = () => {
      stop(worker)
      for (const [id, entry] of pending) {
        clearTimeout(entry.timer)
        pending.delete(id)
        entry.reject(new Error('engine'))
      }
    }
    workerInstance = worker
    return worker
  }

  function send(payload, { timeoutMs = DEFAULT_TIMEOUT_MS, loadTimeoutMs = LOAD_TIMEOUT_MS, onRunning } = {}) {
    const run = () => new Promise((resolve, reject) => {
      let worker
      try {
        worker = getWorker()
      } catch {
        reject(new Error('engine'))
        return
      }
      const id = nextMessageId++
      const timer = setTimeout(() => {
        pending.delete(id)
        stop(worker)
        reject(new Error('engine'))
      }, loadTimeoutMs)
      pending.set(id, { resolve, reject, timer, timeoutMs, onRunning })
      worker.postMessage({ ...payload, id })
    })
    const scheduled = queue.then(run, run)
    queue = scheduled.catch(() => {})
    return scheduled
  }

  return { send, terminate, setFactory(factory) { terminate(); createWorker = factory } }
}
