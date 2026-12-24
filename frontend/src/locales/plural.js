// The word that goes with a number: plural('ru', 3, ['навык', 'навыка', 'навыков']).
const forms = {
  en: (n, [one, other]) => (n === 1 ? one : other),
  ru: (n, [one, few, many]) => {
    const tens = n % 100
    const units = n % 10
    if (tens >= 11 && tens <= 14) return many
    if (units === 1) return one
    if (units >= 2 && units <= 4) return few
    return many
  },
  kk: (n, [word]) => word,
}
export const plural = (lang, n, words) => (forms[lang] || forms.en)(n, words)
