// Texts for the learning plan: one path of steps ordered by vacancies opened per hour of study.
import { plural } from '../plural'

const vacancyWords = ['вакансия', 'вакансии', 'вакансий']
const count = n => `${n} ${plural('ru', n, vacancyWords)}`
const toCount = n => `${n} ${plural('ru', n, ['вакансию', 'вакансии', 'вакансий'])}` // «откликаться на 81 вакансию»

export default {
  title: profession => `План: ${profession}`,
  method: 'Недостающие навыки в порядке, который открывает больше всего вакансий на час учёбы. Часы примерные.',
  now: 'Следующий шаг',
  stepOf: (n, total) => `Шаг ${n} из ${total}`,
  practiceSolved: (n, total) => `Решено ${n} из ${total} задач в этом браузере`,
  practiceContinue: 'Продолжить',
  practicePassed: 'Вы решили большую часть задач практики.',
  practiceMark: 'Отметить шаг изученным',
  gain: n => `+${count(n)}, куда можно откликаться`,
  readyAfterFirst: n => `станет доступно: ${count(n)}`,
  readyAfterLater: n => `вместе с предыдущими шагами: ${count(n)}`,
  share: n => `нужен в ${n}% вакансий`,
  hours: (n, estimated) => estimated ? `≈\u00a0${n}\u00a0ч` : `≈\u00a0${n}\u00a0ч, длина курса`,
  summary: (before, after, total) => `Сейчас можно откликаться на ${toCount(before)} из ${total}, после всего плана — на ${after}.`,
  readyNote: 'Считается как на обзоре: вакансии, где не хватает не больше одного навыка. Вакансии, где названо меньше двух навыков, не считаются.',
  totalHours: hours => `Всего ≈\u00a0${hours}\u00a0ч учёбы.`,
  learned: 'Изучено',
  completedTitle: 'Изучено',
  allDone: 'Все шаги отмечены. Посмотрите вакансии, которые теперь вам подходят.',
  impact: (before, after) => after > before
    ? `С отмеченными навыками: ${count(after)}, куда можно откликаться, вместо ${before}.`
    : `С отмеченными навыками можно откликаться на ${toCount(after)}.`,
  impactRank: (before, after, total) => before !== after ? ` Профессия поднялась с ${before}-го на ${after}-е место из ${total}.` : '',
  impactLoading: 'Считаем вакансии…',
  seeVacancies: 'Открыть эти вакансии',
  loading: 'Расставляем шаги по порядку…',
  unordered: 'Порядок сейчас не посчитался, поэтому шаги идут по группам навыков.',
  moreTools: 'Фильтры курсов и связи навыков',
  viewSteps: 'Шаги плана',
  viewDependencies: 'Связи навыков',
  hideExtraCourses: 'Скрыть доп. курсы',
  openPlan: 'Открыть план',
  zeroTitle: name => `План с нуля: ${name}`,
  zeroText: 'Вы не указали навыки, поэтому план начинается с самого нужного.',
  covered: 'Вы знаете все ключевые навыки этой профессии. Посмотрите вакансии.',
  stepsLeft: n => `${plural('ru', n, ['остался', 'осталось', 'осталось'])} ${n} ${plural('ru', n, ['шаг', 'шага', 'шагов'])}`,
  courseHours: n => `${n} ч`,
  paceLabel: 'Часов в неделю',
  paceNone: 'Без темпа',
  paceOption: n => `${n} ч`,
  dueBy: date => `к ${date}`,
  finishBy: date => `В таком темпе план закончится примерно ${date}.`,
  remind: 'Напоминать о следующем шаге в Telegram по понедельникам',
  remindNote: 'Telegram подключается на странице откликов.',
  remindLink: 'Подключить Telegram',
  projectLabel: 'Последний шаг · проект для портфолио',
  projectNote: 'Небольшой типовой проект для этой профессии, один для всех планов: его можно показать и обсудить на собеседовании.',
  projectSkills: 'Навыки',
}
