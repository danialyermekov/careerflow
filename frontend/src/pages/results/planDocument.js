import { formatDay } from '../../components/MarketChart'
import { formatCoursePrice, getCourseProviderUrl } from '../../utils/courses'
import { getProfessionRoadmapSummary, sumSkillCount } from '../../utils/roadmapSummary'
import { formatDate, formatMatchScore, formatNumber } from '../../utils/scoring'
import { cap } from '../../utils/skillName'
import { placeLabels } from '../../data/marketText'

// Practice pages linked from the learning plan and the PDF.
export const PRACTICE_PAGES = { sql: '/learn', python: '/learn/python' }

// The page printed from "Download PDF": the same facts as on the screen, for paper.
export function planDocument({
  t, lang, results, formData, professions, scoreRows, activeProf, activeProfName, roadmap,
  doneSkills, doneSteps, totalSteps, matches, impact, marketUpdated, profLabel, catLabel, skillWord,
}) {
  const rows = scoreRows

  // Remove garbage from strings
  const clean = str => String(str || '')
    .replace(/[★✓□◎*·•]/g, '')
    .replace(/https?:\/\/\S+/g, '')
    .replace(/\s+/g, ' ')
    .trim()
  const esc = str => clean(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')

  const allScoreLines = professions.map(p => `<div class="all-score-row">
    <span class="all-score-name">${esc(profLabel(p.name))}</span>
    <span class="all-score-pct">${formatMatchScore(p.final_score, lang)}</span>
  </div>`).join('')
  const scoreLines = rows.filter(r => activeProf?.[r.key] != null).map(r => `<div class="all-score-row">
    <span>${esc(r.label)}</span><span>${formatMatchScore(activeProf[r.key] / r.max, lang)}</span>
  </div>`).join('')
  const gapRows = professions.map(p => {
    const summary = getProfessionRoadmapSummary(results, p.name)
    const total = sumSkillCount(summary.full)
    const known = Math.max(total - sumSkillCount(summary.gap), 0)
    return `<div class="all-score-row"><span>${esc(profLabel(p.name))}</span><span>${known}/${total}</span></div>`
  }).join('')

  const roadmapSections = Object.entries(roadmap).map(([cat, skills]) =>
    `<div class="rm-section">
      <div class="rm-cat">
        <span>${esc(catLabel(cat))}</span>
        <span class="rm-count">${skillWord(skills.length)}</span>
      </div>
      ${skills.map(s => `<div class="rm-skill">
        <span class="rm-check">${doneSkills.has(`${cat}::${s.skill}`) ? '☑' : '□'}</span>
        <div class="rm-skill-body">
          <span class="rm-skill-name">${esc(cap(s.skill, lang))}</span>
          ${PRACTICE_PAGES[String(s.skill).toLowerCase()] ? `<a class="rm-practice" href="${window.location.origin}${PRACTICE_PAGES[String(s.skill).toLowerCase()]}">${esc(t.results.pdfPractice)}: ${window.location.host}${PRACTICE_PAGES[String(s.skill).toLowerCase()]}</a>` : ''}
          ${s.courses.map(c => {
            const rating = c.rating && !isNaN(parseFloat(c.rating))
              ? `<span class="rm-rating">★ ${formatNumber(c.rating, lang, { minimumFractionDigits: 1, maximumFractionDigits: 1 })}</span>`
              : ''
            const reviews = c.reviews && Number(c.reviews) > 10
              ? `<span class="rm-reviews">${formatNumber(c.reviews, lang)} ${t.results.reviews(Number(c.reviews))}</span>`
              : ''
            return `<div class="rm-course">
              <strong class="rm-title">${esc(c.title)}</strong>
              <span class="rm-meta">${esc(c.platform)} · ${esc(t.results.courseLanguages?.[c.language] || c.language)} · ${esc(t.results.courseFilters?.levels?.[c.level] || c.level)} · ${esc(formatCoursePrice(c, t))} ${rating}${reviews}</span>
              <span class="rm-meta">${esc(c.certificate ? t.results.courseFilters.withCertificate : t.results.courseFilters.withoutCertificate)}</span>
              <a class="rm-practice" href="${getCourseProviderUrl(c).replace(/&/g, '&amp;').replace(/"/g, '&quot;')}">${esc(c.url ? t.results.openCourse : t.results.openCourseSearch.replace('{provider}', c.platform || t.results.courseFilters.platform))}: ${getCourseProviderUrl(c).replace(/^https?:\/\//, '').replace(/&/g, '&amp;').replace(/</g, '&lt;')}</a>
            </div>`
          }).join('')}
        </div>
      </div>`).join('')}
    </div>`
  ).join('')


  // Vacancies, market and marked-progress sections mirror the overview; each is left out while its data is missing.
  const attr = str => String(str || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;')
  const txt = str => String(str ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  const vt = t.vacancies
  const jobData = matches
  const jobRows = (list, missing) => list.slice(0, 5).map(job => `<div class="job">
      <div class="job-title">${txt(job.title)}</div>
      <div class="job-meta">${txt([job.company, vt.seniority?.[job.seniority] || job.seniority].filter(Boolean).join(' · '))}</div>
      ${missing && job.missing_skills?.length ? `<div class="job-gap">${txt(vt.learn)}: ${txt(job.missing_skills.map(skill => cap(skill, lang)).join(', '))}</div>`
        : job.matched_skills?.length ? `<div class="job-meta">${txt(vt.have)}: ${txt(job.matched_skills.map(skill => cap(skill, lang)).join(', '))}</div>` : ''}
      <a href="${attr(job.url)}">${txt(job.url)}</a>
    </div>`).join('') + (list.length > 5 ? `<p class="muted">${txt(t.results.pdfMore(list.length - 5))}</p>` : '')
  const jobsSection = jobData && (jobData.ready?.length || jobData.almost?.length) ? `
      <div class="section-title">${txt(vt.title)}</div>
      ${jobData.ready?.length ? `<div class="sub-title">${txt(vt.ready(jobData.ready.length))}</div>${jobRows(jobData.ready, false)}` : ''}
      ${jobData.almost?.length ? `<div class="sub-title">${txt(vt.almost(jobData.almost.length))}</div>${jobRows(jobData.almost, true)}` : ''}` : ''
  const breakdown = jobData?.breakdown
  const marketRows = jobData?.total ? [
    [t.results.pdfOpen30, formatNumber(jobData.total, lang)],
    ...(breakdown?.place ? ['country', 'remote'].map(key => [placeLabels(t.shell, results._formData?.country)[key], formatNumber(breakdown.place[key] || 0, lang)]) : []),
    ...['junior', 'middle', 'senior', 'lead', 'unknown'].filter(key => breakdown?.seniority?.[key])
      .map(key => [t.shell.seniority[key], formatNumber(breakdown.seniority[key], lang)]),
  ] : []
  const marketSection = marketRows.length ? `<div class="section-title">${txt(t.results.pdfMarket)}</div>
      <div class="all-scores">${marketRows.map(([label, value]) => `<div class="all-score-row"><span>${txt(label)}</span><span>${value}</span></div>`).join('')}</div>` : ''
  const c = t.shell.closer
  const pct = value => value == null ? null : `${Math.round(value * 100)}%`
  const closerRows = impact ? [
    [c.keySkills, `${impact.key_skills_before}/${impact.key_skills_total} → ${impact.key_skills_after}/${impact.key_skills_total}`],
    impact.demand_coverage_before != null && [c.demandCoverage, `${pct(impact.demand_coverage_before)} → ${pct(impact.demand_coverage_after)}`],
    impact.ready_vacancies_before != null && [c.readyVacancies, `${impact.ready_vacancies_before} → ${impact.ready_vacancies_after}`],
    impact.rank_before != null && [c.rank(impact.total_professions), impact.rank_before === impact.rank_after ? c.rankSame(impact.rank_after) : c.rankChange(impact.rank_before, impact.rank_after)],
  ].filter(Boolean) : []
  const closerSection = closerRows.length ? `<div class="section-title">${txt(c.title)}</div>
      <div class="all-scores">${closerRows.map(([label, value]) => `<div class="all-score-row"><span>${txt(label)}</span><span>${txt(value)}</span></div>`).join('')}</div>
      <p>${txt(c.note)}</p>` : ''

  // Username from formData
  const userName = formData?.name || formData?.fullName || ''
  const dataDate = marketUpdated ? t.shell.dataOn(formatDay(marketUpdated, lang)) : ''
  const headerSub = [userName && `${t.results.pdfFor} ${userName}`, formatDate(new Date(), lang), dataDate].filter(Boolean).join(', ')

  return `<!DOCTYPE html><html lang="${lang}"><head><meta charset="UTF-8">
  <title>${t.results.pdfRoadmap}: ${esc(profLabel(activeProfName))}</title>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400..700&amp;display=swap" rel="stylesheet">
  <style>
    *{box-sizing:border-box;margin:0;padding:0}
    body{font-family:Inter,"Segoe UI",Arial,sans-serif;color:#20262c;background:white;font-size:11pt;line-height:1.55}
    .header{padding:8mm 0 5mm;border-bottom:1px solid #b9c0c5}
    .header-title,.prof-name,.section-title,.rm-cat{font-family:Inter,"Segoe UI",Arial,sans-serif;font-weight:600;line-height:1.3}
    .header-title{font-size:16pt;display:block}
    .header-sub,.prof-sub,.rm-meta,.footer{font-size:10pt;color:#4b5560}
    .body{padding-top:6mm}
    .prof-name{font-size:24pt;margin-bottom:2mm}
    .prof-sub{margin-bottom:4mm}
    p{margin:2mm 0 4mm;max-width:68ch;orphans:3;widows:3}
    .section-title{font-size:16pt;margin:7mm 0 3mm;break-after:avoid}
    .all-score-row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6mm;padding:2mm 0;border-bottom:1px solid #e1e4e6;break-inside:avoid}
    .all-score-row span:last-child{font-variant-numeric:tabular-nums;text-align:right}
    .progress-line{padding:3mm 0;border-block:1px solid #b9c0c5}
    .rm-cat{font-size:14pt;padding:3mm 0;margin-top:5mm;border-bottom:1px solid #b9c0c5;display:flex;justify-content:space-between;gap:5mm;break-after:avoid}
    .rm-count{font-family:Inter,"Segoe UI",Arial,sans-serif;font-size:10pt;font-weight:400;white-space:nowrap}
    .rm-skill{display:flex;gap:3mm;padding:4mm 0;break-inside:avoid}
    .rm-check{flex-shrink:0}
    .rm-skill-body{min-width:0;flex:1}
    .rm-skill-name{font-weight:600;font-size:12pt}
    .rm-course{margin-top:3mm;break-inside:avoid;overflow-wrap:anywhere}
    .rm-title,.rm-meta{display:block}
    .rm-title{font-weight:500}
    .rm-rating,.rm-reviews{margin-left:2mm}
    a{color:#405d73;text-underline-offset:2px;font-size:10pt}
    .sub-title{font-weight:650;font-size:11pt;margin:4mm 0 1mm;break-after:avoid}
    .job{padding:2.5mm 0;border-bottom:1px solid #e1e4e6;break-inside:avoid}
    .job-title{font-weight:600}
    .job-meta,.muted{color:#55595d;font-size:10pt}
    .job-gap{color:#9a5b00;font-size:10pt}
    .job a,.rm-practice{display:block;overflow-wrap:anywhere}
    .rm-practice{margin-top:1mm}
    .footer{margin-top:8mm;padding-top:3mm;border-top:1px solid #b9c0c5}
    @media print{body{-webkit-print-color-adjust:exact;print-color-adjust:exact}@page{size:A4;margin:14mm 16mm}}
  </style></head>
  <body>
    <div class="header">
      <span class="header-title">CareerFlow - ${t.results.pdfRoadmap}</span>
      <span class="header-sub">${esc(headerSub)}</span>
    </div>
    <div class="body">
      <div class="prof-name">${esc(profLabel(activeProfName))}</div>
      <div class="prof-sub">${t.results.pdfSubtitle}</div><p>${esc(t.review.scoreNote)}</p><p>${esc(t.review.marketNote)}</p>
      <div class="section-title">${t.results.pdfAllScores}</div>
      <div class="all-scores">${allScoreLines}</div>
      <div class="section-title">${t.results.pdfScores}</div>
      <div class="scores">${scoreLines}</div>
      <div class="section-title">${t.results.pdfSkillGap}</div>
      <div class="gap-summary">${gapRows}</div><p>${esc(t.review.coverageNote)}</p>
      ${marketSection}
      ${jobsSection}
      <div class="section-title">${t.results.pdfProgress}</div>
      <div class="progress-line"><span>${esc(t.results.roadmapProgress(doneSteps, totalSteps))}</span><p>${esc(t.review.manualProgress)}</p></div>
      ${closerSection}
      <div class="section-title">${t.results.pdfRoadmap}</div><p>${esc(t.review.roadmapNote)}</p>
      ${roadmapSections}
      <div class="footer">${t.results.pdfGenerated}</div>
    </div>
  </body></html>`

}
