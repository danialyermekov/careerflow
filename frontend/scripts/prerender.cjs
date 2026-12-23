// Build-time rendering of the same public components for every visitor, without database/Auth calls.
const fs = require('node:fs')
const path = require('node:path')
const assert = require('node:assert/strict')
const babel = require('@babel/core')
const React = require('react')
const { renderToStaticMarkup } = require('react-dom/server')
const { JSDOM } = require('jsdom')
const getLocalIdent = require('react-dev-utils/getCSSModuleLocalIdent')
const frontend = path.resolve(__dirname, '..')
const source = path.join(frontend, 'src')
const build = path.join(frontend, 'build')
const seo = require('../src/data/seo.json')
const e = React.createElement
// Public rendering does not initialize a configured Auth client or contact external services.
process.env.REACT_APP_SUPABASE_URL = ''
process.env.REACT_APP_SUPABASE_PUBLISHABLE_KEY = ''

// Reuse CRA's installed compiler and CSS-module names; no extra framework or duplicated page copy.
const originalJS = require.extensions['.js']
function compile(module, filename) {
  if (!filename.startsWith(source + path.sep)) return originalJS(module, filename)
  const { code } = babel.transformFileSync(filename, {
    babelrc: false, configFile: false,
    presets: [[require.resolve('@babel/preset-env'), { targets: { node: 'current' } }], [require.resolve('@babel/preset-react'), { runtime: 'automatic' }]],
  })
  module._compile(code, filename)
}
require.extensions['.js'] = compile
require.extensions['.jsx'] = compile
require.extensions['.css'] = (module, filename) => {
  // Match CRA's platform-specific hash inputs exactly, on both Windows and Docker/Linux.
  const context = { rootContext: frontend, resourcePath: filename }
  // css-loader replaces filename-reserved slashes in the base64 hash with a dash.
  module.exports = new Proxy({}, { get: (_, name) => name === '__esModule' ? false : getLocalIdent(context, null, name, {}).replaceAll('/', '-') })
}
const { AppProvider } = require('../src/context/AppContext.jsx')
const Navbar = require('../src/components/Navbar.jsx').default
const Footer = require('../src/components/Footer.jsx').default
const components = {
  '/': require('../src/pages/Hero.jsx').default,
  '/about': require('../src/pages/About.jsx').default,
  '/feedback': require('../src/pages/FeedbackPage.jsx').default,
  '/changelog': require('../src/pages/Changelog.jsx').default,
  '/roadmap': require('../src/pages/ProductRoadmap.jsx').default,
  '/market': require('../src/pages/MarketPage.jsx').default,
  '/juniors': require('../src/pages/JuniorsPage.jsx').default,
  '/learn': require('../src/pages/LearnPage.jsx').default,
  '/learn/python': require('../src/pages/LearnPage.jsx').default,
}
const ProfessionPage = require('../src/pages/ProfessionPage.jsx').default
for (const route of Object.keys(seo.pages)) if (route === '/professions' || route.startsWith('/professions/')) components[route] = ProfessionPage
const PublicPage = require('../src/pages/PublicPage.jsx').default
// Each page's code and styles are separate files (src/pages.jsx). The page built here is shown before any script runs, so
// it links the styles it uses; the scripts of the page and its language are asked for early, not after the common one.
const chunkFiles = JSON.parse(fs.readFileSync(path.join(build, 'asset-manifest.json'), 'utf8')).files
const chunkStyles = Object.values(chunkFiles).filter(file => /\/static\/css\/.+\.css$/.test(file) && file !== chunkFiles['main.css'])
  .map(file => [file, fs.readFileSync(path.join(build, file), 'utf8').replaceAll('\\', '')])
const pageChunks = { '/': 'hero', '/learn/python': 'learn', '/contact': 'text', '/privacy': 'text', '/terms': 'text', '/disclaimer': 'text' }
function assets(route, lang, markup) {
  const used = new Set([...markup.matchAll(/class="([^"]+)"/g)].flatMap(match => match[1].split(/\s+/)).filter(name => name.includes('__')))
  const chunk = pageChunks[route] || (route.startsWith('/professions') ? 'professions' : route.slice(1))
  const scripts = [`page-${chunk}.js`, `lang-${lang}.js`].map(name => {
    assert(chunkFiles[name], `Missing chunk ${name} for ${route}`)
    return chunkFiles[name]
  })
  // The same component's styles are in several files: the page's own file first, then the shared ones, then the rest.
  const rank = file => file === chunkFiles[`page-${chunk}.css`] ? 0 : /page-/.test(file) ? 2 : 1
  const styles = []
  for (const [file, css] of [...chunkStyles].sort(([a], [b]) => rank(a) - rank(b))) {
    const found = [...used].filter(name => css.includes('.' + name))
    if (found.length) styles.push(file)
    for (const name of found) used.delete(name)
  }
  return scripts.map(file => `<link rel="preload" as="script" href="${file}"/>`).join('') + styles.map(file => `<link rel="stylesheet" href="${file}"/>`).join('')
}
const templateDOM = new JSDOM(fs.readFileSync(path.join(build, 'index.html'), 'utf8'))
templateDOM.window.document.getElementById('root').replaceChildren()
templateDOM.window.document.querySelectorAll('#careerflow-schema, meta[name="robots"]').forEach(node => node.remove())
const template = templateDOM.serialize()
const escape = text => text.replaceAll('&', '&amp;').replaceAll('"', '&quot;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
function head(html, metadata, route, address = route) {
  html = html.replace(/<title>.*?<\/title>/, `<title>${escape(metadata.title)}</title>`)
  const image = metadata.image || seo.image
  const attributes = { description: metadata.description, 'og:title': metadata.title, 'og:description': metadata.description,
    'og:url': seo.origin + address, 'og:image': image, 'twitter:title': metadata.title, 'twitter:description': metadata.description,
    'twitter:image': image }
  for (const [name, content] of Object.entries(attributes)) {
    const attribute = name.startsWith('og:') ? 'property' : 'name'
    html = html.replace(new RegExp(`<meta ${attribute}="${name}"[^>]*>`), `<meta ${attribute}="${name}" content="${escape(content)}"/>`)
  }
  return html.replace(/<link rel="canonical"[^>]*>/, `<link rel="canonical" href="${seo.origin + address}"/>`)
}
const { translations } = require('../src/i18n.js')
const { ALL_LANGS, pageMetadata, localizedPath, alternates } = require('../src/data/seoLocalized.js')
const publicRoutes = new Set(Object.keys(seo.pages))
// Russian and Kazakh pages link the same pages in their own language, so crawlers stay in it.
const localizeLinks = (markup, lang) => lang === 'en' ? markup
  : markup.replace(/href="(\/[^"#?]*)"/g, (whole, href) => publicRoutes.has(href) ? `href="${localizedPath(href, lang)}"` : whole)
const hreflang = route => alternates(route).map(({ hreflang: code, href }) => `<link rel="alternate" hreflang="${code}" href="${href}"/>`).join('')
const { structuredData: schema } = require('../src/data/structuredData.js')
const shell = head(template, { title: 'CareerFlow | Private application', description: 'Sign in or continue as a guest to use CareerFlow.' }, '/')
  .replace(/<link rel="canonical"[^>]*>/, '').replace(/<meta property="og:url"[^>]*>/, '')
  .replace('</head>', '<meta name="robots" content="noindex, follow"/></head>')
fs.writeFileSync(path.join(build, 'app-shell.html'), shell)
const written = []
for (const route of Object.keys(seo.pages)) for (const lang of ALL_LANGS) {
  const metadata = pageMetadata(route, lang, translations[lang])
  const address = localizedPath(route, lang)
  written.push({ route, lang, address, ...metadata })
  const Component = components[route] || PublicPage
  const content = e(Component, { page: route.slice(1) })
  const tree = e(AppProvider, { initialLanguage: lang }, e('div', { className: 'appShell' },
    e('div', { className: 'dataGrid', 'aria-hidden': true }), e(Navbar), route === '/' ? e('main', null, content) : content, e(Footer)))
  const markup = localizeLinks(renderToStaticMarkup(tree), lang)
  let html = head(template, metadata, route, address).replace('<div id="root"></div>', `<div id="root">${markup}</div>`)
    .replace('<html lang="en"', `<html lang="${lang}"`)
    .replace('</head>', `<meta name="robots" content="index, follow"/>${hreflang(route)}${assets(route, lang, markup)}</head>`)
  if (route === '/') html = html.replace('</head>', `<script id="careerflow-schema" type="application/ld+json">${JSON.stringify(schema).replaceAll('<', '\\u003c')}</script></head>`)
  assert(html.includes('<h1'), `Missing initial content: ${address}`)
  assert(html.includes(`href="${seo.origin + address}"`), `Missing canonical: ${address}`)
  const directory = path.join(build, address.slice(1))
  fs.mkdirSync(directory, { recursive: true })
  fs.writeFileSync(path.join(directory, 'index.html'), html)
}
// scripts/check-seo.cjs checks every written page against this list.
fs.writeFileSync(path.join(build, 'seo-pages.json'), JSON.stringify(written))
// Each URL lists its language versions (https://developers.google.com/search/docs/specialty/international/localized-versions#sitemap).
const sitemapLinks = route => alternates(route).map(({ hreflang: code, href }) => `<xhtml:link rel="alternate" hreflang="${code}" href="${href}"/>`).join('')
fs.writeFileSync(path.join(build, 'sitemap.xml'), '<?xml version="1.0" encoding="UTF-8"?>\n' +
  '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n' +
  Object.keys(seo.pages).flatMap(route => ALL_LANGS.map(lang =>
    `  <url><loc>${seo.origin + localizedPath(route, lang)}</loc>${sitemapLinks(route)}</url>`)).join('\n') + '\n</urlset>\n')
console.log(`Prerendered ${Object.keys(seo.pages).length} public pages in ${ALL_LANGS.length} languages and sitemap; no private data or live reviews included.`)
