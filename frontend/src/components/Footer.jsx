import { useApp } from '../context/AppContext'
import { useAddressCountry } from '../data/marketText'
import styles from '../pages/Hero.module.css'
import BrandLogo from './BrandLogo'

export default function Footer() {
  const { t, link } = useApp()
  const inMarket = useAddressCountry()
  return <div className={`siteFooter ${styles.container}`}>
    <footer className={styles.footer}>
      <div className={styles.footerBrand}><a href={link('/')} aria-label="CareerFlow"><BrandLogo /></a><p>{t.product.footerDescription}</p><span>© {new Date().getFullYear()} CareerFlow</span></div>
      <nav aria-label={t.footer.links}>
        <section><h2>{t.shell.nav.market}</h2><ul>
          <li><a href={link(inMarket('/market'))}>{t.shell.marketOverview}</a></li>
          <li><a href={link(inMarket('/professions'))}>{t.shell.professionPage.breadcrumb}</a></li>
          <li><a href={link(inMarket('/skills'))}>{t.shell.skillPage.breadcrumb}</a></li>
          <li><a href={link(inMarket('/cities'))}>{t.shell.cityPage.breadcrumb}</a></li>
          <li><a href={link(inMarket('/salaries'))}>{t.shell.salariesPage.nav}</a></li>
          <li><a href={link(inMarket('/juniors'))}>{t.shell.juniorsPage.nav}</a></li>
        </ul></section>
        <section><h2>{t.product.footerProduct}</h2><ul>
          <li><a href={link('/about')}>{t.beta.about}</a></li>
          <li><a href={link('/learn')}>{t.learn.title}</a></li>
          <li><a href={link('/learn/python')}>{t.learn.python.title}</a></li>
          <li><a href={link('/tools')}>{t.shell.toolsPage.nav}</a></li>
          <li><a href={link('/changelog')}>{t.product.changelog}</a></li>
          <li><a href={link('/roadmap')}>{t.product.roadmap}</a></li>
        </ul></section>
        <section><h2>{t.product.footerResources}</h2><ul>
          <li><a href="https://github.com/danialyermekov/careerflow" target="_blank" rel="noopener noreferrer">GitHub</a></li>
          <li><a href={link('/contact')}>{t.beta.contact}</a></li>
          <li><a href={link('/privacy')}>{t.footer.privacy}</a></li>
          <li><a href={link('/terms')}>{t.beta.terms}</a></li>
          <li><a href={link('/disclaimer')}>{t.beta.disclaimer}</a></li>
        </ul></section>
      </nav>
    </footer>
  </div>
}
