// Puts a .br and a .gz next to every built text file worth it; the server sends them as they are
// (backend/api/routes/site.py), so it never compresses the same script twice.
const fs = require('node:fs')
const path = require('node:path')
const zlib = require('node:zlib')

const build = path.resolve(__dirname, '../build')
let before = 0, after = 0, count = 0
for (const folder of ['static', 'branding', 'sqljs', 'sql', 'python']) {
  if (!fs.existsSync(path.join(build, folder))) continue
  for (const name of fs.readdirSync(path.join(build, folder), { recursive: true })) {
    const file = path.join(build, folder, name)
    if (!/\.(js|css|svg|wasm|json|txt)$/.test(name)) continue
    const content = fs.readFileSync(file)
    if (content.length < 1000) continue
    const brotli = zlib.brotliCompressSync(content, { params: { [zlib.constants.BROTLI_PARAM_SIZE_HINT]: content.length } })
    fs.writeFileSync(`${file}.br`, brotli)
    fs.writeFileSync(`${file}.gz`, zlib.gzipSync(content, { level: 9 }))
    before += content.length; after += brotli.length; count += 1
  }
}
console.log(`Compressed ${count} files: ${Math.round(before / 1024)} KB, ${Math.round(after / 1024)} KB in brotli.`)
