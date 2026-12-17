import seo from '../data/seo.json'
import { structuredData } from '../data/structuredData'
import { professionFromPage } from '../data/professionPages'

export function updatePageMetadata(page, t, lang, viewTitle) {
  const path = page === 'hero' ? '/' : `/${page}`
  const metadata = seo.pages[path]
  const publicPage = Boolean(metadata)
  const privateTitles = { results: t.results.title, form: t.review.start, applications: t.applications.title, login: t.beta.login, account: t.beta.account, notFound: t.beta.notFoundTitle }
  const profession = professionFromPage(page)
  const professionName = profession && (t.professions[profession] || profession)
  const professionText = t.shell.professionPage
  const title = viewTitle || (profession && professionText.title(professionName)) || (page === 'professions' && professionText.indexTitle) || privateTitles[page] || (page === 'market' && t.shell.marketPage.title) || (page === 'juniors' && t.shell.juniorsPage.title) || (page === 'learn' && t.learn.title) || (page === 'learn/python' && t.learn.python.title) || t.product[page] || t.beta[page] || t.hero.title
  document.title = publicPage && lang === 'en' ? metadata.title : `${title} — CareerFlow`
  const descriptions = { about: t.product.whatText, feedback: t.product.feedbackSubtitle, changelog: t.product.changelogSubtitle, roadmap: t.product.roadmapSubtitle, market: t.shell.marketPage.intro, juniors: t.shell.juniorsPage.intro, learn: t.learn.subtitle, 'learn/python': t.learn.python.subtitle }
  const description = publicPage && lang === 'en' ? metadata.description
    : (profession && professionText.intro(professionName)) || (page === 'professions' && professionText.indexIntro) || descriptions[page] || t.product.whatText
  const meta = (attribute, key, value) => {
    let node = document.head.querySelector(`meta[${attribute}="${key}"]`)
    if (!node) { node = document.createElement('meta'); node.setAttribute(attribute, key); document.head.appendChild(node) }
    node.content = value
  }
  meta('name', 'description', description)
  meta('name', 'robots', publicPage ? 'index, follow' : 'noindex, follow')
  const image = (publicPage && metadata.image) || seo.image
  for (const attribute of ['og:title', 'twitter:title']) meta(attribute.startsWith('og:') ? 'property' : 'name', attribute, document.title)
  for (const attribute of ['og:description', 'twitter:description']) meta(attribute.startsWith('og:') ? 'property' : 'name', attribute, description)
  for (const attribute of ['og:image', 'twitter:image']) meta(attribute.startsWith('og:') ? 'property' : 'name', attribute, image)
  let canonical = document.head.querySelector('link[rel="canonical"]')
  if (publicPage) {
    if (!canonical) { canonical = document.createElement('link'); canonical.rel = 'canonical'; document.head.appendChild(canonical) }
    canonical.href = seo.origin + path
    meta('property', 'og:url', seo.origin + path)
  } else {
    canonical?.remove()
    document.head.querySelector('meta[property="og:url"]')?.remove()
  }
  // Hash-based private views share the root document; never describe their data as public markup.
  if (path !== '/') document.getElementById('careerflow-schema')?.remove()
  else if (!document.getElementById('careerflow-schema')) {
    const node = document.createElement('script')
    node.id = 'careerflow-schema'; node.type = 'application/ld+json'
    node.textContent = JSON.stringify(structuredData)
    document.head.appendChild(node)
  }
}
