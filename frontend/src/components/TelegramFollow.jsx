import { useEffect, useState } from 'react'
import { useApp } from '../context/AppContext'
import { getTelegramBot } from '../utils/api'
import { track } from '../utils/usage'
import styles from '../pages/MarketPage.module.css'

// The same rule as the bot's /start argument (backend/application/telegram_bot.py): 'UI/UX Designer' -> 'ui-ux-designer'.
export const professionSlug = name => name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '')

let botRequest = null
const loadBot = () => {
  botRequest ||= Promise.resolve().then(getTelegramBot).then(data => data?.username || null).catch(() => { botRequest = null; return null })
  return botRequest
}
export const forgetTelegramBot = () => { botRequest = null }

// "Follow in Telegram" for one profession, or `juniors` for vacancies open to juniors in every profession;
// hidden while the bot is not configured on the server.
export default function TelegramFollow({ profession, juniors = false, country = 'KZ' }) {
  const { t } = useApp()
  const text = juniors ? { ...t.shell.telegram, ...t.shell.telegram.juniors }
    : country === 'RU' ? { ...t.shell.telegram, text: t.shell.telegram.russiaText } : t.shell.telegram
  const [username, setUsername] = useState(null)
  useEffect(() => {
    let active = true
    loadBot().then(name => { if (active) setUsername(name) })
    return () => { active = false }
  }, [])
  if (!username || (!profession && !juniors)) return null
  const href = `https://t.me/${encodeURIComponent(username)}?start=${country === 'RU' ? 'ru-' : ''}${juniors ? 'juniors' : professionSlug(profession)}`
  return <section className={`${styles.card} ${styles.cta}`} aria-labelledby="telegram-follow">
    <div><h2 id="telegram-follow">{text.title}</h2><p>{text.text}</p></div>
    <a className={styles.ctaButton} href={href} target="_blank" rel="noopener noreferrer"
      onClick={() => track('telegram_follow', juniors ? 'juniors' : 'market', juniors ? 'juniors' : profession)}>{text.button}</a>
  </section>
}
