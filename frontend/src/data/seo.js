// Public pages with their English titles and descriptions: seo.json and, built from one sentence each, the pages of skills and
// cities. seo.json alone is read by scripts and by backend/tests/test_og_cards.py.
import seo from './seo.json'
import { SKILL_ROUTES, skillFromPage } from './skillPages'
import { skillLabel } from './skillLabels'
import { CITY_ROUTES, cityFromPage, inCity } from './cityPages'

const skillPage = name => ({
  title: `${name} Jobs in Kazakhstan: Roles, Salaries, Related Skills | CareerFlow`,
  description: `Open vacancies available from Kazakhstan that ask for ${name}: how many, in which professions, with which other skills, at what stated salaries. Counted every day.`,
})
const cityPage = inside => ({
  title: `IT Jobs ${inside}: Roles, Skills, Salaries | CareerFlow`,
  description: `Open IT vacancies ${inside}: how many, in which professions, which skills they ask for, office or remote, and what they pay. Counted every day.`,
})

export default {
  ...seo,
  pages: {
    ...seo.pages,
    ...Object.fromEntries(SKILL_ROUTES.map(route => [`/${route}`, skillPage(skillLabel(skillFromPage(route)))])),
    ...Object.fromEntries(CITY_ROUTES.map(route => [`/${route}`, cityPage(inCity(cityFromPage(route), 'en'))])),
  },
}
