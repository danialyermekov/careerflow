// Copies the SQLite engine used by the practice page (sql.js) into public/sqljs/ before start and build.
// It is served as a separate script, not bundled: the practice worker imports it by address, and it loads only when someone runs a practice query.
const fs = require('node:fs')
const path = require('node:path')

const source = path.dirname(require.resolve('sql.js')) // its dist folder: the package does not export package.json
const target = path.resolve(__dirname, '..', 'public', 'sqljs')
fs.mkdirSync(target, { recursive: true })
for (const file of ['sql-wasm.js', 'sql-wasm.wasm']) fs.copyFileSync(path.join(source, file), path.join(target, file))
fs.copyFileSync(path.join(source, '..', 'LICENSE'), path.join(target, 'LICENSE'))
