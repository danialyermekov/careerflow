import { useApp } from '../context/AppContext'

const technologies = ['Python', 'FastAPI', 'React', 'PostgreSQL', 'Supabase Auth', 'scikit-learn', 'Docker']
export default function About({ onExploreAdvisor }) {
  const { t, link } = useApp()
  const text = t.product
  return <main id="main" className="betaPage productPage readingPage">
    <header className="publicHeading"><div><h1>{text.about}</h1><p>{text.betaNote}</p></div></header>
    <section className="publicSection"><h2>{text.whatTitle}</h2><p>{text.whatText}</p></section>
    <section className="publicSection"><h2>{text.howTitle}</h2><ol>{text.howSteps.map(step => <li key={step}>{step}</li>)}</ol><p className="publicNote">{text.limitation}</p></section>
    <section className="publicSection" id="methodology"><h2>{text.methodTitle}</h2><ul>{text.methodItems.map(item => <li key={item}>{item}</li>)}</ul></section>
    <section className="publicSection"><h2>{text.technology}</h2><ul className="technologyList">{technologies.map(name => <li key={name}>{name}</li>)}</ul></section>
    <section className="publicSection"><h2>{text.developerTitle}</h2><h3>Danial Yermekov</h3><p className="publicNote">{text.developerRole}</p><p>{text.developerText}</p>
      <p className="publicLinks"><a href="https://github.com/danialyermekov" target="_blank" rel="noopener noreferrer">GitHub ↗</a><a href="https://www.linkedin.com/in/danial-yermekov/" target="_blank" rel="noopener noreferrer">LinkedIn ↗</a></p>
      <p><a href="https://github.com/danialyermekov/Career-Recommendation-System#contributors" target="_blank" rel="noopener noreferrer">{text.historicalCredits}</a></p>
      <p className="publicNote">{t.experience.contact} <a href="mailto:contact@careerflow.live">contact@careerflow.live</a></p>
    </section>
    <aside className="advisorShowcase" aria-labelledby="advisor-showcase-title"><h2 id="advisor-showcase-title">{text.aiTitle}</h2><p>{text.aiText}</p>
      <ul>{text.aiCapabilities.map(item => <li key={item}>{item}</li>)}</ul><p className="publicNote">{text.aiProvider}</p>
      <button type="button" className="v3PrimaryBtn" onClick={onExploreAdvisor}>{text.aiExplore}</button><p className="publicNote">{text.aiNext}</p>
    </aside>
    <p className="publicLinks"><a href={link('/feedback')}>{text.feedback}</a><a href={link('/changelog')}>{text.changelog}</a><a href={link('/roadmap')}>{text.roadmap}</a></p>
  </main>
}
