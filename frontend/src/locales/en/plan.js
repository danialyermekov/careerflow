// Texts for the learning plan: one path of steps ordered by vacancies opened per hour of study.
import { plural } from '../plural'

const vacancyWords = ['vacancy', 'vacancies']
const count = n => `${n} ${plural('en', n, vacancyWords)}`

export default {
  title: profession => `Plan for ${profession}`,
  method: 'The skills you are missing, in the order that opens the most vacancies per hour of study. Hours are approximate.',
  now: 'Next step',
  stepOf: (n, total) => `Step ${n} of ${total}`,
  practiceSolved: (n, total) => `You solved ${n} of ${total} tasks in this browser`,
  practiceContinue: 'Continue',
  practicePassed: 'You solved most of the practice tasks.',
  practiceMark: 'Mark this step as learned',
  gain: n => `+${count(n)} you could apply to`,
  share: n => `asked in ${n}% of vacancies`,
  hours: (n, estimated) => estimated ? `≈\u00a0${n}\u00a0h` : `≈\u00a0${n}\u00a0h, course length`,
  summary: (before, after, total) => `You could apply to ${count(before)} of ${total} now, and to ${after} after the whole plan.`,
  readyNote: 'Counted like on the overview: vacancies where you miss at most one skill. Vacancies that name fewer than two skills are not counted.',
  totalHours: hours => `About ${hours} h of study in all.`,
  learned: 'Learned',
  completedTitle: 'Learned',
  allDone: 'Every step is marked. Look at the vacancies that fit you now.',
  impact: (before, after) => after > before
    ? `With what you marked: ${count(after)} you could apply to, instead of ${before}.`
    : `With what you marked you could apply to ${count(after)}.`,
  impactRank: (before, after, total) => before !== after ? ` The profession moved from #${before} to #${after} of ${total}.` : '',
  impactLoading: 'Counting the vacancies…',
  seeVacancies: 'Open these vacancies',
  loading: 'Putting the steps in order…',
  unordered: 'The order could not be counted right now, so steps follow the skill groups.',
  moreTools: 'Course filters and skill prerequisites',
  viewSteps: 'Steps',
  viewDependencies: 'Skill prerequisites',
  hideExtraCourses: 'Hide extra courses',
  openPlan: 'Open the plan',
  zeroTitle: name => `Plan from zero: ${name}`,
  zeroText: 'You named no skills, so the plan starts with what is needed most.',
  covered: 'You know every key skill of this profession. Look through the vacancies.',
  stepsLeft: n => `${n} ${n === 1 ? 'step' : 'steps'} left`,
  courseHours: n => `${n} h`,
  paceLabel: 'Hours a week',
  paceNone: 'No pace',
  paceOption: n => `${n} h`,
  dueBy: date => `by ${date}`,
  finishBy: date => `At this pace the plan ends around ${date}.`,
  remind: 'Remind me of the next step in Telegram on Mondays',
  remindNote: 'Telegram is linked on the applications page.',
  remindLink: 'Link Telegram',
  projectLabel: 'Last step · portfolio project',
  projectNote: 'A small project typical of this profession, the same for every plan: something to show and discuss at an interview.',
  projectSkills: 'Skills',
}
