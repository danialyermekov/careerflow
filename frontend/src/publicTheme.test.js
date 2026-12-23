/** @jest-environment node */
const fs = require('node:fs')
const path = require('node:path')
const { JSDOM } = require('jsdom')
const template = fs.readFileSync(path.resolve(__dirname, '../public/index.html'), 'utf8')

test.each([[null, 'dark'], ['dark', 'dark'], ['light', 'light'], ['invalid', 'dark']])(
  'initial HTML applies preference %s before React loads', (stored, expected) => {
    const dom = new JSDOM(template, {
      url: 'https://careerflow.test/', runScripts: 'dangerously',
      beforeParse(window) { if (stored) window.localStorage.setItem('theme', stored) },
    })
    expect(dom.window.document.documentElement.dataset.theme).toBe(expected)
    expect(dom.window.document.querySelector('meta[name="theme-color"]').content).toBe(expected === 'dark' ? '#0A0A0B' : '#FAFAFA')
    dom.window.close()
  }
)

test.each([[null, 'light'], ['dark', 'dark']])('a light system with the saved theme %s starts %s', (stored, expected) => {
  const dom = new JSDOM(template, {
    url: 'https://careerflow.test/', runScripts: 'dangerously',
    beforeParse(window) {
      window.matchMedia = query => ({ matches: query === '(prefers-color-scheme: light)' })
      if (stored) window.localStorage.setItem('theme', stored)
    },
  })
  expect(dom.window.document.documentElement.dataset.theme).toBe(expected)
  dom.window.close()
})

test('initial HTML stays dark when browser storage is blocked', () => {
  const dom = new JSDOM(template, {
    url: 'https://careerflow.test/', runScripts: 'dangerously',
    beforeParse(window) { Object.defineProperty(window, 'localStorage', { get() { throw new Error('Storage blocked') } }) },
  })
  expect(dom.window.document.documentElement.dataset.theme).toBe('dark')
  dom.window.close()
})
