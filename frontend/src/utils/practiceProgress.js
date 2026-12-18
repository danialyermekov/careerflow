// Practice progress lives in this browser: the /learn pages save the ids of solved tasks per skill.
export const PRACTICE_TASKS = { sql: 20, python: 20 } // tasks in backend/data/learning/<skill>.json
export const PRACTICE_PASS = 0.6 // share of tasks solved after which the plan offers to mark the skill learned

export function practiceStorageKey(skill) {
  return `careerflow-learn-${skill}`
}

export function solvedTasks(skill) {
  try {
    const saved = JSON.parse(localStorage.getItem(practiceStorageKey(skill)) || '{}')
    return Array.isArray(saved.solved) ? new Set(saved.solved).size : 0
  } catch {
    return 0
  }
}
