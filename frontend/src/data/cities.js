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
}
const INDEX = { en: 0, ru: 1, kk: 2 }
export const cityName = (slug, lang) => NAMES[slug]?.[INDEX[lang] ?? 0] || slug.charAt(0).toUpperCase() + slug.slice(1)
