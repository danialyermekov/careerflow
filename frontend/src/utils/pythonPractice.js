// Runs Python practice tasks in a dedicated Web Worker (Pyodide v0.27.5) with a strict execution timeout,
// so an infinite loop terminates the worker without freezing the browser tab.
import { DEFAULT_TIMEOUT_MS, practiceWorker } from './practiceWorker'

export { DEFAULT_TIMEOUT_MS }
const worker = practiceWorker('/python/worker.js')

export const setWorkerFactory = worker.setFactory
export const terminatePythonWorker = worker.terminate

export function preloadPython(packages = []) {
  return worker.send({ type: 'preload', packages }).catch(() => false)
}

export function runPythonTask({ code, task, datasetFiles = {}, timeoutMs = DEFAULT_TIMEOUT_MS, onRunning } = {}) {
  return worker.send(
    { type: 'run', code, task, datasetFiles, packages: task?.packages || [] },
    { timeoutMs, onRunning },
  )
}
