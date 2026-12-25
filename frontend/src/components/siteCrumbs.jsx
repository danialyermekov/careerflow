import { cityName } from '../data/cities'
import { cityFromPage } from '../data/cityPages'
import { professionFromPage } from '../data/professionPages'
import { skillLabel } from '../data/skillLabels'
import { skillFromPage } from '../data/skillPages'

// Where a page is, for the bar beside the sidebar: "Market / Professions / Data Scientist".
export function siteCrumbs(page, t, lang, to, editing = false) {
  const text = t.shell
  const market = <a href={to('/market')}>{text.nav.market}</a>
  const sections = { professions: text.professionPage.breadcrumb, skills: text.skillPage.breadcrumb, cities: text.cityPage.breadcrumb,
    salaries: text.salariesPage.nav, juniors: text.juniorsPage.nav }
  if (page === 'market') return [text.nav.market, text.marketOverview]
  if (sections[page]) return [market, sections[page]]
  const [section] = page.split('/')
  if (page.includes('/') && sections[section]) {
    const profession = professionFromPage(page)
    const name = page === 'professions/compare' ? text.professionPage.compare.title
      : section === 'professions' ? t.professions[profession] || profession
        : section === 'skills' ? skillLabel(skillFromPage(page), lang) : cityName(cityFromPage(page), lang)
    return [market, <a href={to(`/${section}`)}>{sections[section]}</a>, name]
  }
  const own = {
    learn: [t.learn.nav, 'SQL'], 'learn/python': [t.learn.nav, 'Python'],
    form: [text.myResults, editing ? text.editSkills : t.review.start], resultWaiting: [text.myResults], resultUnavailable: [text.myResults],
    applications: [t.applications.nav], account: [t.beta.account], feedback: [t.product.feedbackNav], tools: [text.toolsPage.nav],
    changelog: [t.product.changelog], roadmap: [t.product.roadmap], privacy: [t.footer.privacy], notFound: ['404'],
  }
  return own[page] || [t.beta[page]]
}
