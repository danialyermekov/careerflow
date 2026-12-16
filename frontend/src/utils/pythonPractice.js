// Runs Python practice tasks in a dedicated Web Worker (Pyodide v0.27.5) with a strict execution timeout,
// so an infinite loop terminates the worker without freezing the browser tab.

export const DEFAULT_TIMEOUT_MS = 3000
const LOAD_TIMEOUT_MS = 60000

let workerInstance = null
let nextMessageId = 1
let queue = Promise.resolve()
const pending = new Map()

let createWorker = () => {
  if (typeof window === 'undefined' || typeof window.Worker !== 'function') throw new Error('engine')
  return new window.Worker('/python/worker.js')
}

export function setWorkerFactory(factory) {
  terminatePythonWorker()
  createWorker = factory
}

export function terminatePythonWorker() {
  if (workerInstance) {
    try { workerInstance.terminate() } catch { /* ignore */ }
    workerInstance = null
  }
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
    if (data.type === 'started') {
      clearTimeout(entry.timer)
      entry.onRunning?.()
      entry.timer = setTimeout(() => {
        pending.delete(data.id)
        try { worker.terminate() } catch { /* ignore */ }
        if (workerInstance === worker) workerInstance = null
        entry.reject(new Error('timeout'))
      }, entry.timeoutMs)
      return
    }
    clearTimeout(entry.timer)
    pending.delete(data.id)
    if (data.type === 'engine_error') {
      entry.reject(new Error('engine'))
    } else if (data.type === 'preloaded') {
      entry.resolve(true)
    } else if (data.type === 'result') {
      entry.resolve(data.result)
    }
  }
  worker.onerror = () => {
    if (workerInstance === worker) workerInstance = null
    try { worker.terminate() } catch { /* ignore */ }
    for (const [id, entry] of pending) {
      clearTimeout(entry.timer)
      pending.delete(id)
      entry.reject(new Error('engine'))
    }
  }
  workerInstance = worker
  return worker
}

function sendMessage(payload, { timeoutMs = DEFAULT_TIMEOUT_MS, loadTimeoutMs = LOAD_TIMEOUT_MS, onRunning } = {}) {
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
      try { worker.terminate() } catch { /* ignore */ }
      if (workerInstance === worker) workerInstance = null
      reject(new Error('engine'))
    }, loadTimeoutMs)
    pending.set(id, { resolve, reject, timer, timeoutMs, onRunning })
    worker.postMessage({ ...payload, id })
  })
  const scheduled = queue.then(run, run)
  queue = scheduled.catch(() => {})
  return scheduled
}

export function preloadPython(packages = []) {
  return sendMessage({ type: 'preload', packages }).catch(() => false)
}

export function runPythonTask({ code, task, datasetFiles = {}, timeoutMs = DEFAULT_TIMEOUT_MS, onRunning } = {}) {
  return sendMessage(
    { type: 'run', code, task, datasetFiles, packages: task?.packages || [] },
    { timeoutMs, onRunning },
  )
}
