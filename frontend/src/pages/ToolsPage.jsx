import { useState } from 'react'
import { useApp } from '../context/AppContext'
import styles from './ToolsPage.module.css'

const MCP_ADDRESS = 'https://careerflow.live/mcp'
const REPO = 'https://github.com/danialyermekov/careerflow-cli'
const CURSOR = JSON.stringify({ mcpServers: { careerflow: { url: MCP_ADDRESS } } }, null, 2)
// Only commands of the released version: the page is read before the next one is out.
const COMMANDS = ['careerflow', 'careerflow vacancies --profession da --skills "python, sql"', 'careerflow compare java python go',
  'careerflow compare-cities almaty astana moscow', 'careerflow match "python, sql, excel"']

function Code({ children, label }) {
  const { t } = useApp()
  const text = t.shell.toolsPage
  const [copied, setCopied] = useState(false)
  const copy = () => navigator.clipboard?.writeText(children).then(() => {
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }).catch(() => {}) // the command can still be selected by hand
  return <div className={styles.code}>
    <pre><code>{children}</code></pre>
    <button type="button" aria-label={`${text.copy}: ${label}`} onClick={copy}>{copied ? text.copied : text.copy}</button>
    <span className={styles.hidden} role="status">{copied ? text.copied : ''}</span>
  </div>
}

// How to get the same market in an AI assistant (MCP) and in a terminal (careerflow-cli).
export default function ToolsPage() {
  const { t } = useApp()
  const text = t.shell.toolsPage
  const outside = (href, label) => <a href={href} target="_blank" rel="noopener noreferrer">{label}</a>
  return <main id="main" className="betaPage productPage readingPage">
    <header className="publicHeading"><div><h1>{text.title}</h1><p>{text.intro}</p></div></header>
    <section className="publicSection" aria-labelledby="tools-ai">
      <h2 id="tools-ai">{text.aiTitle}</h2><p>{text.aiIntro}</p>
      <div className={styles.steps}>
        <div><h3>Claude, ChatGPT</h3><p>{text.address}</p><Code label={text.addressLabel}>{MCP_ADDRESS}</Code></div>
        <div><h3>Claude Code</h3><p>{text.run}</p><Code label="Claude Code">{`claude mcp add --transport http --scope user careerflow ${MCP_ADDRESS}`}</Code></div>
        <div><h3>Cursor</h3><p>{text.file('~/.cursor/mcp.json')}</p><Code label="Cursor">{CURSOR}</Code></div>
      </div>
      <h3>{text.askTitle}</h3>
      <ul>{text.questions.map(question => <li key={question}>{question}</li>)}</ul>
      <p className="publicNote">{text.aiMore} {outside(`${REPO}/blob/main/docs/MCP.md`, text.aiDocs)}</p>
    </section>
    <section className="publicSection" aria-labelledby="tools-cli">
      <h2 id="tools-cli">{text.cliTitle}</h2><p>{text.cliIntro}</p>
      <div className={styles.steps}>
        <div><h3>{text.tryTitle}</h3><p>{text.tryNote} {outside('https://docs.astral.sh/uv/getting-started/installation/', text.uv)}</p><Code label={text.tryTitle}>uvx --from careerflow-cli careerflow</Code></div>
        <div><h3>{text.installTitle}</h3><p>{text.installNote}</p><Code label={text.installTitle}>uv tool install careerflow-cli</Code></div>
      </div>
      <h3>{text.commandsTitle}</h3>
      <dl className={styles.commands}>{COMMANDS.map((command, index) => <div key={command}><dt><code>{command}</code></dt><dd>{text.commands[index]}</dd></div>)}</dl>
      <p className="publicNote">{text.cliMore} {outside(`${REPO}/blob/main/docs/INSTALL.md`, text.installDocs)}, {outside(`${REPO}/blob/main/docs/COMMANDS.md`, text.commandDocs)}.</p>
    </section>
  </main>
}
