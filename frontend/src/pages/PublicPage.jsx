import { useApp } from '../context/AppContext'
export default function PublicPage({ page }) {
  const { t, link } = useApp()
  const text = t.beta
  return <main id="main" className="betaPage readingPage">
    <header className="publicHeading"><h1>{text[page]}</h1>{page === 'terms' && <p>{text.termsUpdated}</p>}</header>
    <article className={`betaCard ${page === 'contact' ? '' : 'legalContent'}`}>
      {(page === 'contact' ? [text.contactText] : text[`${page}Text`]).map((p, index) => <section key={p} className="legalSection">{page !== 'contact' && t.beta[`${page}Headings`][index] && <h2>{t.beta[`${page}Headings`][index]}</h2>}<p>{(page === 'privacy' && index === 2 ? t.product.feedbackPrivacy : p).split('contact@careerflow.live').map((part, i) => <span key={i}>{i > 0 && <a href="mailto:contact@careerflow.live">contact@careerflow.live</a>}{part}</span>)}</p></section>)}
      {page === 'privacy' && <section className="legalSection"><h2>{text.privacyPreviewHeading}</h2><p>{t.experience.privacy}</p></section>}
      {page === 'privacy' && <section className="legalSection"><h2>{text.privacyTelegramHeading}</h2><p>{text.privacyTelegram}</p></section>}
      {page === 'terms' && <p>{t.experience.contact} <a href="mailto:contact@careerflow.live">contact@careerflow.live</a></p>}
      {page === 'contact' && <>
        <p><a href="https://github.com/danialyermekov/careerflow" target="_blank" rel="noopener noreferrer">GitHub</a></p>
      </>}
      {page === 'contact' && <>
        <p><a href="mailto:contact@careerflow.live">contact@careerflow.live</a></p>
        <p><a href="https://www.linkedin.com/in/danial-yermekov/" target="_blank" rel="noopener noreferrer">LinkedIn · Danial Yermekov</a></p>
        <p><a href="https://github.com/danialyermekov/careerflow/issues" target="_blank" rel="noopener noreferrer">{text.issues}</a></p>
        <a href={link('/feedback')}>{t.product.feedback}</a>
      </>}
    </article>
  </main>
}
