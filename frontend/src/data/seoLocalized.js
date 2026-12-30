// Public pages also exist in Russian and Kazakh at /ru/... and /kk/... (English stays without a prefix), so people
// searching in those languages find a page written in theirs. seo.js holds the English titles; this file builds the
// Russian and Kazakh ones from the app's own translations, for the prerendered HTML and for the running app alike.
import seo from './seo'
import { professionFromPage } from './professionPages'
import { skillFromPage } from './skillPages'
import { cityFromPage, inCity } from './cityPages'
import { skillLabel } from './skillLabels'
import { theSkill, withSkill } from '../utils/skillInSentence'

export const PAGE_LANGS = ['ru', 'kk']
export const ALL_LANGS = ['en', ...PAGE_LANGS]

// '/ru/market' -> { lang: 'ru', route: '/market' }; '/kk' -> { lang: 'kk', route: '/' }; '/market' -> { lang: null, ... }
export function splitLangPath(pathname) {
  const match = String(pathname || '/').match(/^\/(ru|kk)(?=\/|$)(.*)$/)
  if (!match) return { lang: null, route: pathname || '/' }
  return { lang: match[1], route: match[2] || '/' }
}

// The address of a public route in a language: localizedPath('/market', 'ru') -> '/ru/market'.
export const localizedPath = (route, lang) => lang === 'en' || !lang ? route : /^\/($|#)/.test(route) ? `/${lang}${route.slice(1)}` : `/${lang}${route}`

// A link inside the site. Private views live in the hash of the home page ('/#login'): from the home page itself they
// open without loading it again, whatever language its address has, since a load would drop what is kept in memory only.
export function pageLink(route, lang) {
  const pathname = typeof window === 'undefined' ? '' : window.location.pathname // none while the pages are built
  return /^\/(\?[^#]*)?#/.test(route) && pathname && splitLangPath(pathname).route === '/' ? pathname + route.slice(1) : localizedPath(route, lang)
}

const BRAND = ' | CareerFlow'

const TEXT = {
  ru: {
    home: ['CareerFlow — какая IT-профессия подходит вашим навыкам',
      'Узнайте, какая IT-профессия подходит вашим навыкам, по требованиям реальных вакансий в Казахстане и удалённых вакансий, доступных из Казахстана.'],
    market: ['IT-вакансии в Казахстане по дням: навыки и зарплаты',
      'Сколько IT-вакансий открыто для Казахстана каждый день: по профессиям и навыкам, в Казахстане и удалённо, с зарплатами.'],
    juniors: ['IT-вакансии для джуниоров в Казахстане',
      'Вакансии без опыта и для начинающих в IT в Казахстане и на удалёнке: где проще войти, какие навыки требуют, кто нанимает и сколько платят.'],
    professions: ['IT-профессии в Казахстане: вакансии, навыки и зарплаты',
      'Все IT-профессии на одной странице: сколько вакансий открыто в Казахстане и удалённо, какие навыки требуют и какие зарплаты указывают.'],
    profession: name => [`${name}: вакансии в Казахстане, навыки и зарплаты`,
      `Сколько открыто вакансий «${name}» в Казахстане и удалённо, какие навыки в них требуют и какие зарплаты указывают. Обновляется каждый день.`],
    skills: ['IT-навыки, которые требуют в Казахстане: вакансии по каждому',
      'Сколько открытых IT-вакансий в Казахстане и удалённо требуют каждый навык, от SQL и Python до Kubernetes и Figma. Считаем каждый день.'],
    skill: name => [`Вакансии с ${withSkill(name)} в Казахстане: профессии и зарплаты`,
      `Сколько открытых вакансий в Казахстане и удалённо требуют ${theSkill(name)}, в каких профессиях, вместе с какими навыками и какие зарплаты указывают. Обновляется каждый день.`],
    salaries: ['Зарплаты в IT в Казахстане: по профессиям, уровням и городам',
      'Сколько платят в открытых IT-вакансиях Казахстана: медиана и разброс по каждой профессии для junior, middle, senior и lead, по навыкам и городам. Считаем каждый день.'],
    cities: ['IT-вакансии по городам Казахстана и России: где нанимают',
      'Сколько IT-вакансий открыто в Алматы, Астане и других городах Казахстана и России, какие нужны профессии и навыки и какие зарплаты указывают. Считаем каждый день.'],
    city: inside => [`IT-вакансии ${inside}: профессии, навыки и зарплаты`,
      `Сколько IT-вакансий открыто ${inside}, кто нужен, какие навыки требуют, в офисе или удалённо и сколько платят. Обновляется каждый день.`],
    about: ['О CareerFlow: как считается рынок IT-вакансий',
      'Как CareerFlow сравнивает ваши навыки с ежедневными IT-вакансиями, откуда берутся вакансии и как считаются цифры рынка.'],
  },
  kk: {
    home: ['CareerFlow — дағдыларыңызға қай IT мамандығы сай келеді',
      'Қазақстандағы және Қазақстаннан қолжетімді қашықтағы нақты бос орындардың талаптары бойынша дағдыларыңызға қай IT мамандығы сай келетінін біліңіз.'],
    market: ['Қазақстандағы IT бос орындары күн сайын: дағдылар мен жалақылар',
      'Қазақстан үшін күн сайын қанша IT бос орны ашық: мамандықтар мен дағдылар бойынша, Қазақстанда және қашықтан, жалақылармен.'],
    juniors: ['Қазақстандағы джуниорларға арналған IT бос орындары',
      'Қазақстанда және қашықтан тәжірибесіз және бастаушыларға арналған IT бос орындары: қай жерде кіру оңай, қандай дағдылар керек, кім жұмысқа алады.'],
    professions: ['Қазақстандағы IT мамандықтары: бос орындар, дағдылар, жалақылар',
      'Барлық IT мамандықтары бір бетте: Қазақстанда және қашықтан қанша бос орын ашық, қандай дағдылар талап етіледі және қандай жалақы көрсетіледі.'],
    profession: name => [`${name}: Қазақстандағы бос орындар, дағдылар мен жалақылар`,
      `Қазақстанда және қашықтан «${name}» бойынша қанша бос орын ашық, қандай дағдылар талап етіледі және қандай жалақы көрсетіледі. Күн сайын жаңартылады.`],
    skills: ['Қазақстанда талап етілетін IT дағдылары: әрқайсысы бойынша бос орындар',
      'SQL мен Python-нан Kubernetes пен Figma-ға дейін: Қазақстанда және қашықтан қанша ашық IT бос орны әр дағдыны талап етеді. Күн сайын саналады.'],
    skill: name => [`${name} талап етілетін Қазақстандағы бос орындар: мамандықтар мен жалақы`,
      `Қазақстанда және қашықтан қанша ашық бос орын ${name} талап етеді, қай мамандықтарда, қандай дағдылармен бірге және қандай жалақы көрсетіледі. Күн сайын жаңартылады.`],
    salaries: ['Қазақстандағы IT жалақылары: мамандықтар, деңгейлер мен қалалар бойынша',
      'Қазақстанның ашық IT бос орындарында қанша төленеді: junior, middle, senior және lead үшін әр мамандықтың медианасы мен аралығы, дағдылар мен қалалар бойынша. Күн сайын саналады.'],
    cities: ['Қазақстан мен Ресей қалаларындағы IT бос орындары: қай жерде жұмысқа алады',
      'Алматыда, Астанада және Қазақстан мен Ресейдің басқа қалаларында қанша IT бос орны ашық, қандай мамандықтар мен дағдылар керек және қандай жалақы көрсетіледі. Күн сайын саналады.'],
    city: inside => [`${inside} IT бос орындары: мамандықтар, дағдылар мен жалақылар`,
      `${inside} ашық IT бос орындары: қаншасы ашық, кімдер керек, қандай дағдылар талап етіледі, кеңседе ме, қашықтан ба және қанша төленеді. Күн сайын жаңартылады.`],
    about: ['CareerFlow туралы: IT бос орындар нарығы қалай есептеледі',
      'CareerFlow дағдыларыңызды күнделікті IT бос орындарымен қалай салыстырады, бос орындар қайдан алынады және нарық сандары қалай есептеледі.'],
  },
}

// The link preview of a route in a language: '/og/juniors.png' is English, '/og/ru-juniors.png' its Russian version.
const localizedImage = (image, lang) => image && lang !== 'en' ? image.replace('/og/', `/og/${lang}-`) : image

// { title, description, image } of a public route (from seo.js) in `lang`; `t` is that language's translations.
export function pageMetadata(route, lang, t) {
  const english = seo.pages[route]
  if (!english) return null
  if (lang === 'en' || !TEXT[lang]) return { title: english.title, description: english.description, image: english.image }
  const text = TEXT[lang]
  const page = route.slice(1)
  let pair
  if (route === '/') pair = text.home
  else if (text[page] && typeof text[page] !== 'function') pair = text[page]
  else if (page.startsWith('professions/')) {
    const name = professionFromPage(page)
    pair = text.profession(t.professions?.[name] || name || page)
  } else if (page.startsWith('skills/')) {
    pair = text.skill(skillLabel(skillFromPage(page), lang))
  } else if (page.startsWith('cities/')) {
    pair = text.city(inCity(cityFromPage(page), lang))
  } else {
    const titles = { tools: t.shell.toolsPage.title, learn: t.learn.title, 'learn/python': t.learn.python.title, feedback: t.product.feedback, changelog: t.product.changelog, roadmap: t.product.roadmap }
    const descriptions = { tools: t.shell.toolsPage.intro, learn: t.learn.subtitle, 'learn/python': t.learn.python.subtitle, feedback: t.product.feedbackSubtitle, changelog: t.product.changelogSubtitle, roadmap: t.product.roadmapSubtitle }
    const title = titles[page] || t.product[page] || t.beta[page] || page
    // Legal and contact pages have no intro of their own; their title keeps the description unique.
    pair = [title, descriptions[page] || `${title}. ${t.product.whatText}`]
  }
  return { title: pair[0] + BRAND, description: pair[1], image: localizedImage(english.image, lang) }
}

// <link rel="alternate" hreflang> targets for a public route: every language plus x-default (English).
export const alternates = route => [
  ...ALL_LANGS.map(lang => ({ hreflang: lang, href: seo.origin + localizedPath(route, lang) })),
  { hreflang: 'x-default', href: seo.origin + route },
]
