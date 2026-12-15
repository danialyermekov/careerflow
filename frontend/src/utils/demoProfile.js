export const DEMO_PROFILE = {
  skills: ['Python', 'SQL', 'Pandas', 'Git', 'Excel'],
}

export function rememberDemoSession(id) {
  try {
    const ids = JSON.parse(sessionStorage.getItem('careerflow-demo-sessions') || '[]')
    sessionStorage.setItem('careerflow-demo-sessions', JSON.stringify([...new Set([...ids, id])]))
  } catch { /* Demo labels remain available on the current result if storage is disabled. */ }
}

export function isDemoSession(id) {
  try { return JSON.parse(sessionStorage.getItem('careerflow-demo-sessions') || '[]').includes(id) }
  catch { return false }
}
