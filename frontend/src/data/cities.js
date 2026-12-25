// Display names of the city slugs the backend stores (domain/postings.py CITY_ALIASES).
const NAMES = {
  astana: ['Astana', 'Астана', 'Астана'], almaty: ['Almaty', 'Алматы', 'Алматы'], shymkent: ['Shymkent', 'Шымкент', 'Шымкент'],
  karaganda: ['Karaganda', 'Караганда', 'Қарағанды'], atyrau: ['Atyrau', 'Атырау', 'Атырау'], aktau: ['Aktau', 'Актау', 'Ақтау'],
  aktobe: ['Aktobe', 'Актобе', 'Ақтөбе'], kostanay: ['Kostanay', 'Костанай', 'Қостанай'], pavlodar: ['Pavlodar', 'Павлодар', 'Павлодар'],
  oskemen: ['Oskemen', 'Усть-Каменогорск', 'Өскемен'], oral: ['Oral', 'Уральск', 'Орал'], semey: ['Semey', 'Семей', 'Семей'],
  taraz: ['Taraz', 'Тараз', 'Тараз'], petropavl: ['Petropavl', 'Петропавловск', 'Петропавл'], kokshetau: ['Kokshetau', 'Кокшетау', 'Көкшетау'],
  kyzylorda: ['Kyzylorda', 'Кызылорда', 'Қызылорда'], taldykorgan: ['Taldykorgan', 'Талдыкорган', 'Талдықорған'],
  turkestan: ['Turkestan', 'Туркестан', 'Түркістан'], zhezkazgan: ['Zhezkazgan', 'Жезказган', 'Жезқазған'],
  ekibastuz: ['Ekibastuz', 'Экибастуз', 'Екібастұз'], temirtau: ['Temirtau', 'Темиртау', 'Теміртау'], konaev: ['Konaev', 'Конаев', 'Қонаев'],
  rudny: ['Rudny', 'Рудный', 'Рудный'], zhanaozen: ['Zhanaozen', 'Жанаозен', 'Жаңаөзен'], balkhash: ['Balkhash', 'Балхаш', 'Балқаш'],
  satpayev: ['Satpayev', 'Сатпаев', 'Сәтбаев'], stepnogorsk: ['Stepnogorsk', 'Степногорск', 'Степногорск'],
  ridder: ['Ridder', 'Риддер', 'Риддер'],
  // Russia (domain/postings.py RU_CITY_ALIASES)
  moscow: ['Moscow', 'Москва', 'Мәскеу'], 'saint-petersburg': ['Saint Petersburg', 'Санкт-Петербург', 'Санкт-Петербор'],
  novosibirsk: ['Novosibirsk', 'Новосибирск', 'Новосібір'], yekaterinburg: ['Yekaterinburg', 'Екатеринбург', 'Екатеринбург'],
  kazan: ['Kazan', 'Казань', 'Қазан'], 'nizhny-novgorod': ['Nizhny Novgorod', 'Нижний Новгород', 'Төменгі Новгород'],
  chelyabinsk: ['Chelyabinsk', 'Челябинск', 'Челябі'], samara: ['Samara', 'Самара', 'Самара'], omsk: ['Omsk', 'Омск', 'Омбы'],
  'rostov-on-don': ['Rostov-on-Don', 'Ростов-на-Дону', 'Дондағы Ростов'], ufa: ['Ufa', 'Уфа', 'Уфа'],
  krasnoyarsk: ['Krasnoyarsk', 'Красноярск', 'Красноярск'], voronezh: ['Voronezh', 'Воронеж', 'Воронеж'], perm: ['Perm', 'Пермь', 'Пермь'],
  volgograd: ['Volgograd', 'Волгоград', 'Волгоград'], krasnodar: ['Krasnodar', 'Краснодар', 'Краснодар'], saratov: ['Saratov', 'Саратов', 'Саратов'],
  tyumen: ['Tyumen', 'Тюмень', 'Түмен'], tomsk: ['Tomsk', 'Томск', 'Томск'], innopolis: ['Innopolis', 'Иннополис', 'Иннополис'],
  kaliningrad: ['Kaliningrad', 'Калининград', 'Калининград'], izhevsk: ['Izhevsk', 'Ижевск', 'Ижевск'], irkutsk: ['Irkutsk', 'Иркутск', 'Иркутск'],
  vladivostok: ['Vladivostok', 'Владивосток', 'Владивосток'], khabarovsk: ['Khabarovsk', 'Хабаровск', 'Хабаровск'],
  yaroslavl: ['Yaroslavl', 'Ярославль', 'Ярославль'], tula: ['Tula', 'Тула', 'Тула'], ryazan: ['Ryazan', 'Рязань', 'Рязань'],
  penza: ['Penza', 'Пенза', 'Пенза'], ulyanovsk: ['Ulyanovsk', 'Ульяновск', 'Ульяновск'], barnaul: ['Barnaul', 'Барнаул', 'Барнаул'],
  taganrog: ['Taganrog', 'Таганрог', 'Таганрог'], belgorod: ['Belgorod', 'Белгород', 'Белгород'], kaluga: ['Kaluga', 'Калуга', 'Калуга'],
  tver: ['Tver', 'Тверь', 'Тверь'], ivanovo: ['Ivanovo', 'Иваново', 'Иваново'], zelenograd: ['Zelenograd', 'Зеленоград', 'Зеленоград'],
  orenburg: ['Orenburg', 'Оренбург', 'Оренбург'], lipetsk: ['Lipetsk', 'Липецк', 'Липецк'], tolyatti: ['Tolyatti', 'Тольятти', 'Тольятти'],
  'naberezhnye-chelny': ['Naberezhnye Chelny', 'Набережные Челны', 'Набережные Челны'],
  cheboksary: ['Cheboksary', 'Чебоксары', 'Чебоксары'], kemerovo: ['Kemerovo', 'Кемерово', 'Кемерово'], sochi: ['Sochi', 'Сочи', 'Сочи'],
  stavropol: ['Stavropol', 'Ставрополь', 'Ставрополь'], astrakhan: ['Astrakhan', 'Астрахань', 'Астрахань'],
  vladimir: ['Vladimir', 'Владимир', 'Владимир'], smolensk: ['Smolensk', 'Смоленск', 'Смоленск'], kirov: ['Kirov', 'Киров', 'Киров'],
  obninsk: ['Obninsk', 'Обнинск', 'Обнинск'],
}
const INDEX = { en: 0, ru: 1, kk: 2 }
export const cityName = (slug, lang) => NAMES[slug]?.[INDEX[lang] ?? 0] || slug.charAt(0).toUpperCase() + slug.slice(1)
// Where a vacancy is open: its city and, for the same job posted in several, the others (backend `other_cities`).
export const vacancyCities = (job, lang) => [job.location_city, ...(job.other_cities || [])].filter(Boolean).map(slug => cityName(slug, lang))
// "Almaty, Astana +1 · Office"; empty for a posting that names no city.
export function cityTag(job, lang, formats) {
  const cities = vacancyCities(job, lang)
  if (!cities.length) return ''
  const names = cities.slice(0, 2).join(', ') + (cities.length > 2 ? ` +${cities.length - 2}` : '')
  const format = job.work_format && job.work_format !== 'remote' ? formats[job.work_format] : ''
  return format ? `${names} · ${format}` : names
}
