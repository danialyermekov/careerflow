// Build-time rendering of the same public components for every visitor, without database/Auth calls.
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { JSDOM } from 'jsdom'
import { createElement as e } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'

// Public rendering does not initialize a configured Auth client or contact external services.
process.env.NODE_ENV = 'production'
process.env.REACT_APP_SUPABASE_URL = ''
process.env.REACT_APP_SUPABASE_PUBLISHABLE_KEY = ''
const { createServer } = await import('vite')

const frontend = path.resolve(import.meta.dirname, '..')
const build = path.join(frontend, 'build')
// The same compiler, settings and CSS-module names as the browser's build (vite.config.js).
const vite = await createServer({ root: frontend, mode: 'production', appType: 'custom', logLevel: 'error',
  server: { middlewareMode: true, ws: false, watch: null }, optimizeDeps: { noDiscovery: true } })
const load = async (file, name = 'default') => (await vite.ssrLoadModule(`/src/${file}`))[name]

const seo = await load('data/seo.js')
const AppProvider = await load('context/AppContext.jsx', 'AppProvider')
const Navbar = await load('components/Navbar.jsx')
const Footer = await load('components/Footer.jsx')
// A public page's file in src/pages: the component to render and the chunk to ask for.
const FILES = {
  '/': 'Hero', '/about': 'About', '/feedback': 'FeedbackPage', '/changelog': 'Changelog', '/roadmap': 'ProductRoadmap',
  '/market': 'MarketPage', '/juniors': 'JuniorsPage', '/learn': 'LearnPage', '/salaries': 'SalariesPage', '/tools': 'ToolsPage', '/learn/python': 'LearnPage',
}
const pageFile = route => FILES[route] || (/^\/professions(\/|$)/.test(route) ? 'ProfessionPage' : /^\/skills(\/|$)/.test(route) ? 'SkillPage' : /^\/cities(\/|$)/.test(route) ? 'CityPage' : 'PublicPage')
const components = {}
for (const route of Object.keys(seo.pages)) components[route] = await load(`pages/${pageFile(route)}.jsx`)

// Each page's code and styles are separate files (src/pages.jsx). The page built here is shown before any script runs, so
// it links its styles. It does not preload its scripts: measured on a slow phone, they took bandwidth from the styles and
// showed the page 0.1-0.2 s later.
const manifest = JSON.parse(fs.readFileSync(path.join(build, 'asset-manifest.json'), 'utf8'))
function chunksOf(key, seen = new Set()) { // the chunk and all it imports, in the order the browser would run them
  assert(manifest[key], `Missing chunk ${key}`)
  if (seen.has(key) || manifest[key].isEntry) return []
  seen.add(key)
  return [...(manifest[key].imports || []).flatMap(name => chunksOf(name, seen)), manifest[key]]
}
function assets(route, lang) {
  const chunks = [`src/pages/${pageFile(route)}.jsx`, `src/locales/${lang}/index.js`].flatMap(key => chunksOf(key))
  const unique = files => [...new Set(files)].map(file => `/${file}`)
  return { styles: unique(chunks.flatMap(chunk => chunk.css || [])), scripts: unique(chunks.map(chunk => chunk.file)) }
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
const translations = await load('i18n.js', 'translations')
const { ALL_LANGS, pageMetadata, localizedPath, alternates } = await vite.ssrLoadModule('/src/data/seoLocalized.js')
const publicRoutes = new Set(Object.keys(seo.pages))
// Russian and Kazakh pages link the same pages in their own language, so crawlers stay in it.
const localizeLinks = (markup, lang) => lang === 'en' ? markup
  : markup.replace(/href="(\/[^"#?]*)"/g, (whole, href) => publicRoutes.has(href) ? `href="${localizedPath(href, lang)}"` : whole)
const hreflang = route => alternates(route).map(({ hreflang: code, href }) => `<link rel="alternate" hreflang="${code}" href="${href}"/>`).join('')
const schema = await load('data/structuredData.js', 'structuredData')
const shell = head(template, { title: 'CareerFlow | Private application', description: 'Sign in or continue as a guest to use CareerFlow.' }, '/')
  .replace(/<link rel="canonical"[^>]*>/, '').replace(/<meta property="og:url"[^>]*>/, '')
  .replace('</head>', '<meta name="robots" content="noindex, follow"/></head>')
fs.writeFileSync(path.join(build, 'app-shell.html'), shell)
const written = []
for (const route of Object.keys(seo.pages)) for (const lang of ALL_LANGS) {
  const metadata = pageMetadata(route, lang, translations[lang])
  const address = localizedPath(route, lang)
  const { styles, scripts } = assets(route, lang)
  written.push({ route, lang, address, scripts, ...metadata })
  const content = e(components[route], { page: route.slice(1) })
  const tree = e(AppProvider, { initialLanguage: lang }, e('div', { className: 'appShell' },
    e('div', { className: 'dataGrid', 'aria-hidden': true }), e(Navbar), route === '/' ? e('main', null, content) : content, e(Footer)))
  const markup = localizeLinks(renderToStaticMarkup(tree), lang)
  let html = head(template, metadata, route, address).replace('<div id="root"></div>', `<div id="root">${markup}</div>`)
    .replace('<html lang="en"', `<html lang="${lang}"`)
    .replace('</head>', `<meta name="robots" content="index, follow"/>${hreflang(route)}${styles.map(file => `<link rel="stylesheet" crossorigin href="${file}"/>`).join('')}</head>`)
  if (route === '/') html = html.replace('</head>', `<script id="careerflow-schema" type="application/ld+json">${JSON.stringify(schema).replaceAll('<', '\\u003c')}</script></head>`)
  assert(html.includes('<h1'), `Missing initial content: ${address}`)
  assert(html.includes(`href="${seo.origin + address}"`), `Missing canonical: ${address}`)
  const directory = path.join(build, address.slice(1))
  fs.mkdirSync(directory, { recursive: true })
  fs.writeFileSync(path.join(directory, 'index.html'), html)
}
// scripts/check-seo.cjs checks every written page against this list, scripts/check-size.cjs adds up the scripts.
fs.writeFileSync(path.join(build, 'seo-pages.json'), JSON.stringify(written))
// Each URL lists its language versions (https://developers.google.com/search/docs/specialty/international/localized-versions#sitemap).
const sitemapLinks = route => alternates(route).map(({ hreflang: code, href }) => `<xhtml:link rel="alternate" hreflang="${code}" href="${href}"/>`).join('')
fs.writeFileSync(path.join(build, 'sitemap.xml'), '<?xml version="1.0" encoding="UTF-8"?>\n' +
  '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n' +
  Object.keys(seo.pages).flatMap(route => ALL_LANGS.map(lang =>
    `  <url><loc>${seo.origin + localizedPath(route, lang)}</loc>${sitemapLinks(route)}</url>`)).join('\n') + '\n</urlset>\n')
console.log(`Prerendered ${Object.keys(seo.pages).length} public pages in ${ALL_LANGS.length} languages and sitemap; no private data or live reviews included.`)
await vite.close()
