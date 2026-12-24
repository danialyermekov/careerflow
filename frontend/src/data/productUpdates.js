// Dates describe the evidence, not inferred deployment times. See design/CONTENT_MAINTENANCE_AUDIT.md.
export const productUpdates = [{
  date: '2026-12-24',
  dateLabel: 'changedOn',
  commit: '491166c31735f6f85fab56ad598bfe0b34bfca24',
  title: 'languagesRelease',
  changes: 'languagesChanges',
}, {
  date: '2026-12-20',
  dateLabel: 'changedOn',
  commit: 'b9f2bc624a2eae834892480997eebb60b66b3601',
  title: 'trackerRelease',
  changes: 'trackerChanges',
}, {
  date: '2026-12-16',
  dateLabel: 'availabilityVerified',
  commit: '022d52bb086ec8c4aa8c78ba0a321141a7545131',
  title: 'progressRelease',
  changes: 'progressChanges',
}, {
  date: '2026-12-16',
  dateLabel: 'availabilityVerified',
  commit: 'e532fdbdf04b1d2cbaf593bfae83dd1519be0319',
  title: 'practiceRelease',
  changes: 'practiceChanges',
}, {
  date: '2026-12-16',
  dateLabel: 'availabilityVerified',
  commit: 'bdf99efe3c8328e3b799f59581fba7c5fec89c75',
  title: 'marketRelease',
  changes: 'marketChanges',
}, {
  date: '2026-10-14',
  dateLabel: 'availabilityVerified',
  commit: '6be6e3505c35e6d16f01a20f4edbc5600f523f0b',
  title: 'redesignRelease',
  changes: 'redesignChanges',
}, {
  date: '2026-10-09',
  dateLabel: 'availabilityVerified',
  commit: '94a6c61305198e9d0163bfb193189076cd022e11',
  title: 'accountRelease',
  changes: 'accountChanges',
}, {
  date: '2026-10-07',
  dateLabel: 'launchDate',
  commit: '3ccb8e409e7ab44c40e4da0763ed4f660c245c6d',
  title: 'mvpRelease',
  changes: 'mvpChanges',
}]

// Shown in this order; a group without items is hidden. Every key needs roadmapItems and roadmapDetails
// in locales/*/product.js, and backend/infrastructure/database.py ROADMAP_KEYS lets feedback link to it.
export const productRoadmap = {
  inProgress: [],
  planned: ['more-sources'],
  completed: ['application-tracker', 'telegram-digest', 'profession-pages', 'return-visit', 'python-practice', 'sql-practice', 'market-filters', 'live-market', 'career-ranking', 'vacancy-matches', 'learning-roadmaps', 'ai-assistant', 'private-accounts', 'guided-demo', 'community-feedback'],
  exploring: ['kazakh-materials', 'recommendation-quality'],
}
