// Fails the build when a page starts to need much more code than it does now. A page out of its limit usually means an
// import pulled another page, or every language, into the common file; raise a limit only for something visitors get.
const fs = require('node:fs')
const path = require('node:path')
const { gzipSync } = require('node:zlib')

const build = path.resolve(__dirname, '../build')
const KB = 1024
const LIMITS = { // gzip, scripts and styles: common code, the page with what it imports, its language
  '/ru': 210 * KB, '/ru/market': 215 * KB, '/ru/professions/data-analyst': 220 * KB, '/ru/learn': 210 * KB,
}
const size = file => gzipSync(fs.readFileSync(path.join(build, file))).length
const pages = JSON.parse(fs.readFileSync(path.join(build, 'seo-pages.json'), 'utf8'))
const failed = []
for (const [address, limit] of Object.entries(LIMITS)) {
  const html = fs.readFileSync(path.join(build, address, 'index.html'), 'utf8')
  const { scripts } = pages.find(page => page.address === address)
  const files = new Set([...html.matchAll(/(?:src|href)="(\/static\/[^"]+\.(?:js|css))"/g)].map(match => match[1]).concat(scripts))
  const total = [...files].reduce((sum, file) => sum + size(file), 0)
  console.log(`${address}: ${Math.round(total / KB)} KB of ${limit / KB} KB in ${files.size} files`)
  if (total > limit) failed.push(address)
}
if (failed.length) {
  console.error(`Too much code on: ${failed.join(', ')}. See scripts/check-size.cjs.`)
  process.exit(1)
}
