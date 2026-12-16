/* eslint-disable no-restricted-globals */
// Dedicated Web Worker for running CareerFlow Python practice tasks via Pyodide.
// Loaded lazily only when a visitor opens Python practice (/learn/python).

const PYODIDE_BASE = 'https://cdn.jsdelivr.net/pyodide/v0.27.5/full/'

let pyodidePromise = null
const loadedPackages = new Set()

const HARNESS_PY = `
import copy
import json
import math
import os
import shutil
import sys
import traceback

class _BoundedOut:
    def __init__(self, limit=8000):
        self.limit = limit
        self.parts = []
        self.length = 0
        self.truncated = False

    def write(self, text):
        if not text:
            return 0
        s = str(text)
        rem = self.limit - self.length
        if rem > 0:
            chunk = s[:rem]
            self.parts.append(chunk)
            self.length += len(chunk)
        if len(s) > rem:
            self.truncated = True
        return len(s)

    def flush(self):
        pass

    def getvalue(self):
        out = ''.join(self.parts)
        return out + ('\\n…' if self.truncated else '')

def _cf_normalize(value):
    if value is None or isinstance(value, (bool, str)):
        return value
    if hasattr(value, 'to_dict') and hasattr(value, 'columns'):
        return _cf_normalize(value.to_dict(orient='records'))
    if hasattr(value, 'item') and hasattr(value, 'ndim') and getattr(value, 'ndim', 1) == 0:
        return _cf_normalize(value.item())
    if hasattr(value, 'tolist') and not isinstance(value, (bytes, bytearray)):
        return _cf_normalize(value.tolist())
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return str(value)
        return round(value, 4)
    if isinstance(value, (list, tuple)):
        return [_cf_normalize(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _cf_normalize(v) for k, v in value.items()}
    return repr(value)

def _cf_equal(want, got):
    if isinstance(want, bool) or isinstance(got, bool):
        return isinstance(want, bool) and isinstance(got, bool) and want is got
    if isinstance(want, (int, float)) and isinstance(got, (int, float)):
        if isinstance(want, int) and isinstance(got, int):
            return want == got
        return math.isclose(float(want), float(got), rel_tol=1e-6, abs_tol=1e-3)
    if isinstance(want, list) and isinstance(got, list):
        return len(want) == len(got) and all(_cf_equal(a, b) for a, b in zip(want, got))
    if isinstance(want, dict) and isinstance(got, dict):
        return set(want) == set(got) and all(_cf_equal(want[k], got[k]) for k in want)
    return want == got

def _cf_short(val, limit=180):
    text = repr(val)
    return text if len(text) <= limit else text[:limit - 1] + '…'

def _cf_format_exc(exc):
    if isinstance(exc, SyntaxError):
        line = f' (line {exc.lineno})' if exc.lineno else ''
        return f'{type(exc).__name__}{line}: {exc.msg}'
    tb = traceback.extract_tb(exc.__traceback__)
    user_frames = [frame for frame in tb if frame.filename == '<solution>']
    frame = user_frames[-1] if user_frames else (tb[-1] if tb else None)
    line = f' (line {frame.lineno})' if frame and frame.lineno else ''
    return f'{type(exc).__name__}{line}: {exc}'

def _cf_format_call(func_name, case):
    args_part = ', '.join(_cf_short(a, 60) for a in case.get('args', ()))
    kwargs_part = ', '.join(f'{k}={_cf_short(v, 60)}' for k, v in (case.get('kwargs') or {}).items())
    joined = ', '.join(p for p in (args_part, kwargs_part) if p)
    call = f'{func_name}({joined})'
    if 'methods' in case:
        steps = ' -> '.join(f"{m}({', '.join(_cf_short(a, 40) for a in m_args)})" for m, m_args in case['methods'])
        return f'{call}: {steps}'
    return call

def _careerflow_run(payload_json):
    payload = json.loads(payload_json)
    code = payload.get('code', '')
    task = payload.get('task') or {}
    files = {**(payload.get('datasetFiles') or {}), **(task.get('files') or {})}
    func_name = task.get('function', '')
    cases = task.get('cases') or []

    work_dir = '/tmp/practice'
    shutil.rmtree(work_dir, ignore_errors=True)
    os.makedirs(work_dir, exist_ok=True)
    for filename, content in files.items():
        full = os.path.join(work_dir, filename)
        parent = os.path.dirname(full)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(full, 'w', encoding='utf-8') as handle:
            handle.write(content)
    os.chdir(work_dir)

    out = _BoundedOut()
    old_stdout = sys.stdout
    sys.stdout = out
    try:
        namespace = {'__name__': '__practice__'}
        try:
            exec(compile(code, '<solution>', 'exec'), namespace)
        except BaseException as exc:
            return json.dumps({
                'status': 'error',
                'error': _cf_format_exc(exc),
                'stdout': out.getvalue(),
            })

        target = namespace.get(func_name)
        if target is None or not callable(target):
            return json.dumps({
                'status': 'wrong',
                'verdict': 'missing_function',
                'functionName': func_name,
                'stdout': out.getvalue(),
            })

        for index, case in enumerate(cases):
            args = copy.deepcopy(case.get('args') or [])
            kwargs = copy.deepcopy(case.get('kwargs') or {})
            try:
                if 'methods' in case:
                    instance = target(*args, **kwargs)
                    actual = [getattr(instance, m)(*copy.deepcopy(m_args)) for m, m_args in case['methods']]
                else:
                    actual = target(*args, **kwargs)
            except BaseException as exc:
                return json.dumps({
                    'status': 'error',
                    'error': f'{_cf_format_call(func_name, case)} -> {_cf_format_exc(exc)}',
                    'stdout': out.getvalue(),
                })

            norm_actual = _cf_normalize(actual)
            if not _cf_equal(case.get('expected'), norm_actual):
                display_got = norm_actual if (hasattr(actual, 'to_dict') and hasattr(actual, 'columns')) else actual
                return json.dumps({
                    'status': 'wrong',
                    'verdict': 'return_none' if (actual is None and case.get('expected') is not None) else 'mismatch',
                    'passed': index,
                    'total': len(cases),
                    'call': _cf_format_call(func_name, case),
                    'got': _cf_short(display_got),
                    'expected': _cf_short(case.get('expected')),
                    'stdout': out.getvalue(),
                })

        return json.dumps({
            'status': 'correct',
            'verdict': 'correct',
            'passed': len(cases),
            'total': len(cases),
            'stdout': out.getvalue(),
        })
    finally:
        sys.stdout = old_stdout
`

async function ensurePyodide(packages = []) {
  if (!pyodidePromise) {
    pyodidePromise = (async () => {
      self.importScripts(`${PYODIDE_BASE}pyodide.js`)
      const py = await self.loadPyodide({ indexURL: PYODIDE_BASE })
      await py.runPythonAsync(HARNESS_PY)
      return py
    })().catch(error => {
      pyodidePromise = null
      throw error
    })
  }
  const py = await pyodidePromise
  const needed = (packages || []).filter(pkg => !loadedPackages.has(pkg))
  if (needed.length) {
    await py.loadPackage(needed)
    for (const pkg of needed) loadedPackages.add(pkg)
  }
  return py
}

self.onmessage = async event => {
  const { id, type, code = '', task, datasetFiles = {}, packages = [] } = event.data || {}
  if (type === 'preload') {
    try {
      await ensurePyodide(packages)
      self.postMessage({ id, type: 'preloaded' })
    } catch {
      self.postMessage({ id, type: 'engine_error' })
    }
    return
  }
  if (type === 'run') {
    let py
    try {
      py = await ensurePyodide(packages)
      try { await py.loadPackagesFromImports(code) } catch { /* ignore unknown imports; Python will report ModuleNotFoundError */ }
    } catch {
      self.postMessage({ id, type: 'engine_error' })
      return
    }
    self.postMessage({ id, type: 'started' })
    try {
      const runner = py.globals.get('_careerflow_run')
      const raw = runner(JSON.stringify({ code, task, datasetFiles }))
      if (runner && typeof runner.destroy === 'function') runner.destroy()
      self.postMessage({ id, type: 'result', result: JSON.parse(raw) })
    } catch (error) {
      self.postMessage({
        id,
        type: 'result',
        result: { status: 'error', error: String(error?.message || error || 'Execution error'), stdout: '' },
      })
    }
  }
}
