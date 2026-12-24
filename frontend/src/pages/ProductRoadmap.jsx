import { useEffect, useState } from 'react'
import { useApp } from '../context/AppContext'
import { productRoadmap } from '../data/productUpdates'
import { SkeletonLines } from '../components/Skeleton'
import { getPublicRoadmap } from '../utils/api'

const GROUP_LABEL = { inProgress: 'inProgress', planned: 'roadmapPlanned', completed: 'completed', exploring: 'exploring' }

export default function ProductRoadmap() {
  const { t, link } = useApp()
  const text = t.product
  const [ideas, setIdeas] = useState([])
  const [status, setStatus] = useState('loading')
  useEffect(() => {
    let active = true
    getPublicRoadmap().then(data => { if (active) { setIdeas(data.items); setStatus('ready') } }).catch(() => { if (active) setStatus('error') })
    return () => { active = false }
  }, [])
  return <main id="main" className="betaPage productPage maintenancePage roadmapPage">
    <header className="publicHeading"><div><h1>{text.roadmap}</h1><p>{text.roadmapSubtitle}</p></div></header>
    {Object.entries(productRoadmap).filter(([, keys]) => keys.length).map(([group, keys]) =>
      <section className="roadmapGroup" data-group={group} key={group} aria-labelledby={`roadmap-${group}`}>
        <h2 id={`roadmap-${group}`}>{text[GROUP_LABEL[group]]} <span className="roadmapCount">{keys.length}</span></h2>
        <ul className="roadmapCards">{keys.map(key => <li key={key} id={key} className="roadmapCard">
          <h3>{text.roadmapItems[key]}</h3><p>{text.roadmapDetails[key]}</p>
        </li>)}</ul>
      </section>)}
    <section className="publicSection" aria-busy={status === 'loading' || undefined}><h2>{text.communityIdeas}</h2>
      {status === 'loading' && <SkeletonLines lines={2} label={t.beta.loading} />}
      {status === 'error' && <p role="alert">{text.roadmapError}</p>}
      {status === 'ready' && !ideas.length && <p className="publicNote">{text.noLinkedIdeas}</p>}
      {ideas.length > 0 && <ul>{ideas.map(idea => <li key={idea.id}><a href={link(`/roadmap#${idea.roadmap_key}`)}>{idea.title}</a> · {text[idea.development_status]} · {idea.votes} {text.votes}{idea.developer_feedback && <> · {text.developer}</>}</li>)}</ul>}
      <p className="publicNote">{text.roadmapNote}</p>
      <a href={link('/feedback')}>{text.shareFeedback}</a>
    </section>
  </main>
}
