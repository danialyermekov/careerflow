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
}
const INDEX = { en: 0, ru: 1, kk: 2 }
export const cityName = (slug, lang) => NAMES[slug]?.[INDEX[lang] ?? 0] || slug.charAt(0).toUpperCase() + slug.slice(1)
