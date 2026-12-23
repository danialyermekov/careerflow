import styles from './BrandLogo.module.css'

export default function BrandLogo() {
  return <span className={styles.brand}><span className={styles.mark} aria-hidden="true" />CareerFlow</span>
}
