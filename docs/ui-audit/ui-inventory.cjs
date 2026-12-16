#!/usr/bin/env node
/**
 * CareerFlow UI Inventory, Accessibility (axe-core), and Screenshot Runner.
 *
 * Traverses every public and application route/state across viewports
 * (375, 768, 1024, 1440, 2000), themes (dark, light), and languages (ru, en, kk),
 * saves screenshots to docs/ui-audit/screens/, collects computed-style frequency
 * tables and layout/contrast diagnostics, and runs axe-core checks.
 *
 * Usage:
 *   node docs/ui-audit/ui-inventory.cjs [--base-url http://localhost:3000] [--api-url http://127.0.0.1:8077] [--filter <slug>] [--concurrency 4]
 */

const fs = require('node:fs')
const path = require('node:path')

function parseArgs(argv) {
  const opts = {
    baseUrl: process.env.UI_AUDIT_BASE_URL || 'http://localhost:3000',
    apiUrl: process.env.UI_AUDIT_API_URL || 'http://127.0.0.1:8077',
    filter: null,
    concurrency: Number(process.env.UI_AUDIT_CONCURRENCY || 4),
    skipScreenshots: false,
    reuseScreenshots: false,
    help: false,
  }
  for (let i = 2; i < argv.length; i += 1) {
    const arg = argv[i]
    if (arg === '--help' || arg === '-h') opts.help = true
    else if (arg === '--base-url') opts.baseUrl = argv[++i]
    else if (arg === '--api-url') opts.apiUrl = argv[++i]
    else if (arg === '--filter') opts.filter = argv[++i]
    else if (arg === '--concurrency') opts.concurrency = Math.max(1, Number(argv[++i]) || 4)
    else if (arg === '--skip-screenshots') opts.skipScreenshots = true
    else if (arg === '--reuse-screenshots') opts.reuseScreenshots = true
  }
  return opts
}

const args = parseArgs(process.argv)
if (args.help) {
  console.log(
    'Usage: node docs/ui-audit/ui-inventory.cjs [--base-url URL] [--api-url URL] [--filter substring] [--concurrency N] [--skip-screenshots]'
  )
  process.exit(0)
}

function loadPlaywright() {
  try {
    return require('playwright')
  } catch {
    return require('playwright-core')
  }
}

function loadSharp() {
  try {
    return require('sharp')
  } catch {
    return null
  }
}

function resolveAxeSource() {
  const axePath = require.resolve('axe-core')
  return fs.readFileSync(axePath, 'utf8')
}

function detectExecutablePath() {
  if (process.env.PLAYWRIGHT_EXECUTABLE_PATH && fs.existsSync(process.env.PLAYWRIGHT_EXECUTABLE_PATH)) {
    return process.env.PLAYWRIGHT_EXECUTABLE_PATH
  }
  const candidates = [
    process.env.AGENT_BROWSER_EXECUTABLE_PATH,
    path.join(process.env.LOCALAPPDATA || '', 'imput', 'Helium', 'Application', 'chrome.exe'),
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  ].filter(Boolean)
  return candidates.find(candidate => fs.existsSync(candidate)) || undefined
}

const OUT_DIR = path.resolve(__dirname)
const SCREENS_DIR = path.join(OUT_DIR, 'screens')

const VIEWPORT_HEIGHT = {
  375: 812,
  768: 1024,
  1024: 900,
  1440: 900,
  2000: 1080,
}

// Matrix required by audit specification:
// - Dark theme at 375, 768, 1024, 1440, 2000
// - Light theme at 375, 1440
// - Languages ru & en everywhere; kk at 1440 & 375
const MATRIX = [
  { width: 375, theme: 'dark', lang: 'ru' },
  { width: 375, theme: 'dark', lang: 'en' },
  { width: 375, theme: 'dark', lang: 'kk' },
  { width: 375, theme: 'light', lang: 'ru' },
  { width: 375, theme: 'light', lang: 'en' },
  { width: 375, theme: 'light', lang: 'kk' },
  { width: 768, theme: 'dark', lang: 'ru' },
  { width: 768, theme: 'dark', lang: 'en' },
  { width: 1024, theme: 'dark', lang: 'ru' },
  { width: 1024, theme: 'dark', lang: 'en' },
  { width: 1440, theme: 'dark', lang: 'ru' },
  { width: 1440, theme: 'dark', lang: 'en' },
  { width: 1440, theme: 'dark', lang: 'kk' },
  { width: 1440, theme: 'light', lang: 'ru' },
  { width: 1440, theme: 'light', lang: 'en' },
  { width: 1440, theme: 'light', lang: 'kk' },
  { width: 2000, theme: 'dark', lang: 'ru' },
  { width: 2000, theme: 'dark', lang: 'en' },
]

const DEMO_SKILLS = ['Python', 'SQL', 'Pandas', 'Git', 'Excel']
const REGULAR_SKILLS = ['Python', 'SQL', 'PostgreSQL', 'FastAPI', 'Docker', 'Git', 'scikit-learn']

async function fetchJson(url, init) {
  const res = await fetch(url, init)
  if (!res.ok) throw new Error(`HTTP ${res.status} for ${url}`)
  return res.json()
}

async function prefetchFixtures(apiUrl) {
  const guestToken = '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef'
  console.log('[prefetch] Fetching live baseline fixtures from backend API...')
  const [market30, market14, market7, single30, single14, single7, demoRec, regRec] = await Promise.all([
    fetchJson(`${apiUrl}/market/history?days=30`),
    fetchJson(`${apiUrl}/market/history?days=14`),
    fetchJson(`${apiUrl}/market/history?days=7`),
    fetchJson(`${apiUrl}/market/history?days=30&profession=${encodeURIComponent('Data Analyst')}`),
    fetchJson(`${apiUrl}/market/history?days=14&profession=${encodeURIComponent('Data Analyst')}`),
    fetchJson(`${apiUrl}/market/history?days=7&profession=${encodeURIComponent('Data Analyst')}`),
    fetchJson(`${apiUrl}/recommend`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Guest-Token': guestToken },
      body: JSON.stringify({ skills: DEMO_SKILLS, lang: 'ru' }),
    }),
    fetchJson(`${apiUrl}/recommend`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Guest-Token': guestToken },
      body: JSON.stringify({ skills: REGULAR_SKILLS, lang: 'ru' }),
    }),
  ])

  const regProf = regRec.top_profession || 'Data Analyst'
  const [demoMatches, regMatches, altMatches, singleProfMarket] = await Promise.all([
    fetchJson(`${apiUrl}/vacancies/matches`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ profession: 'Data Analyst', skills: DEMO_SKILLS }),
    }),
    fetchJson(`${apiUrl}/vacancies/matches`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ profession: regProf, skills: REGULAR_SKILLS }),
    }),
    fetchJson(`${apiUrl}/vacancies/matches`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ profession: 'Data Scientist', skills: DEMO_SKILLS }),
    }),
    regProf === 'Data Analyst'
      ? Promise.resolve(single30)
      : fetchJson(`${apiUrl}/market/history?days=30&profession=${encodeURIComponent(regProf)}`),
  ])

  const DEMO_SESSION_ID = 'demo-audit-session-0001'
  const REG_SESSION_ID = 'regular-audit-session-0002'
  const PREV_SESSION_ID = 'previous-audit-session-0003'

  const demoResults = {
    ...demoRec,
    session_id: DEMO_SESSION_ID,
    _formData: { skills: DEMO_SKILLS },
    _isDemo: true,
    created_at: '2026-12-16T09:30:00Z',
  }
  const regularResults = {
    ...regRec,
    session_id: REG_SESSION_ID,
    _formData: { skills: REGULAR_SKILLS },
    _isDemo: false,
    created_at: '2026-12-16T10:15:00Z',
  }
  const previousResults = {
    ...demoRec,
    session_id: PREV_SESSION_ID,
    top_profession: 'Data Scientist',
    _formData: { skills: ['Python', 'SQL', 'Pandas', 'scikit-learn'] },
    _isDemo: false,
    created_at: '2026-12-10T14:20:00Z',
  }

  const sampleReviews = {
    items: [
      {
        id: 'rev-1',
        type: 'review',
        rating: 5,
        message: 'Понятное сравнение вакансий в Казахстане и удалённых позиций. Сразу видно, какой один навык откроет больше всего вакансий.',
        developer_feedback: false,
        created_at: '2026-12-12T10:00:00Z',
      },
      {
        id: 'rev-2',
        type: 'review',
        rating: 4,
        message: 'Clear scoring breakdown without black-box guesses. Useful course filtering by language and certificate.',
        developer_feedback: true,
        created_at: '2026-12-08T15:30:00Z',
      },
    ],
    has_more: true,
  }

  const sampleFeatures = {
    items: [
      {
        id: 'feat-1',
        type: 'feature',
        title: 'Фильтр вакансий по городам Казахстана (Астана, Алматы)',
        message: 'Было бы удобно отдельно фильтровать офисные вакансии по городу и гибридному формату.',
        development_status: 'planned',
        votes: 14,
        voted: false,
        developer_feedback: false,
        created_at: '2026-12-11T12:00:00Z',
      },
      {
        id: 'feat-2',
        type: 'feature',
        title: 'Export skill gaps to Markdown checklist',
        message: 'Allow copying only missing skills with course links into Notion or GitHub issues.',
        development_status: 'in_progress',
        votes: 9,
        voted: true,
        developer_feedback: true,
        created_at: '2026-12-05T09:00:00Z',
      },
    ],
    has_more: false,
  }

  const sampleRoadmapIdeas = {
    items: [
      {
        id: 'idea-1',
        title: 'Фильтр вакансий по городам Казахстана',
        roadmap_key: 'market-refresh',
        development_status: 'planned',
        votes: 14,
        developer_feedback: false,
      },
      {
        id: 'idea-2',
        title: 'More granular backend & MLOps career tracks',
        roadmap_key: 'more-careers',
        development_status: 'in_progress',
        votes: 11,
        developer_feedback: true,
      },
    ],
  }

  const historyItems = [
    {
      id: 'hist-1',
      createdAt: '2026-12-16T10:15:00Z',
      top_profession: regularResults.top_profession,
      selectedProfession: regularResults.top_profession,
      results: regularResults,
      progress: { done: ['programming::python', 'databases::sql'], categoryOrder: [], skillOrders: {} },
    },
    {
      id: 'hist-2',
      createdAt: '2026-12-10T14:20:00Z',
      top_profession: 'Data Scientist',
      selectedProfession: 'Data Scientist',
      results: previousResults,
      progress: { done: ['libraries::pandas'], categoryOrder: [], skillOrders: {} },
    },
  ]

  return {
    DEMO_SESSION_ID,
    REG_SESSION_ID,
    PREV_SESSION_ID,
    regProf,
    market: {
      'all:30': market30,
      'all:14': market14,
      'all:7': market7,
      'Data Analyst:30': single30,
      'Data Analyst:14': single14,
      'Data Analyst:7': single7,
      [`${regProf}:30`]: singleProfMarket,
    },
    matches: {
      'Data Analyst': demoMatches,
      [regProf]: regMatches,
      'Data Scientist': altMatches,
    },
    demoResults,
    regularResults,
    previousResults,
    sampleReviews,
    sampleFeatures,
    sampleRoadmapIdeas,
    historyItems,
  }
}

// Full scenario list covering every route, tab, modal, drawer, and state in the specification
const SCENARIOS = [
  // Public pages & navbar/footer
  { slug: 'landing', path: '/', auth: 'guest', fullPage: true },
  {
    slug: 'navbar-menu',
    path: '/',
    auth: 'guest',
    lastResult: true,
    fullPage: false,
    act: async (page, combo) => {
      if (combo.width <= 640) {
        const btn = page.locator('nav button[aria-controls]')
        if (await btn.count()) await btn.click()
      }
    },
  },
  { slug: 'market-all-30', path: '/market', auth: 'guest', fullPage: true },
  {
    slug: 'market-all-14',
    path: '/market',
    auth: 'guest',
    fullPage: false,
    act: async page => {
      const buttons = page.locator('main [role="group"] button')
      if ((await buttons.count()) >= 2) await buttons.nth(1).click()
    },
  },
  {
    slug: 'market-all-7',
    path: '/market',
    auth: 'guest',
    fullPage: false,
    act: async page => {
      const buttons = page.locator('main [role="group"] button')
      if ((await buttons.count()) >= 1) await buttons.nth(0).click()
    },
  },
  {
    slug: 'market-single-30',
    path: '/market',
    auth: 'guest',
    fullPage: true,
    act: async page => {
      await page.locator('main select').selectOption('Data Analyst')
    },
  },
  {
    slug: 'market-single-14',
    path: '/market',
    auth: 'guest',
    fullPage: false,
    act: async page => {
      await page.locator('main select').selectOption('Data Analyst')
      const buttons = page.locator('main [role="group"] button')
      if ((await buttons.count()) >= 2) await buttons.nth(1).click()
    },
  },
  {
    slug: 'market-single-7',
    path: '/market',
    auth: 'guest',
    fullPage: false,
    act: async page => {
      await page.locator('main select').selectOption('Data Analyst')
      const buttons = page.locator('main [role="group"] button')
      if ((await buttons.count()) >= 1) await buttons.nth(0).click()
    },
  },
  { slug: 'about', path: '/about', auth: 'guest', fullPage: true },
  { slug: 'changelog', path: '/changelog', auth: 'guest', fullPage: true },
  { slug: 'roadmap', path: '/roadmap', auth: 'guest', fullPage: true },
  { slug: 'feedback', path: '/feedback', auth: 'guest', fullPage: true },
  {
    slug: 'feedback-features',
    path: '/feedback',
    auth: 'user',
    fullPage: true,
    act: async page => {
      await page.locator('#tab-feature').click()
    },
  },
  {
    slug: 'feedback-modal',
    path: '/feedback',
    auth: 'guest',
    fullPage: false,
    act: async page => {
      await page.locator('header.publicHeading button.v3PrimaryBtn').click()
    },
  },
  { slug: 'privacy', path: '/privacy', auth: 'guest', fullPage: true },
  { slug: 'terms', path: '/terms', auth: 'guest', fullPage: true },
  { slug: 'contact', path: '/contact', auth: 'guest', fullPage: true },
  { slug: 'disclaimer', path: '/disclaimer', auth: 'guest', fullPage: true },

  // Auth & Account
  { slug: 'login', path: '/#login', auth: 'guest', fullPage: true },
  { slug: 'account-history', path: '/#account', auth: 'user', historyMode: 'filled', fullPage: true },
  { slug: 'account-empty', path: '/#account', auth: 'user', historyMode: 'empty', fullPage: true },

  // Profile form (#profile)
  { slug: 'profile-empty', path: '/#profile', auth: 'guest', fullPage: true },
  {
    slug: 'profile-skills',
    path: '/#profile',
    auth: 'guest',
    fullPage: true,
    act: async page => {
      await page.locator('form#career-profile').waitFor()
      // Click "Use demo profile" to populate skills & demo notice, then open autocomplete
      const demoBtn = page.locator('button').filter({ hasText: /demo|демо/i }).first()
      if (await demoBtn.count()) await demoBtn.click()
      const input = page.locator('input[role="combobox"]')
      await input.click()
      await input.fill('Py')
    },
  },
  {
    slug: 'profile-resume',
    path: '/#profile',
    auth: 'guest',
    fullPage: true,
    act: async page => {
      const fileInput = page.locator('input[type="file"]')
      await fileInput.setInputFiles({
        name: 'danial-cv.txt',
        mimeType: 'text/plain',
        buffer: Buffer.from('Machine Learning Engineer\nSkills: Python, SQL, PostgreSQL, FastAPI, Docker, PyTorch, Git'),
      })
      await page.locator('[role="status"]').last().waitFor({ timeout: 3000 }).catch(() => {})
    },
  },
  {
    slug: 'profile-error',
    path: '/#profile',
    auth: 'guest',
    apiErrorMode: 'recommend',
    fullPage: true,
    act: async page => {
      // Trigger empty validation error first
      await page.locator('form#career-profile button[type="submit"]').click()
    },
  },
  {
    slug: 'profile-api-error',
    path: '/#profile',
    auth: 'guest',
    apiErrorMode: 'recommend',
    fullPage: false,
    act: async page => {
      const quickBtn = page.locator('form#career-profile button').filter({ hasText: 'Python' }).first()
      await quickBtn.click()
      await page.locator('form#career-profile button[type="submit"]').click()
      await page.locator('.appError').waitFor({ timeout: 3000 }).catch(() => {})
    },
  },

  // Results: regular vs demo & 4 tabs
  { slug: 'results-overview', path: '/#results/regular-audit-session-0002', auth: 'user', historyMode: 'filled', fullPage: true },
  { slug: 'results-demo-overview', path: '/#results/demo-audit-session-0001', auth: 'guest', isDemo: true, fullPage: true },
  {
    slug: 'results-professions',
    path: '/#results/regular-audit-session-0002',
    auth: 'user',
    historyMode: 'filled',
    fullPage: true,
    act: async page => {
      await page.locator('#results-tab-all').click()
      const rows = page.locator('button[data-profession]')
      if ((await rows.count()) > 1) await rows.nth(1).click()
    },
  },
  {
    slug: 'results-roadmap',
    path: '/#results/regular-audit-session-0002',
    auth: 'user',
    historyMode: 'filled',
    fullPage: true,
    act: async page => {
      await page.locator('#results-tab-roadmap').click()
      const depSummary = page.locator('#results-panel details summary').first()
      if (await depSummary.count()) await depSummary.click()
    },
  },
  {
    slug: 'results-history',
    path: '/#results/regular-audit-session-0002',
    auth: 'user',
    historyMode: 'filled',
    fullPage: true,
    act: async page => {
      await page.locator('#results-tab-history').click()
      const fbSummary = page.locator('[class*="historyFeedback"] > summary').first()
      if (await fbSummary.count()) await fbSummary.click()
    },
  },

  // Results interactive elements
  {
    slug: 'results-more-menu',
    path: '/#results/demo-audit-session-0001',
    auth: 'guest',
    isDemo: true,
    fullPage: false,
    act: async (page, combo) => {
      const more = page.locator('header[class*="topbar"] details summary').first()
      if (await more.count()) await more.click()
      if (combo.width <= 960) {
        await more.scrollIntoViewIfNeeded().catch(() => {})
      }
    },
  },
  {
    slug: 'results-assistant-free',
    path: '/#results/regular-audit-session-0002',
    auth: 'user',
    trialMode: 'active',
    fullPage: false,
    act: async page => {
      await page.locator('[data-assistant-open]').click()
      await page.locator('dialog[open]').waitFor()
      const checkbox = page.locator('.previewConsentCompact input[type="checkbox"]')
      if (await checkbox.count()) {
        await checkbox.check()
        const chip = page.locator('.suggestionChip').first()
        if (await chip.count()) await chip.click()
      }
    },
  },
  {
    slug: 'results-assistant-free-guest',
    path: '/#results/demo-audit-session-0001',
    auth: 'guest',
    isDemo: true,
    fullPage: false,
    act: async page => {
      await page.locator('[data-assistant-open]').click()
      await page.locator('dialog[open]').waitFor()
    },
  },
  {
    slug: 'results-assistant-byok',
    path: '/#results/demo-audit-session-0001',
    auth: 'guest',
    isDemo: true,
    fullPage: false,
    act: async page => {
      await page.locator('[data-assistant-open]').click()
      await page.locator('dialog[open]').waitFor()
      await page.locator('button[data-mode="byok"]').click()
    },
  },
  {
    slug: 'results-assistant-byok-chat',
    path: '/#results/regular-audit-session-0002',
    auth: 'user',
    chatMock: true,
    fullPage: false,
    act: async page => {
      await page.locator('[data-assistant-open]').click()
      await page.locator('dialog[open]').waitFor()
      await page.locator('button[data-mode="byok"]').click()
      const keyInput = page.locator('dialog[open] #llm-api-key')
      if (await keyInput.isVisible()) {
        await keyInput.fill('AIzaSyFakeAuditTestKey1234567890')
        await keyInput.press('Enter')
      }
      const suggestion = page.locator('dialog[open] [class*="chatSuggestions"] button').first()
      if (await suggestion.count()) await suggestion.click()
      await page.waitForTimeout(150)
    },
  },
  {
    slug: 'results-course-modal',
    path: '/#results/regular-audit-session-0002',
    auth: 'user',
    fullPage: false,
    act: async page => {
      await page.locator('#results-tab-roadmap').click()
      const courseBtn = page.locator('#results-panel button').filter({ has: page.locator('span') }).nth(4)
      const detailsLabel = page.locator('#results-panel [class*="courseDetailsLabel"]').first()
      if (await detailsLabel.count()) await detailsLabel.click()
      else if (await courseBtn.count()) await courseBtn.click()
      await page.locator('[role="dialog"][aria-labelledby="learning-course-title"]').waitFor({ timeout: 3000 }).catch(() => {})
    },
  },
  {
    slug: 'results-course-filters',
    path: '/#results/regular-audit-session-0002',
    auth: 'user',
    courseFilterMock: 'empty',
    fullPage: false,
    act: async page => {
      await page.locator('#results-tab-roadmap').click()
      const selects = page.locator('#results-panel select')
      if ((await selects.count()) >= 3) {
        await selects.nth(0).selectOption('with')
        await selects.nth(1).selectOption('free')
        await selects.nth(2).selectOption('kk')
      }
      await page.waitForTimeout(150)
    },
  },
  {
    slug: 'results-how-calculated',
    path: '/#results/regular-audit-session-0002',
    auth: 'user',
    fullPage: false,
    act: async page => {
      const gapDetails = page.locator('#results-panel header details summary').first()
      if (await gapDetails.count()) await gapDetails.click()
      const howBtn = page.locator('[data-rank-index] button')
      if (await howBtn.count()) await howBtn.click()
    },
  },
  {
    slug: 'results-vacancies-pagination',
    path: '/#results/demo-audit-session-0001',
    auth: 'guest',
    isDemo: true,
    fullPage: false,
    act: async page => {
      const nav = page.locator('[class*="paginationBar"] nav').first()
      await nav.waitFor({ timeout: 5000 }).catch(() => {})
      if (await nav.count()) {
        const page2 = nav.locator('button').filter({ hasText: '2' }).first()
        if (await page2.count()) await page2.click()
        await page.waitForTimeout(120)
        await nav.evaluate(el => el.scrollIntoView({ behavior: 'instant', block: 'center' }))
      }
    },
  },

  // Data & route states: skeleton, empty, error, resultUnavailable, 404
  {
    slug: 'state-skeleton',
    path: '/#results/slow-loading-session',
    auth: 'guest',
    slowState: true,
    fullPage: false,
  },
  {
    slug: 'state-empty',
    path: '/feedback',
    auth: 'guest',
    feedbackMode: 'empty',
    fullPage: false,
  },
  {
    slug: 'state-error',
    path: '/market',
    auth: 'guest',
    apiErrorMode: 'market',
    fullPage: false,
  },
  {
    slug: 'state-result-unavailable',
    path: '/#results/missing-expired-session',
    auth: 'guest',
    fullPage: true,
  },
  {
    slug: 'state-404',
    path: '/nonexistent-route-404',
    auth: 'guest',
    fullPage: false,
  },
]

// In-page DOM computed style & layout audit function
function collectDomAudit(meta) {
  const SKIP_TAGS = new Set([
    'SCRIPT', 'STYLE', 'NOSCRIPT', 'META', 'LINK', 'HEAD', 'TITLE', 'BR', 'WBR',
    'PATH', 'CIRCLE', 'RECT', 'LINE', 'POLYLINE', 'POLYGON', 'DEFS', 'G', 'CLIPPATH', 'STOP', 'LINEARGRADIENT',
  ])

  const parseRgba = str => {
    if (!str || str === 'transparent') return [0, 0, 0, 0]
    const m = str.match(/rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)(?:[,/\s]+([\d.]+))?\s*\)/)
    if (!m) return [0, 0, 0, 0]
    return [Number(m[1]), Number(m[2]), Number(m[3]), m[4] === undefined ? 1 : Number(m[4])]
  }

  const blend = (fg, bg) => {
    const a = fg[3] + bg[3] * (1 - fg[3])
    if (a <= 0) return [0, 0, 0, 0]
    return [
      (fg[0] * fg[3] + bg[0] * bg[3] * (1 - fg[3])) / a,
      (fg[1] * fg[3] + bg[1] * bg[3] * (1 - fg[3])) / a,
      (fg[2] * fg[3] + bg[2] * bg[3] * (1 - fg[3])) / a,
      a,
    ]
  }

  const toHex = rgb =>
    '#' +
    [rgb[0], rgb[1], rgb[2]]
      .map(v => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, '0'))
      .join('')
      .toUpperCase()

  const luminance = rgb => {
    const chan = [rgb[0], rgb[1], rgb[2]].map(v => {
      const s = v / 255
      return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4)
    })
    return 0.2126 * chan[0] + 0.7152 * chan[1] + 0.0722 * chan[2]
  }

  const contrastRatio = (fg, bg) => {
    const l1 = luminance(fg)
    const l2 = luminance(bg)
    const bright = Math.max(l1, l2)
    const dark = Math.min(l1, l2)
    return Number(((bright + 0.05) / (dark + 0.05)).toFixed(2))
  }

  const effectiveBackground = el => {
    const layers = []
    let cur = el
    while (cur && cur.nodeType === 1) {
      const bg = parseRgba(getComputedStyle(cur).backgroundColor)
      if (bg[3] > 0) layers.push(bg)
      if (bg[3] >= 0.99) break
      cur = cur.parentElement
    }
    const rootBg = document.documentElement.dataset.theme === 'light' ? [250, 250, 250, 1] : [10, 10, 11, 1]
    let acc = rootBg
    for (let i = layers.length - 1; i >= 0; i -= 1) {
      acc = blend(layers[i], acc)
    }
    return acc
  }

  const shortSelector = el => {
    const tag = el.tagName.toLowerCase()
    const id = el.id ? `#${el.id}` : ''
    const cls = typeof el.className === 'string' && el.className.trim()
      ? '.' + el.className.trim().split(/\s+/).slice(0, 2).map(c => c.replace(/^_+|_[a-zA-Z0-9]{5,}$/g, '')).join('.')
      : ''
    return `${tag}${id}${cls}`
  }

  const hasDirectText = el => {
    for (const node of el.childNodes) {
      if (node.nodeType === 3 && node.textContent.trim().length > 0) return true
    }
    return false
  }

  const openModal = document.querySelector('dialog[open], [role="dialog"][aria-modal="true"]')

  const fonts = {}
  const fontSizes = {}
  const fontWeights = {}
  const lineHeights = {}
  const paddings = {}
  const margins = {}
  const radii = {}
  const textColors = {}
  const bgColors = {}
  const controls = []
  const headings = []
  const icons = []
  const smallTexts = []
  const longLines = []
  const missingTabular = []
  const nonInterFonts = []
  const offGridSpacings = []
  const contrastFailures = []
  const nonDataColors = []
  const nestedCards = []
  const overflows = []
  const truncations = []
  let primaryButtonCount = 0

  const bump = (map, key, sample) => {
    if (!key) return
    if (!map[key]) map[key] = { count: 0, samples: [] }
    map[key].count += 1
    if (sample && map[key].samples.length < 4 && !map[key].samples.includes(sample)) {
      map[key].samples.push(sample)
    }
  }

  const isCardLike = (el, cs) => {
    const bw = parseFloat(cs.borderTopWidth) || 0
    const bc = parseRgba(cs.borderTopColor)
    const bg = parseRgba(cs.backgroundColor)
    const r = parseFloat(cs.borderTopLeftRadius) || 0
    return bw >= 1 && bc[3] > 0.05 && bg[3] > 0.2 && r >= 6 && !['BUTTON', 'INPUT', 'SELECT', 'TEXTAREA', 'A'].includes(el.tagName)
  }

  const all = document.querySelectorAll('*')
  for (const el of all) {
    if (SKIP_TAGS.has(el.tagName)) continue
    if (el.classList?.contains('visuallyHidden')) continue
    // If a modal/drawer is open, still inspect visible page or focus on visible nodes
    const cs = getComputedStyle(el)
    if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) continue
    const rect = el.getBoundingClientRect()
    if (rect.width <= 0.5 || rect.height <= 0.5) continue

    const sel = shortSelector(el)
    const tag = el.tagName.toLowerCase()

    // SVG icon check
    if (tag === 'svg') {
      if (rect.width <= 64 && rect.height <= 64) {
        const sw = el.getAttribute('stroke-width') || el.querySelector('[stroke-width]')?.getAttribute('stroke-width') || cs.strokeWidth || ''
        icons.push({
          selector: shortSelector(el.parentElement || el) + ' > svg',
          size: `${Math.round(rect.width)}x${Math.round(rect.height)}`,
          strokeWidth: String(sw),
        })
      }
      continue
    }

    // Viewport overflow check
    if (rect.right > window.innerWidth + 1.5 || rect.left < -1.5) {
      // Ignore intentionally off-canvas or horizontal scroll containers' inner content
      let insideScrollable = false
      let p = el.parentElement
      while (p && p !== document.body) {
        const pcs = getComputedStyle(p)
        if (['auto', 'scroll', 'hidden', 'clip'].includes(pcs.overflowX)) {
          insideScrollable = true
          break
        }
        p = p.parentElement
      }
      if (!insideScrollable) {
        overflows.push({
          selector: sel,
          left: Math.round(rect.left),
          right: Math.round(rect.right),
          viewport: window.innerWidth,
        })
      }
    }

    const directText = hasDirectText(el)
    const isFormField = ['INPUT', 'SELECT', 'TEXTAREA', 'BUTTON'].includes(el.tagName)
    const textSample = (el.innerText || el.getAttribute('aria-label') || el.getAttribute('placeholder') || '').trim().replace(/\s+/g, ' ').slice(0, 60)

    if (directText || isFormField) {
      const fsPx = Number(parseFloat(cs.fontSize).toFixed(2))
      const fw = cs.fontWeight
      const lhRaw = cs.lineHeight === 'normal' ? Number((fsPx * 1.2).toFixed(2)) : Number(parseFloat(cs.lineHeight).toFixed(2))
      const lhRatio = fsPx ? Number((lhRaw / fsPx).toFixed(2)) : 0
      const familyFirst = cs.fontFamily.split(',')[0].replace(/['"]/g, '').trim()

      bump(fonts, familyFirst, sel)
      bump(fontSizes, `${fsPx}px`, sel)
      bump(fontWeights, fw, sel)
      bump(lineHeights, `${lhRaw}px (${lhRatio})`, sel)

      if (fsPx < 12) {
        smallTexts.push({ selector: sel, fontSize: `${fsPx}px`, text: textSample })
      }
      if (!cs.fontFamily.toLowerCase().includes('inter')) {
        nonInterFonts.push({ selector: sel, fontFamily: cs.fontFamily, text: textSample })
      }
      if (/\d/.test(textSample) && !cs.fontVariantNumeric.includes('tabular-nums') && !cs.fontFeatureSettings.includes('tnum')) {
        missingTabular.push({ selector: sel, fontVariantNumeric: cs.fontVariantNumeric, text: textSample })
      }

      // Contrast check on visible text
      if (textSample.length > 0 && parseFloat(cs.opacity) >= 0.8) {
        const fg = parseRgba(cs.color)
        const bg = effectiveBackground(el)
        const blendedFg = fg[3] < 1 ? blend(fg, bg) : fg
        const fgHex = toHex(blendedFg)
        const bgHex = toHex(bg)
        bump(textColors, fgHex, sel)
        const ratio = contrastRatio(blendedFg, bg)
        const isLarge = fsPx >= 24 || (fsPx >= 18.66 && Number(fw) >= 600)
        const minRatio = isLarge ? 3.0 : 4.5
        const isDisabled = el.matches(':disabled') || el.closest(':disabled, [aria-disabled="true"]')
        if (!isDisabled && ratio < minRatio) {
          contrastFailures.push({
            selector: sel,
            fg: fgHex,
            bg: bgHex,
            ratio,
            required: minRatio,
            fontSize: `${fsPx}px`,
            text: textSample,
          })
        }

        // Check non-monochrome hue in text (saturation delta > 22)
        const maxC = Math.max(blendedFg[0], blendedFg[1], blendedFg[2])
        const minC = Math.min(blendedFg[0], blendedFg[1], blendedFg[2])
        if (maxC - minC > 22) {
          nonDataColors.push({ kind: 'text', selector: sel, color: fgHex, text: textSample })
        }
      }

      // Line length (> ~75 chars per line) on prose elements
      if (['P', 'LI', 'DD', 'BLOCKQUOTE'].includes(el.tagName)) {
        const fullText = (el.innerText || '').trim().replace(/\s+/g, ' ')
        if (fullText.length > 82 && lhRaw > 0) {
          const lines = Math.max(1, Math.round(rect.height / lhRaw))
          const charsPerLine = Math.round(fullText.length / lines)
          if (charsPerLine > 78) {
            longLines.push({
              selector: sel,
              charsPerLine,
              totalChars: fullText.length,
              widthPx: Math.round(rect.width),
              text: fullText.slice(0, 70),
            })
          }
        }
      }

      // Text truncation / clipping check
      if (
        (cs.overflowX === 'hidden' || cs.overflowX === 'clip' || cs.textOverflow === 'ellipsis') &&
        el.scrollWidth > el.clientWidth + 2 &&
        textSample.length > 0
      ) {
        truncations.push({
          selector: sel,
          clientWidth: el.clientWidth,
          scrollWidth: el.scrollWidth,
          text: textSample,
        })
      }
    }

    // Background & radii & spacing inventory
    const bg = parseRgba(cs.backgroundColor)
    if (bg[3] > 0.05) {
      const hex = toHex(bg[3] < 1 ? blend(bg, effectiveBackground(el.parentElement)) : bg)
      bump(bgColors, hex, sel)
      const maxC = Math.max(bg[0], bg[1], bg[2])
      const minC = Math.min(bg[0], bg[1], bg[2])
      if (maxC - minC > 22) {
        nonDataColors.push({ kind: 'bg', selector: sel, color: hex, text: textSample })
      }
    }

    const r = cs.borderTopLeftRadius
    if (r && r !== '0px') bump(radii, r, sel)

    const padVals = [cs.paddingTop, cs.paddingRight, cs.paddingBottom, cs.paddingLeft].map(v => Math.round(parseFloat(v) || 0))
    if (padVals.some(v => v > 0)) {
      const padKey = `${padVals[0]} ${padVals[1]} ${padVals[2]} ${padVals[3]}`
      bump(paddings, padKey, sel)
      for (const v of padVals) {
        if (v > 0 && v % 4 !== 0 && v !== 9999) {
          offGridSpacings.push({ prop: 'padding', value: `${v}px`, full: padKey, selector: sel })
          break
        }
      }
    }

    const marVals = [cs.marginTop, cs.marginRight, cs.marginBottom, cs.marginLeft].map(v => Math.round(parseFloat(v) || 0))
    const isAutoCentered = marVals[1] > 40 && Math.abs(marVals[1] - marVals[3]) <= 2
    if (marVals.some(v => v !== 0) && !isAutoCentered) {
      const marKey = `${marVals[0]} ${marVals[1]} ${marVals[2]} ${marVals[3]}`
      bump(margins, marKey, sel)
      for (const v of [marVals[0], marVals[2]]) {
        if (v > 0 && v % 4 !== 0) {
          offGridSpacings.push({ prop: 'margin', value: `${v}px`, full: marKey, selector: sel })
          break
        }
      }
    }

    // Card-in-card nesting check
    if (isCardLike(el, cs)) {
      let p = el.parentElement
      let depth = 0
      while (p && p !== document.body && depth < 5) {
        const pcs = getComputedStyle(p)
        if (isCardLike(p, pcs)) {
          nestedCards.push({
            outer: shortSelector(p),
            inner: sel,
            outerRadius: pcs.borderTopLeftRadius,
            innerRadius: cs.borderTopLeftRadius,
          })
          break
        }
        p = p.parentElement
        depth += 1
      }
    }

    // Headings check
    if (/^H[1-6]$/.test(el.tagName)) {
      headings.push({
        level: Number(el.tagName[1]),
        tag,
        fontSize: `${Number(parseFloat(cs.fontSize).toFixed(2))}px`,
        fontWeight: cs.fontWeight,
        lineHeight: cs.lineHeight,
        text: textSample,
        selector: sel,
      })
    }

    // Controls & Buttons inventory
    const isButtonLink =
      el.tagName === 'A' &&
      (bg[3] > 0.1 || (parseFloat(cs.borderTopWidth) >= 1 && parseRgba(cs.borderTopColor)[3] > 0.1))
    const isControl =
      ['BUTTON', 'SELECT', 'TEXTAREA'].includes(el.tagName) ||
      (el.tagName === 'INPUT' && !['hidden', 'checkbox', 'radio', 'file'].includes(el.type)) ||
      el.tagName === 'SUMMARY' ||
      el.getAttribute('role') === 'tab' ||
      isButtonLink

    if (isControl && (!openModal || openModal.contains(el))) {
      const h = Math.round(rect.height)
      const w = Math.round(rect.width)
      const parentW = el.parentElement ? Math.round(el.parentElement.getBoundingClientRect().width) : w
      const bgHex = bg[3] > 0.1 ? toHex(bg) : 'transparent'
      const fgHex = toHex(parseRgba(cs.color))
      const isPrimary =
        (document.documentElement.dataset.theme === 'dark' && ['#FAFAFA', '#EDEDEF', '#FFFFFF', '#E4E4E7'].includes(bgHex)) ||
        (document.documentElement.dataset.theme === 'light' && ['#09090B', '#18181B', '#27272A'].includes(bgHex))

      if (isPrimary && ['BUTTON', 'A'].includes(el.tagName)) {
        primaryButtonCount += 1
      }

      controls.push({
        tag,
        type: el.getAttribute('type') || el.getAttribute('role') || '',
        selector: sel,
        label: textSample.slice(0, 40),
        height: h,
        width: w,
        parentWidth: parentW,
        fullWidth: parentW > 260 && w / parentW > 0.94 && !['INPUT', 'SELECT', 'TEXTAREA', 'SUMMARY'].includes(el.tagName),
        padding: `${padVals[0]} ${padVals[1]} ${padVals[2]} ${padVals[3]}`,
        radius: cs.borderTopLeftRadius,
        fontSize: `${Number(parseFloat(cs.fontSize).toFixed(2))}px`,
        fontWeight: cs.fontWeight,
        bg: bgHex,
        fg: fgHex,
        isPrimary,
      })
    }
  }

  // Container & Left-Edge Alignment measurements
  const measureEdge = selector => {
    const node = document.querySelector(selector)
    if (!node) return null
    const r = node.getBoundingClientRect()
    if (r.width <= 0 || r.height <= 0) return null
    const cs = getComputedStyle(node)
    const padL = parseFloat(cs.paddingLeft) || 0
    const padR = parseFloat(cs.paddingRight) || 0
    return {
      selector,
      boxLeft: Math.round(r.left),
      boxRight: Math.round(r.right),
      boxWidth: Math.round(r.width),
      contentLeft: Math.round(r.left + padL),
      contentRight: Math.round(r.right - padR),
      contentWidth: Math.round(r.width - padL - padR),
    }
  }

  const alignment = {
    viewportWidth: window.innerWidth,
    docScrollWidth: document.documentElement.scrollWidth,
    hasHorizontalScroll: document.documentElement.scrollWidth > window.innerWidth + 1,
    navbarInner: measureEdge('nav [class*="inner"]'),
    navbarLogo: measureEdge('nav [class*="logo"]'),
    publicMain: measureEdge('main.betaPage, main[class*="page"], [class*="pageLayout"], [class*="landing"] > section:first-of-type'),
    footer: measureEdge('footer'),
    shellSidebar: measureEdge('aside[class*="sidebar"]'),
    shellTopbar: measureEdge('header[class*="topbar"]'),
    shellCrumbs: measureEdge('nav[class*="crumbs"]'),
    shellActions: measureEdge('header[class*="topbar"] [class*="actions"]'),
    resultsMain: measureEdge('[class*="content"] > [class*="main"]'),
  }

  return {
    meta,
    alignment,
    primaryButtonCount,
    headings,
    controls,
    icons,
    smallTexts,
    longLines,
    missingTabular,
    nonInterFonts,
    offGridSpacings,
    contrastFailures,
    nonDataColors,
    nestedCards,
    overflows,
    truncations,
    frequencies: {
      fonts,
      fontSizes,
      fontWeights,
      lineHeights,
      paddings,
      margins,
      radii,
      textColors,
      bgColors,
    },
  }
}

async function setupContextRoutes(context, fixtures, scenarioStateRef) {
  await context.route('**/*', async route => {
    const req = route.request()
    const url = req.url()
    const parsed = new URL(url)
    const pathname = parsed.pathname
    const sc = scenarioStateRef.current || {}

    // Block external Supabase Auth traffic when running mocked local auth
    if (parsed.hostname.endsWith('supabase.co') && pathname.startsWith('/auth/v1/')) {
      if (sc.auth === 'user') {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            id: '00000000-0000-0000-0000-000000000001',
            aud: 'authenticated',
            role: 'authenticated',
            email: 'aidar.kassymov@careerflow.local',
            user_metadata: { full_name: 'Aidar Kassymov' },
          }),
        })
      }
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({}) })
    }

    // Intercept API calls to port 8077 / 8000 for deterministic, fast, rate-limit-free replay
    const isApi =
      parsed.port === '8077' ||
      parsed.port === '8000' ||
      pathname.startsWith('/market/history') ||
      pathname.startsWith('/vacancies/matches') ||
      pathname.startsWith('/recommend') ||
      pathname.startsWith('/api/feedback') ||
      pathname.startsWith('/api/roadmap') ||
      pathname.startsWith('/ai/preview') ||
      pathname.startsWith('/courses/filter') ||
      pathname.startsWith('/chat/stream') ||
      pathname.startsWith('/parse-resume')

    if (!isApi) return route.continue()

    if (pathname === '/market/history') {
      if (sc.apiErrorMode === 'market') {
        return route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: 'Failed' }) })
      }
      const days = parsed.searchParams.get('days') || '30'
      const prof = parsed.searchParams.get('profession') || 'all'
      const body = fixtures.market[`${prof}:${days}`] || fixtures.market['Data Analyst:30'] || fixtures.market['all:30']
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
    }

    if (pathname === '/vacancies/matches') {
      let prof = 'Data Analyst'
      try {
        const post = JSON.parse(req.postData() || '{}')
        if (post.profession) prof = post.profession
      } catch {}
      const body = fixtures.matches[prof] || fixtures.matches['Data Analyst']
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
    }

    if (pathname === '/recommend') {
      if (sc.apiErrorMode === 'recommend') {
        return route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: 'API error' }) })
      }
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(fixtures.demoResults) })
    }

    if (pathname === '/recommendation/history') {
      const items = sc.historyMode === 'empty' ? [] : fixtures.historyItems
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ items }) })
    }

    const stateMatch = pathname.match(/^\/recommendation\/([^/]+)\/state$/)
    if (stateMatch) {
      const sid = decodeURIComponent(stateMatch[1])
      if (sc.slowState || sid === 'slow-loading-session') {
        // Hold request long enough to screenshot PageSkeleton cleanly
        await new Promise(r => setTimeout(r, 15000))
        return route.abort().catch(() => {})
      }
      if (sid === fixtures.DEMO_SESSION_ID) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ results: fixtures.demoResults, progress: { doneSkills: [] }, filters: {} }),
        })
      }
      if (sid === fixtures.REG_SESSION_ID) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            results: fixtures.regularResults,
            progress: { doneSkills: ['programming::python'] },
            filters: {},
          }),
        })
      }
      if (sid === fixtures.PREV_SESSION_ID) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ results: fixtures.previousResults, progress: {}, filters: {} }),
        })
      }
      return route.fulfill({ status: 404, contentType: 'application/json', body: JSON.stringify({ detail: 'Not found' }) })
    }

    if (/^\/recommendation\/[^/]+\/(progress|course-filters)$/.test(pathname)) {
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ status: 'ok' }) })
    }

    if (pathname === '/api/feedback') {
      if (sc.feedbackMode === 'empty') {
        return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ items: [], has_more: false }) })
      }
      const type = parsed.searchParams.get('type') || 'review'
      const body = type === 'feature' ? fixtures.sampleFeatures : fixtures.sampleReviews
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
    }

    if (pathname === '/api/roadmap') {
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(fixtures.sampleRoadmapIdeas) })
    }

    if (pathname === '/ai/preview') {
      if (req.method() === 'GET') {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ available: true, remaining: 2, total: 3 }),
        })
      }
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          response:
            'Начните с Tableau или Power BI: этот навык чаще всего встречается среди недостающих требований в открытых вакансиях Data Analyst.',
          remaining: 1,
          actions: [{ action: 'open_roadmap', profession: 'Data Analyst' }],
        }),
      })
    }

    if (pathname === '/chat/stream') {
      const sse = [
        'data: {"type":"thought","content":"Comparing user skills against Data Analyst and Backend Developer demand shares."}\n\n',
        'data: {"content":"У вас уже сильная база (Python, SQL, PostgreSQL, FastAPI, Docker). Следующий шаг с максимальной отдачей — изучить облачные инструменты и тестирование."}\n\n',
        'data: {"type":"action","action":{"action":"open_roadmap"}}\n\n',
        'data: [DONE]\n\n',
      ].join('')
      return route.fulfill({
        status: 200,
        headers: { 'Content-Type': 'text/event-stream' },
        body: sse,
      })
    }

    if (pathname === '/courses/filter') {
      if (sc.courseFilterMock === 'empty') {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ courses_by_skills: {} }),
        })
      }
      return route.continue()
    }

    if (pathname === '/parse-resume') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          role: 'Machine Learning Engineer',
          skills: ['Python', 'SQL', 'PostgreSQL', 'FastAPI', 'Docker', 'PyTorch', 'Git'],
        }),
      })
    }

    return route.continue()
  })
}

function mergeFrequencyMaps(target, source) {
  for (const [category, map] of Object.entries(source)) {
    if (!target[category]) target[category] = {}
    for (const [key, entry] of Object.entries(map)) {
      if (!target[category][key]) target[category][key] = { count: 0, samples: [] }
      target[category][key].count += entry.count
      for (const s of entry.samples) {
        if (target[category][key].samples.length < 6 && !target[category][key].samples.includes(s)) {
          target[category][key].samples.push(s)
        }
      }
    }
  }
}

function formatFreqTable(map, limit = 40) {
  const rows = Object.entries(map || {}).sort((a, b) => b[1].count - a[1].count)
  const total = rows.reduce((sum, [, v]) => sum + v.count, 0) || 1
  const lines = ['| Value | Count | Share | Where seen (sample selectors) |', '| --- | ---: | ---: | --- |']
  for (const [val, info] of rows.slice(0, limit)) {
    const share = ((info.count / total) * 100).toFixed(1) + '%'
    lines.push(`| \`${val}\` | ${info.count} | ${share} | \`${info.samples.join('`, `')}\` |`)
  }
  return lines.join('\n')
}

async function main() {
  fs.mkdirSync(SCREENS_DIR, { recursive: true })
  const { chromium } = loadPlaywright()
  const sharp = loadSharp()
  const axeSource = resolveAxeSource()
  const executablePath = detectExecutablePath()
  const fixtures = await prefetchFixtures(args.apiUrl)

  const scenarios = args.filter
    ? SCENARIOS.filter(s => s.slug.includes(args.filter))
    : SCENARIOS

  const tasks = []
  for (const scenario of scenarios) {
    for (const combo of MATRIX) {
      tasks.push({ scenario, combo })
    }
  }

  // Also add backend raw 404 JSON verification tasks (375 & 1440 dark ru/en)
  if (!args.filter || 'state-404-backend'.includes(args.filter)) {
    for (const width of [375, 1440]) {
      tasks.push({
        scenario: {
          slug: 'state-404-backend',
          directUrl: `${args.apiUrl}/nonexistent-route-404`,
          auth: 'guest',
          fullPage: false,
        },
        combo: { width, theme: 'dark', lang: 'ru' },
      })
    }
  }

  console.log(
    `[ui-inventory] Running ${tasks.length} captures (${scenarios.length} scenarios x ${MATRIX.length} combos) with concurrency=${args.concurrency}...`
  )

  const browser = await chromium.launch({
    headless: true,
    ...(executablePath ? { executablePath } : {}),
  })

  const aggregatedFreq = {}
  const pageAudits = []
  const axeViolationsByRule = {}
  const axeRuns = []
  let completed = 0

  let cursor = 0
  const workers = Array.from({ length: Math.min(args.concurrency, tasks.length) }, async (_, workerId) => {
    const scenarioStateRef = { current: null }
    const context = await browser.newContext({
      viewport: { width: 1440, height: 900 },
      reducedMotion: 'reduce',
    })
    await setupContextRoutes(context, fixtures, scenarioStateRef)

    // Pre-init script reads window.__UI_AUDIT_INIT__ via sessionStorage/cookie/localStorage set per task
    const page = await context.newPage()

    while (cursor < tasks.length) {
      const idx = cursor++
      const { scenario, combo } = tasks[idx]
      scenarioStateRef.current = scenario
      const height = VIEWPORT_HEIGHT[combo.width] || 900
      await page.setViewportSize({ width: combo.width, height })

      const screenName = `${scenario.slug}-${combo.width}-${combo.theme}-${combo.lang}.png`
      const screenPath = path.join(SCREENS_DIR, screenName)

      try {
        if (scenario.directUrl) {
          await page.goto(scenario.directUrl, { waitUntil: 'domcontentloaded', timeout: 15000 })
        } else {
          // Prime theme, lang, demo/last-result, and mocked local Supabase session before app scripts execute
          const initPayload = {
            theme: combo.theme,
            lang: combo.lang,
            auth: scenario.auth,
            isDemo: Boolean(scenario.isDemo),
            demoSessionId: fixtures.DEMO_SESSION_ID,
            lastResultId: scenario.lastResult ? fixtures.REG_SESSION_ID : null,
          }

          // Navigate to about:blank or set storage via init script + reload cleanly
          await context.clearCookies()
          const targetUrl = `${args.baseUrl}${scenario.path}`
          await page.goto(args.baseUrl + '/robots.txt', { waitUntil: 'domcontentloaded' })
          await page.evaluate(payload => {
            localStorage.clear()
            sessionStorage.clear()
            localStorage.setItem('theme', payload.theme)
            localStorage.setItem('lang', payload.lang)
            if (payload.isDemo) {
              sessionStorage.setItem('careerflow-demo-sessions', JSON.stringify([payload.demoSessionId]))
            }
            if (payload.lastResultId) {
              localStorage.setItem('careerflow-last-result', payload.lastResultId)
            }
            if (payload.auth === 'user') {
              const fakeSession = JSON.stringify({
                access_token: 'local-audit-access-token',
                refresh_token: 'local-audit-refresh-token',
                expires_in: 7200,
                expires_at: Math.floor(Date.now() / 1000) + 7200,
                token_type: 'bearer',
                user: {
                  id: '00000000-0000-0000-0000-000000000001',
                  aud: 'authenticated',
                  role: 'authenticated',
                  email: 'aidar.kassymov@careerflow.local',
                  user_metadata: { full_name: 'Aidar Kassymov' },
                },
              })
              // Populate any Supabase project storage key by checking existing or hooking Storage.getItem via known prefix
              window.__AUDIT_FAKE_SESSION__ = fakeSession
            } else {
              delete window.__AUDIT_FAKE_SESSION__
            }
          }, initPayload)

          // Ensure Storage.prototype.getItem returns fakeSession for sb-*-auth-token when scenario.auth === 'user'
          await page.addInitScript(() => {
            if (!window.__AUDIT_STORAGE_HOOKED__) {
              window.__AUDIT_STORAGE_HOOKED__ = true
              const origGet = Storage.prototype.getItem
              Storage.prototype.getItem = function (key) {
                if (this === localStorage && /^sb-.*-auth-token$/.test(String(key))) {
                  const active = sessionStorage.getItem('__audit_user_session__')
                  if (active) return active
                }
                return origGet.call(this, key)
              }
            }
          })

          if (scenario.auth === 'user') {
            await page.evaluate(() => {
              sessionStorage.setItem(
                '__audit_user_session__',
                JSON.stringify({
                  access_token: 'local-audit-access-token',
                  refresh_token: 'local-audit-refresh-token',
                  expires_in: 7200,
                  expires_at: Math.floor(Date.now() / 1000) + 7200,
                  token_type: 'bearer',
                  user: {
                    id: '00000000-0000-0000-0000-000000000001',
                    aud: 'authenticated',
                    role: 'authenticated',
                    email: 'aidar.kassymov@careerflow.local',
                    user_metadata: { full_name: 'Aidar Kassymov' },
                  },
                })
              )
            })
          }

          if (scenario.slowState) {
            await page.goto(targetUrl, { waitUntil: 'domcontentloaded', timeout: 20000 })
            await page.waitForFunction(() => (document.getElementById('root')?.children.length || 0) > 0, { timeout: 15000 })
            await page.waitForTimeout(150)
          } else {
            await page.goto(targetUrl, { waitUntil: 'networkidle', timeout: 25000 })
            await page.waitForFunction(() => (document.getElementById('root')?.children.length || 0) > 0, { timeout: 15000 })
            await page.waitForFunction(() => !document.querySelector('[aria-busy="true"]'), { timeout: 5000 }).catch(() => {})
          }

          await page.evaluate(() => (document.fonts ? document.fonts.ready : Promise.resolve()))
          if (scenario.act) {
            await scenario.act(page, combo)
            await page.waitForTimeout(150)
          } else {
            await page.waitForTimeout(80)
          }
        }

        if (!args.skipScreenshots && !(args.reuseScreenshots && fs.existsSync(screenPath))) {
          const rawPng = await page.screenshot({
            fullPage: Boolean(scenario.fullPage),
          })
          if (sharp) {
            const optimized = await sharp(rawPng)
              .png({ palette: true, quality: 88, compressionLevel: 9 })
              .toBuffer()
            fs.writeFileSync(screenPath, optimized)
          } else {
            fs.writeFileSync(screenPath, rawPng)
          }
        }

        // Collect DOM computed styles & layout diagnostics
        const domAudit = await page.evaluate(collectDomAudit, {
          slug: scenario.slug,
          width: combo.width,
          theme: combo.theme,
          lang: combo.lang,
          screen: `screens/${screenName}`,
        })

        mergeFrequencyMaps(aggregatedFreq, domAudit.frequencies)
        delete domAudit.frequencies
        pageAudits.push(domAudit)

        // Run axe-core on primary representative combinations (1440 & 375, dark & light, ru/en/kk)
        const shouldRunAxe =
          !scenario.directUrl &&
          ((combo.width === 1440 && (combo.lang === 'ru' || (combo.theme === 'dark' && combo.lang === 'kk'))) ||
            (combo.width === 375 && combo.lang === 'ru' && combo.theme === 'dark'))

        if (shouldRunAxe) {
          await page.evaluate(src => {
            if (!window.axe) {
              // eslint-disable-next-line no-eval
              ;(0, eval)(src)
            }
          }, axeSource)

          const axeResult = await page.evaluate(async () => {
            const res = await window.axe.run(document, {
              resultTypes: ['violations', 'incomplete'],
            })
            return {
              violations: res.violations.map(v => ({
                id: v.id,
                impact: v.impact,
                help: v.help,
                description: v.description,
                tags: v.tags,
                nodes: v.nodes.slice(0, 8).map(n => ({
                  target: n.target,
                  failureSummary: n.failureSummary,
                  html: n.html.slice(0, 180),
                })),
                nodeCount: v.nodes.length,
              })),
              incompleteCount: res.incomplete.length,
            }
          })

          axeRuns.push({
            slug: scenario.slug,
            width: combo.width,
            theme: combo.theme,
            lang: combo.lang,
            screen: `screens/${screenName}`,
            violationCount: axeResult.violations.length,
            violations: axeResult.violations,
          })

          for (const v of axeResult.violations) {
            if (!axeViolationsByRule[v.id]) {
              axeViolationsByRule[v.id] = {
                id: v.id,
                impact: v.impact,
                help: v.help,
                description: v.description,
                tags: v.tags,
                occurrences: 0,
                pages: [],
                sampleNodes: [],
              }
            }
            axeViolationsByRule[v.id].occurrences += v.nodeCount
            const label = `${scenario.slug} (${combo.width}-${combo.theme}-${combo.lang})`
            if (!axeViolationsByRule[v.id].pages.includes(label)) {
              axeViolationsByRule[v.id].pages.push(label)
            }
            for (const n of v.nodes) {
              if (axeViolationsByRule[v.id].sampleNodes.length < 6) {
                axeViolationsByRule[v.id].sampleNodes.push({ page: label, ...n })
              }
            }
          }
        }
      } catch (err) {
        console.error(`[worker ${workerId}] ERROR on ${screenName}:`, err.message)
      }

      completed += 1
      if (completed % 25 === 0 || completed === tasks.length) {
        console.log(`[ui-inventory] Progress: ${completed}/${tasks.length}`)
      }
    }

    await context.close()
  })

  await Promise.all(workers)
  await browser.close()

  // Aggregate control heights & dimensions table
  const controlVariants = {}
  for (const audit of pageAudits) {
    for (const c of audit.controls) {
      const key = `${c.tag}${c.type ? `[${c.type}]` : ''} | h=${c.height}px | pad=${c.padding} | r=${c.radius} | fs=${c.fontSize} | fw=${c.fontWeight}`
      if (!controlVariants[key]) {
        controlVariants[key] = { count: 0, samples: [], fullWidthCount: 0 }
      }
      controlVariants[key].count += 1
      if (c.fullWidth) controlVariants[key].fullWidthCount += 1
      const loc = `${audit.meta.slug}(${audit.meta.width}): ${c.selector} "${c.label}"`
      if (controlVariants[key].samples.length < 4 && !controlVariants[key].samples.includes(loc)) {
        controlVariants[key].samples.push(loc)
      }
    }
  }

  // Aggregate icon dimensions & stroke widths
  const iconVariants = {}
  for (const audit of pageAudits) {
    for (const ic of audit.icons) {
      const key = `${ic.size} | stroke=${ic.strokeWidth || 'none'}`
      if (!iconVariants[key]) iconVariants[key] = { count: 0, samples: [] }
      iconVariants[key].count += 1
      const loc = `${audit.meta.slug}: ${ic.selector}`
      if (iconVariants[key].samples.length < 4 && !iconVariants[key].samples.includes(loc)) {
        iconVariants[key].samples.push(loc)
      }
    }
  }

  // Extract unique diagnostics summaries
  const dedupeIssues = (extractor, keyFn) => {
    const map = new Map()
    for (const audit of pageAudits) {
      for (const item of extractor(audit)) {
        const k = keyFn(item, audit)
        if (!map.has(k)) {
          map.set(k, { ...item, firstSeen: audit.meta, count: 1 })
        } else {
          map.get(k).count += 1
        }
      }
    }
    return [...map.values()]
  }

  const summaryData = {
    generatedAt: new Date().toISOString(),
    totalCaptures: completed,
    frequencies: aggregatedFreq,
    controlVariants,
    iconVariants,
    smallTexts: dedupeIssues(a => a.smallTexts, i => `${i.selector}|${i.fontSize}`),
    nonInterFonts: dedupeIssues(a => a.nonInterFonts, i => `${i.selector}|${i.fontFamily}`),
    missingTabular: dedupeIssues(a => a.missingTabular, i => `${i.selector}|${i.fontVariantNumeric}`),
    longLines: dedupeIssues(a => a.longLines, (i, a) => `${a.meta.slug}|${a.meta.width}|${i.selector}`),
    offGridSpacings: dedupeIssues(a => a.offGridSpacings, i => `${i.prop}|${i.value}|${i.selector}`),
    contrastFailures: dedupeIssues(a => a.contrastFailures, (i, a) => `${a.meta.theme}|${i.selector}|${i.fg}|${i.bg}`),
    nonDataColors: dedupeIssues(a => a.nonDataColors, (i, a) => `${a.meta.theme}|${i.kind}|${i.selector}|${i.color}`),
    nestedCards: dedupeIssues(a => a.nestedCards, i => `${i.outer}>${i.inner}`),
    overflows: dedupeIssues(a => a.overflows, (i, a) => `${a.meta.slug}|${a.meta.width}|${a.meta.lang}|${i.selector}`),
    truncations: dedupeIssues(a => a.truncations, (i, a) => `${a.meta.slug}|${a.meta.width}|${a.meta.lang}|${i.selector}`),
    alignments: pageAudits
      .filter(a => a.meta.theme === 'dark' && a.meta.lang === 'ru')
      .map(a => ({ slug: a.meta.slug, width: a.meta.width, ...a.alignment, primaryButtonCount: a.primaryButtonCount })),
    headingsByPage: Object.fromEntries(
      pageAudits
        .filter(a => a.meta.width === 1440 && a.meta.theme === 'dark' && a.meta.lang === 'ru')
        .map(a => [a.meta.slug, a.headings])
    ),
  }

  fs.writeFileSync(path.join(OUT_DIR, 'inventory.json'), JSON.stringify(summaryData, null, 2))
  fs.writeFileSync(
    path.join(OUT_DIR, 'axe-report.json'),
    JSON.stringify({ generatedAt: summaryData.generatedAt, rules: axeViolationsByRule, runs: axeRuns }, null, 2)
  )

  // Write human-readable inventory.md
  const invMd = [
    '# CareerFlow Computed-Style Inventory (Playwright)',
    '',
    `Total captures analyzed: **${completed}** across \`375, 768, 1024, 1440, 2000\` px, \`dark\`/\`light\` themes, and \`ru\`/\`en\`/\`kk\` locales.`,
    '',
    '## 1. Font Families',
    formatFreqTable(aggregatedFreq.fonts, 20),
    '',
    '## 2. Font Sizes (`font-size`)',
    formatFreqTable(aggregatedFreq.fontSizes, 50),
    '',
    '## 3. Font Weights (`font-weight`)',
    formatFreqTable(aggregatedFreq.fontWeights, 20),
    '',
    '## 4. Line Heights (`line-height`)',
    formatFreqTable(aggregatedFreq.lineHeights, 45),
    '',
    '## 5. Border Radii (`border-radius`)',
    formatFreqTable(aggregatedFreq.radii, 30),
    '',
    '## 6. Paddings (`top right bottom left`, px)',
    formatFreqTable(aggregatedFreq.paddings, 50),
    '',
    '## 7. Margins (`top right bottom left`, px, excluding `auto` centering)',
    formatFreqTable(aggregatedFreq.margins, 40),
    '',
    '## 8. Text Colors',
    formatFreqTable(aggregatedFreq.textColors, 35),
    '',
    '## 9. Background Colors',
    formatFreqTable(aggregatedFreq.bgColors, 35),
    '',
    '## 10. Button & Control Variants (`tag | height | padding | radius | font-size | weight`)',
    formatFreqTable(controlVariants, 65),
    '',
    '## 11. SVG Icon Sizes & Stroke Widths',
    formatFreqTable(iconVariants, 30),
    '',
  ].join('\n')
  fs.writeFileSync(path.join(OUT_DIR, 'inventory.md'), invMd)

  // Write human-readable axe-report.md
  const axeRules = Object.values(axeViolationsByRule).sort((a, b) => b.occurrences - a.occurrences)
  const axeMd = [
    '# CareerFlow Accessibility Report (`axe-core` via Playwright)',
    '',
    `Audited **${axeRuns.length}** page/state × viewport × theme × locale snapshots.`,
    `Distinct violated rules: **${axeRules.length}**.`,
    '',
    '## Summary by Rule',
    '',
    '| Rule ID | Impact | Total Node Occurrences | Affected Pages / States | Description |',
    '| --- | --- | ---: | ---: | --- |',
    ...axeRules.map(
      r => `| \`${r.id}\` | **${r.impact}** | ${r.occurrences} | ${r.pages.length} | ${r.help.replace(/\|/g, '\\|')} |`
    ),
    '',
    ...axeRules.flatMap(r => [
      `### \`${r.id}\` (${r.impact}) — ${r.help}`,
      '',
      `- **Description:** ${r.description}`,
      `- **Tags:** \`${r.tags.join('`, `')}\``,
      `- **Affected snapshots (${r.pages.length}):** ${r.pages.slice(0, 16).join(', ')}${r.pages.length > 16 ? ' …' : ''}`,
      '- **Sample failing DOM nodes:**',
      ...r.sampleNodes.map(n => `  - \`${n.page}\` -> \`${n.target.join(' ')}\`: \`${n.html.replace(/`/g, "'")}\``),
      '',
    ]),
  ].join('\n')
  fs.writeFileSync(path.join(OUT_DIR, 'axe-report.md'), axeMd)

  console.log('[ui-inventory] Done! Wrote inventory.json, inventory.md, axe-report.json, axe-report.md.')
}

main().catch(err => {
  console.error('[ui-inventory] Fatal:', err)
  process.exit(1)
})
