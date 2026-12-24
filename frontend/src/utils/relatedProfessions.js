// The professions whose vacancies ask for the same skills as this one's. Compared are the skills named most often in the
// vacancies of each (up to 8, `skills` of GET /market/professions, most frequent first).
export function relatedProfessions(rows, profession, { skip = [], atLeast = 3, limit = 3 } = {}) {
  const own = new Set(rows.find(row => row.profession === profession)?.skills || [])
  return rows
    .filter(row => row.profession !== profession && !skip.includes(row.profession) && row.skills?.length)
    .map(row => {
      const shared = row.skills.filter(skill => own.has(skill))
      // Of two with as many skills in common, the one where they are asked for more often is closer.
      const weight = row.skills.reduce((sum, skill, rank) => sum + (own.has(skill) ? row.skills.length - rank : 0), 0)
      return { profession: row.profession, open: row.open, shared, toLearn: row.skills.filter(skill => !own.has(skill)), weight }
    })
    .filter(row => row.shared.length >= atLeast)
    .sort((a, b) => b.shared.length - a.shared.length || b.weight - a.weight || b.open - a.open)
    .slice(0, limit)
}
