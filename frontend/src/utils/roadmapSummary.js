// Skills of a profession: all of them and those the profile lacks.

export const sumSkillCount = roadmap => Object.values(roadmap || {}).reduce((total, skills) => total + (Array.isArray(skills) ? skills.length : 0), 0)
export const getProfessionRoadmapSummary = (results, profession) => {
  const all = results?.roadmaps_by_profession?.[profession]
  if (all) return all
  return { full: results?.full_roadmap || {}, gap: {} }
}
