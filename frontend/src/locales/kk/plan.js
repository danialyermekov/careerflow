// Texts for the learning plan: one path of steps ordered by vacancies opened per hour of study.
import { plural } from '../plural'

const vacancyWords = ['бос орын', 'бос орын']
const count = n => `${n} ${plural('kk', n, vacancyWords)}`

export default {
  title: profession => `Жоспар: ${profession}`,
  method: 'Жетпейтін дағдылар бір сағат оқуға ең көп бос орын ашатын ретпен берілген. Сағаттар шамамен.',
  now: 'Келесі қадам',
  stepOf: (n, total) => `${total} қадамның ${n}-і`,
  practiceSolved: (n, total) => `Осы браузерде ${total} тапсырманың ${n}-і шешілді`,
  practiceContinue: 'Жалғастыру',
  practicePassed: 'Практика тапсырмаларының көбін шештіңіз.',
  practiceMark: 'Қадамды меңгерілді деп белгілеу',
  gain: n => `өтініш беруге болатын +${count(n)}`,
  share: n => `бос орындардың ${n}%-ында сұралады`,
  hours: (n, estimated) => estimated ? `≈\u00a0${n}\u00a0сағ` : `≈\u00a0${n}\u00a0сағ, курс ұзақтығы`,
  summary: (before, after, total) => `Қазір ${total} бос орынның ${before}-іне өтініш беруге болады, бүкіл жоспардан кейін — ${after}-іне.`,
  readyNote: 'Шолудағыдай саналады: ең көбі бір дағды жетіспейтін бос орындар. Екіден аз дағды аталған бос орындар есептелмейді.',
  totalHours: hours => `Барлығы ≈\u00a0${hours}\u00a0сағ оқу.`,
  learned: 'Меңгерілді',
  completedTitle: 'Меңгерілді',
  allDone: 'Барлық қадам белгіленді. Енді сізге сай келетін бос орындарды қараңыз.',
  impact: (before, after) => after > before
    ? `Белгіленген дағдылармен: ${before} орнына ${count(after)} өтініш беруге болады.`
    : `Белгіленген дағдылармен ${count(after)} өтініш беруге болады.`,
  impactRank: (before, after, total) => before !== after ? ` Мамандық ${total} мамандықтың ішінде ${before}-орыннан ${after}-орынға көтерілді.` : '',
  impactLoading: 'Бос орындарды санап жатырмыз…',
  seeVacancies: 'Осы бос орындарды ашу',
  loading: 'Қадамдарды ретке келтіріп жатырмыз…',
  unordered: 'Рет қазір есептелмеді, сондықтан қадамдар дағды топтары бойынша берілген.',
  moreTools: 'Курс сүзгілері және дағды байланыстары',
  viewSteps: 'Жоспар қадамдары',
  viewDependencies: 'Дағды байланыстары',
  hideExtraCourses: 'Қосымша курстарды жасыру',
  openPlan: 'Жоспарды ашу',
  zeroTitle: name => `Нөлден жоспар: ${name}`,
  zeroText: 'Сіз дағдыларды көрсетпедіңіз, сондықтан жоспар ең қажеттісінен басталады.',
  covered: 'Осы мамандықтың барлық негізгі дағдыларын меңгергенсіз. Бос орындарды қараңыз.',
  stepsLeft: n => `${n} қадам қалды`,
  courseHours: n => `${n} сағ`,
  paceLabel: 'Аптасына сағат',
  paceNone: 'Қарқынсыз',
  paceOption: n => `${n} сағ`,
  dueBy: date => `${date} дейін`,
  finishBy: date => `Осы қарқынмен жоспар шамамен ${date} аяқталады.`,
  remind: 'Келесі қадамды дүйсенбі сайын Telegram-да еске салу',
  remindNote: 'Telegram өтініштер бетінде қосылады.',
  remindLink: 'Telegram қосу',
  projectLabel: 'Соңғы қадам · портфолио жобасы',
  projectNote: 'Осы мамандыққа тән шағын жоба, барлық жоспарға ортақ: оны сұхбатта көрсетіп, талқылауға болады.',
  projectSkills: 'Дағдылар',
}
