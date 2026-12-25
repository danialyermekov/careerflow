import { useEffect, useState } from 'react'
import { useApp } from '../context/AppContext'
import { getWeeklySummary } from '../utils/api'
import { formatNumber } from '../utils/scoring'
import { ErrorState } from './DataState'
import { SkeletonLines } from './Skeleton'
import { skillLabel } from '../data/skillLabels'

const TEXT = {
  en: {
    title: 'Your week',
    noProfile: 'Pick your skills once and every week this card shows the new vacancies that fit them.',
    start: 'Choose skills',
    none: profession => `No new ${profession} vacancies fit your skills this week. The market is counted every day.`,
    headline: (count, profession) => `${count} new ${profession} ${count === 1 ? 'vacancy fits' : 'vacancies fit'} your skills this week`,
    where: { KZ: 'in Kazakhstan', RU: 'in Russia' },
    split: (ready, almost, country, remote, where) => `${ready} you can apply to now, ${almost} missing two or three skills · ${country} ${where}, ${remote} remote`,
    learn: (skill, count) => `Learn ${skill}: it is the only missing skill in ${count} of them.`,
    all: 'All matching vacancies',
    error: 'Could not load this week’s vacancies.',
  },
  ru: {
    title: 'Ваша неделя',
    noProfile: 'Отметьте навыки один раз, и каждую неделю здесь будут новые вакансии под них.',
    start: 'Отметить навыки',
    none: profession => `За неделю новых вакансий «${profession}» под ваши навыки не появилось. Рынок считаем каждый день.`,
    headline: (count, profession) => `За неделю под ваши навыки появилось новых вакансий «${profession}»: ${count}`,
    where: { KZ: 'в Казахстане', RU: 'в России' },
    split: (ready, almost, country, remote, where) => `${ready} — можно откликаться сейчас, ${almost} — не хватает двух-трёх навыков · ${country} ${where}, ${remote} удалённо`,
    learn: (skill, count) => `Изучите ${skill}: в ${count} из них не хватает только его.`,
    all: 'Все подходящие вакансии',
    error: 'Не удалось загрузить вакансии недели.',
  },
  kk: {
    title: 'Сіздің аптаңыз',
    noProfile: 'Дағдыларыңызды бір рет белгілеңіз, сонда мұнда апта сайын соларға сай жаңа бос орындар шығады.',
    start: 'Дағдыларды белгілеу',
    none: profession => `Осы аптада дағдыларыңызға сай жаңа «${profession}» бос орны шықпады. Нарық күн сайын саналады.`,
    headline: (count, profession) => `Осы аптада дағдыларыңызға сай «${profession}» бойынша жаңа бос орындар: ${count}`,
    where: { KZ: 'Қазақстанда', RU: 'Ресейде' },
    split: (ready, almost, country, remote, where) => `${ready} — қазір өтінім беруге болады, ${almost} — екі-үш дағды жетпейді · ${where} ${country}, қашықтан ${remote}`,
    learn: (skill, count) => `${skill} үйреніңіз: олардың ${count} бос орнында тек осы дағды жетпейді.`,
    all: 'Барлық сай бос орындар',
    error: 'Аптаның бос орындары жүктелмеді.',
  },
}

export default function WeeklySummary({ resultHref }) {
  const { t, lang, link } = useApp()
  const text = TEXT[lang] || TEXT.en
  const [data, setData] = useState(null)
  const [status, setStatus] = useState('loading')
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    let active = true
    setStatus('loading')
    getWeeklySummary()
      .then(body => { if (active) { setData(body); setStatus('ready') } })
      .catch(() => { if (active) setStatus('error') })
    return () => { active = false }
  }, [revision])

  const profession = data?.profession && (t.professions[data.profession] || data.profession)
  const fitting = data ? data.ready + data.almost : 0
  const number = value => formatNumber(value, lang)
  return (
    <section className="betaCard weeklySummary" aria-labelledby="account-weekly-title" aria-busy={status === 'loading' || undefined}>
      <h2 id="account-weekly-title">{text.title}</h2>
      {status === 'loading' && <SkeletonLines lines={2} label={t.beta.loading} />}
      {status === 'error' && <ErrorState message={text.error} retryLabel={t.product.retry} onRetry={() => setRevision(n => n + 1)} />}
      {status === 'ready' && !data.profile && <p>{text.noProfile} <a href={link('/#profile')}>{text.start}</a></p>}
      {status === 'ready' && data.profile && !fitting && <p>{text.none(profession)}</p>}
      {status === 'ready' && data.profile && fitting > 0 && (
        <>
          <p className="weeklyHeadline">{text.headline(number(fitting), profession)}</p>
          <p>{text.split(number(data.ready), number(data.almost), number(data.in_country), number(data.remote), text.where[data.country] || text.where.KZ)}</p>
          <ul className="weeklyList">
            {data.vacancies.map(job => (
              <li key={job.url}>
                <a href={job.url} target="_blank" rel="noopener noreferrer">{job.title}</a>
                {job.company && <span> — {job.company}</span>}
              </li>
            ))}
          </ul>
          {data.learn && <p>{text.learn(skillLabel(data.learn.skill, lang), number(data.learn.unlocks))}</p>}
          {resultHref && <a href={resultHref}>{text.all} →</a>}
        </>
      )}
    </section>
  )
}
