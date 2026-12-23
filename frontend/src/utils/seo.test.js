import { pageMetadata } from '../data/seoLocalized'
import { updatePageMetadata } from './seo'
import seo from '../data/seo.json'
import { translations } from '../i18n'

beforeEach(() => { document.head.innerHTML = '' })

test.each(['en', 'ru', 'kk'])('private route and results-tab titles are meaningful in %s', lang => {
  const t = translations[lang]
  for (const [page, title] of [['results', t.results.title], ['form', t.review.start], ['login', t.beta.login], ['account', t.beta.account]]) {
    updatePageMetadata(page, t, lang)
    expect(document.title).toBe(`${title} — CareerFlow`)
    expect(document.title).not.toBe('CareerFlow — CareerFlow')
  }
  for (const title of [t.results.roadmap, t.review.historyTab]) {
    updatePageMetadata('results', t, lang, title)
    expect(document.title).toBe(`${title} — CareerFlow`)
    expect(document.querySelector('meta[name="robots"]').content).toBe('noindex, follow')
  }
})
test.each(Object.entries(seo.pages))('public metadata is specific and canonical for %s', (path, expected) => {
  updatePageMetadata(path === '/' ? 'hero' : path.slice(1), translations.en, 'en')
  expect(document.title).toBe(expected.title)
  expect(document.querySelector('meta[name="description"]').content).toBe(expected.description)
  expect(document.querySelector('link[rel="canonical"]').href).toBe(seo.origin + path)
  expect(document.querySelector('meta[property="og:url"]').content).toBe(seo.origin + path)
  expect(document.querySelector('meta[property="og:title"]').content).toBe(expected.title)
  expect(document.querySelector('meta[name="twitter:description"]').content).toBe(expected.description)
  expect(document.querySelector('meta[property="og:image"]').content).toBe(expected.image || seo.image)
  expect(document.querySelector('meta[name="twitter:image"]').content).toBe(expected.image || seo.image)
  expect(document.querySelector('meta[name="robots"]').content).toBe('index, follow')
})
test.each(['form', 'results', 'login', 'account'])('private %s view removes public canonical/schema and is noindex', page => {
  updatePageMetadata('hero', translations.en, 'en')
  expect(document.getElementById('careerflow-schema')).not.toBeNull()
  updatePageMetadata(page, translations.en, 'en')
  expect(document.querySelector('meta[name="robots"]').content).toBe('noindex, follow')
  expect(document.querySelector('link[rel="canonical"]')).toBeNull()
  expect(document.getElementById('careerflow-schema')).toBeNull()
  updatePageMetadata('hero', translations.en, 'en')
  expect(JSON.parse(document.getElementById('careerflow-schema').textContent)['@graph'].map(item => item['@type'])).toEqual(['WebSite', 'WebApplication'])
})
test.each(['ru', 'kk'])('a public page in %s points to its own address and names every language version', lang => {
  updatePageMetadata('about', translations[lang], lang)
  const expected = pageMetadata('/about', lang, translations[lang])
  expect(document.title).toBe(expected.title)
  expect(document.querySelector('meta[name="description"]').content).toBe(expected.description)
  expect(document.querySelector('link[rel="canonical"]').href).toBe(`${seo.origin}/${lang}/about`)
  expect(document.querySelector('meta[property="og:image"]').content).toBe(seo.image)
  expect([...document.querySelectorAll('link[hreflang]')].map(link => [link.hreflang, link.href])).toEqual([
    ['en', seo.origin + '/about'], ['ru', seo.origin + '/ru/about'], ['kk', seo.origin + '/kk/about'], ['x-default', seo.origin + '/about'],
  ])
  updatePageMetadata('results', translations[lang], lang)
  expect(document.querySelector('link[hreflang]')).toBeNull()
})
test('My applications and editing skills get their own tab title', () => {
  updatePageMetadata('applications', translations.ru, 'ru')
  expect(document.title).toBe(`${translations.ru.applications.title} — CareerFlow`)
  updatePageMetadata('form', translations.en, 'en', translations.en.shell.editSkills)
  expect(document.title).toBe(`${translations.en.shell.editSkills} — CareerFlow`)
})


test.each(['ru', 'kk'])('the link preview of a public page is drawn in %s, in the running app and in the built HTML alike', lang => {
  updatePageMetadata('juniors', translations[lang], lang)
  expect(document.querySelector('meta[property="og:image"]').content).toBe(`${seo.origin}/og/${lang}-juniors.png`)
  expect(pageMetadata('/', lang, translations[lang]).image).toBe(`${seo.origin}/og/${lang}-home.png`)
  expect(pageMetadata('/juniors', 'en', translations.en).image).toBe(`${seo.origin}/og/juniors.png`)
})
