// Texts for the learning plan: one path of steps ordered by vacancies opened per hour of study.
import { plural } from './shellI18n'

const vacancyWords = {
  en: ['vacancy', 'vacancies'],
  ru: ['вакансия', 'вакансии', 'вакансий'],
  kk: ['бос орын', 'бос орын'],
}
const count = (lang, n) => `${n} ${plural(lang, n, vacancyWords[lang])}`

export const planTranslations = {
  en: {
    title: profession => `Plan for ${profession}`,
    method: 'The skills you are missing, in the order that opens the most vacancies per hour of study. Hours are approximate.',
    now: 'Next step',
    stepOf: (n, total) => `Step ${n} of ${total}`,
    gain: n => `+${count('en', n)} you could apply to`,
    share: n => `asked in ${n}% of vacancies`,
    hours: (n, estimated) => estimated ? `≈ ${n} h` : `≈ ${n} h, course length`,
    summary: (before, after, total) => `You could apply to ${count('en', before)} of ${total} now, and to ${after} after the whole plan.`,
    readyNote: 'Counted like on the overview: vacancies where you miss at most one skill.',
    totalHours: hours => `≈ ${hours} h in all`,
    learned: 'Learned',
    completedTitle: 'Learned',
    allDone: 'Every step is marked. Look at the vacancies that fit you now.',
    impact: (before, after) => after > before
      ? `With what you marked: ${count('en', after)} you could apply to, instead of ${before}.`
      : `With what you marked you could apply to ${count('en', after)}.`,
    impactRank: (before, after) => before !== after ? ` The profession moved from #${before} to #${after} among the 20.` : '',
    impactLoading: 'Counting the vacancies…',
    seeVacancies: 'Open these vacancies',
    loading: 'Putting the steps in order…',
    unordered: 'The order could not be counted right now, so steps follow the skill groups.',
    moreTools: 'Course filters and skill prerequisites',
    openPlan: 'Open the plan',
    stepsLeft: n => `${n} ${n === 1 ? 'step' : 'steps'} left`,
    courseHours: n => `${n} h`,
  },
  ru: {
    title: profession => `План: ${profession}`,
    method: 'Недостающие навыки в порядке, который открывает больше всего вакансий на час учёбы. Часы примерные.',
    now: 'Следующий шаг',
    stepOf: (n, total) => `Шаг ${n} из ${total}`,
    gain: n => `+${count('ru', n)}, куда можно откликаться`,
    share: n => `нужен в ${n}% вакансий`,
    hours: (n, estimated) => estimated ? `≈ ${n} ч` : `≈ ${n} ч, длина курса`,
    summary: (before, after, total) => `Сейчас можно откликаться на ${count('ru', before)} из ${total}, после всего плана — на ${after}.`,
    readyNote: 'Считается как на обзоре: вакансии, где не хватает не больше одного навыка.',
    totalHours: hours => `всего ≈ ${hours} ч`,
    learned: 'Изучено',
    completedTitle: 'Изучено',
    allDone: 'Все шаги отмечены. Посмотрите вакансии, которые теперь вам подходят.',
    impact: (before, after) => after > before
      ? `С отмеченными навыками: ${count('ru', after)}, куда можно откликаться, вместо ${before}.`
      : `С отмеченными навыками можно откликаться на ${count('ru', after)}.`,
    impactRank: (before, after) => before !== after ? ` Профессия поднялась с ${before}-го на ${after}-е место из 20.` : '',
    impactLoading: 'Считаем вакансии…',
    seeVacancies: 'Открыть эти вакансии',
    loading: 'Расставляем шаги по порядку…',
    unordered: 'Порядок сейчас не посчитался, поэтому шаги идут по группам навыков.',
    moreTools: 'Фильтры курсов и связи навыков',
    openPlan: 'Открыть план',
    stepsLeft: n => `${plural('ru', n, ['остался', 'осталось', 'осталось'])} ${n} ${plural('ru', n, ['шаг', 'шага', 'шагов'])}`,
    courseHours: n => `${n} ч`,
  },
  kk: {
    title: profession => `Жоспар: ${profession}`,
    method: 'Жетпейтін дағдылар бір сағат оқуға ең көп бос орын ашатын ретпен берілген. Сағаттар шамамен.',
    now: 'Келесі қадам',
    stepOf: (n, total) => `${total} қадамның ${n}-і`,
    gain: n => `өтініш беруге болатын +${count('kk', n)}`,
    share: n => `бос орындардың ${n}%-ында сұралады`,
    hours: (n, estimated) => estimated ? `≈ ${n} сағ` : `≈ ${n} сағ, курс ұзақтығы`,
    summary: (before, after, total) => `Қазір ${total} бос орынның ${before}-іне өтініш беруге болады, бүкіл жоспардан кейін — ${after}-іне.`,
    readyNote: 'Шолудағыдай саналады: бір дағдыдан артық жетпейтін бос орындар.',
    totalHours: hours => `барлығы ≈ ${hours} сағ`,
    learned: 'Меңгерілді',
    completedTitle: 'Меңгерілді',
    allDone: 'Барлық қадам белгіленді. Енді сізге сай келетін бос орындарды қараңыз.',
    impact: (before, after) => after > before
      ? `Белгіленген дағдылармен: ${before} орнына ${count('kk', after)} өтініш беруге болады.`
      : `Белгіленген дағдылармен ${count('kk', after)} өтініш беруге болады.`,
    impactRank: (before, after) => before !== after ? ` Мамандық 20-ның ішінде ${before}-орыннан ${after}-орынға көтерілді.` : '',
    impactLoading: 'Бос орындарды санап жатырмыз…',
    seeVacancies: 'Осы бос орындарды ашу',
    loading: 'Қадамдарды ретке келтіріп жатырмыз…',
    unordered: 'Рет қазір есептелмеді, сондықтан қадамдар дағды топтары бойынша берілген.',
    moreTools: 'Курс сүзгілері және дағды байланыстары',
    openPlan: 'Жоспарды ашу',
    stepsLeft: n => `${n} қадам қалды`,
    courseHours: n => `${n} сағ`,
  },
}
