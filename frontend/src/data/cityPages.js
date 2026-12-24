// The cities with a page of their own at /cities/<slug>, by market, and "in the city" in Russian and Kazakh: the same list as
// backend/application/city_pages.py, which backend/tests/test_city_pages.py checks. Plain names are in data/cities.js.
import { cityName } from './cities'

export const CITY_PAGES = {
  KZ: {
    almaty: ['в Алматы', 'Алматыдағы'],
    astana: ['в Астане', 'Астанадағы'],
    shymkent: ['в Шымкенте', 'Шымкенттегі'],
    karaganda: ['в Караганде', 'Қарағандыдағы'],
    aktobe: ['в Актобе', 'Ақтөбедегі'],
    atyrau: ['в Атырау', 'Атыраудағы'],
    aktau: ['в Актау', 'Ақтаудағы'],
    pavlodar: ['в Павлодаре', 'Павлодардағы'],
    oskemen: ['в Усть-Каменогорске', 'Өскемендегі'],
    kostanay: ['в Костанае', 'Қостанайдағы'],
    semey: ['в Семее', 'Семейдегі'],
    oral: ['в Уральске', 'Оралдағы'],
    taraz: ['в Таразе', 'Тараздағы'],
    petropavl: ['в Петропавловске', 'Петропавлдағы'],
    kokshetau: ['в Кокшетау', 'Көкшетаудағы'],
    kyzylorda: ['в Кызылорде', 'Қызылордадағы'],
    taldykorgan: ['в Талдыкоргане', 'Талдықорғандағы'],
    turkestan: ['в Туркестане', 'Түркістандағы'],
    zhezkazgan: ['в Жезказгане', 'Жезқазғандағы'],
    konaev: ['в Конаеве', 'Қонаевтағы'],
  },
  RU: {
    moscow: ['в Москве', 'Мәскеудегі'],
    'saint-petersburg': ['в Санкт-Петербурге', 'Санкт-Петербордағы'],
    novosibirsk: ['в Новосибирске', 'Новосібірдегі'],
    yekaterinburg: ['в Екатеринбурге', 'Екатеринбургтегі'],
    kazan: ['в Казани', 'Қазандағы'],
    'nizhny-novgorod': ['в Нижнем Новгороде', 'Төменгі Новгородтағы'],
    krasnodar: ['в Краснодаре', 'Краснодардағы'],
    samara: ['в Самаре', 'Самарадағы'],
    'rostov-on-don': ['в Ростове-на-Дону', 'Дондағы Ростовтағы'],
    chelyabinsk: ['в Челябинске', 'Челябідегі'],
    ufa: ['в Уфе', 'Уфадағы'],
    perm: ['в Перми', 'Пермьдегі'],
    voronezh: ['в Воронеже', 'Воронеждегі'],
    krasnoyarsk: ['в Красноярске', 'Красноярскідегі'],
    omsk: ['в Омске', 'Омбыдағы'],
    tomsk: ['в Томске', 'Томскідегі'],
    tyumen: ['в Тюмени', 'Түмендегі'],
    saratov: ['в Саратове', 'Саратовтағы'],
    volgograd: ['в Волгограде', 'Волгоградтағы'],
    innopolis: ['в Иннополисе', 'Иннополистегі'],
    kaliningrad: ['в Калининграде', 'Калининградтағы'],
  },
}

const MARKET_OF_CITY = Object.fromEntries(Object.entries(CITY_PAGES).flatMap(([country, cities]) => Object.keys(cities).map(slug => [slug, country])))
export const CITY_ROUTES = Object.keys(MARKET_OF_CITY).map(slug => `cities/${slug}`)
export const cityFromPage = page => (MARKET_OF_CITY[page.replace(/^cities\//, '')] ? page.replace(/^cities\//, '') : null)
export const marketOfCity = slug => MARKET_OF_CITY[slug]
export const cityPath = slug => (MARKET_OF_CITY[slug] ? `/cities/${slug}` : null)
// "in Almaty", "в Алматы"; in Kazakh the form that stands before a noun, "Алматыдағы бос орындар".
export const inCity = (slug, lang) => {
  const forms = CITY_PAGES[MARKET_OF_CITY[slug]][slug]
  return lang === 'ru' ? forms[0] : lang === 'kk' ? forms[1] : `in ${cityName(slug, 'en')}`
}
