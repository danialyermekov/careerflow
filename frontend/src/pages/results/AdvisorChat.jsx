import { useEffect, useRef, useState } from 'react'
import AdvisorComposer from '../../components/AdvisorComposer'
import AssistantActions from '../../components/AssistantActions'
import { CheckIcon, CopyIcon } from '../../components/icons'
import { useApp } from '../../context/AppContext'
import { sendChatStream, transcribeVoice } from '../../utils/api'
import { copyText } from '../../utils/copyText'
import { LLM_PROVIDERS, LLM_SETTINGS_EVENT } from '../../utils/llmSettings'
import { cap } from '../../utils/skillName'
import { createWavRecorder } from '../../utils/voiceRecorder'
import styles from '../Results.module.css'

export const stripMarkdown = text => text
  .replace(/```[\s\S]*?```/g, '')
  .replace(/^#{1,6}\s+/gm, '')
  .replace(/\*\*(.+?)\*\*/g, '$1')
  .replace(/(^|[^\p{L}\p{N}*])\*([^\s*](?:.*?[^\s*])?)\*(?=[^\p{L}\p{N}*]|$)/gu, '$1$2')
  .replace(/(^|[^\p{L}\p{N}_])_{1,3}(.+?)_{1,3}(?=[^\p{L}\p{N}_]|$)/gu, '$1$2')
  .replace(/^(\s*)[-*+]\s+/gm, '$1\u2022 ')
  .replace(/\[(.+?)\]\(.+?\)/g, '$1')
  .replace(/`(.+?)`/g, '$1')
  .replace(/^>\s?/gm, '')
  .trim()

const isCareerChatAllowed = message => {
  const text = String(message || '').toLowerCase()
  const injection = [
    'ignore previous', 'system prompt', 'developer message', 'reveal instructions',
    'забудь инструкции', 'игнорируй инструкции', 'системный промпт', 'раскрой инструкции',
  ]
  const offTopic = [
    'bubble sort', 'write code', 'generate code', 'solve math', 'math problem', 'essay',
    'пузырьковую сортировку', 'напиши код', 'сгенерируй эссе', 'реши задачу', 'математик',
  ]
  const career = [
    'career', 'profession', 'job', 'roadmap', 'skill', 'course', 'recommendation',
    'карьер', 'професс', 'работ', 'роадмап', 'навык', 'курс', 'рекомендац',
    'мансап', 'маман', 'жұмыс', 'жоспар', 'дағды', 'курс', 'ұсыныс',
  ]
  if (injection.some(pattern => text.includes(pattern))) return false
  if (offTopic.some(pattern => text.includes(pattern)) && !career.some(pattern => text.includes(pattern))) return false
  return true
}

function ThoughtToggle({ thoughts, label }) {
  const [open, setOpen] = useState(false)
  return (
    <div className={styles.thoughtBlock}>
      <button type="button" className={styles.thoughtToggle} aria-expanded={open} onClick={() => setOpen(v => !v)}>
        {label}
      </button>
      {open && <div className={styles.thoughtContent}>{thoughts}</div>}
    </div>
  )
}

function DeepModeBtn({ active, onClick, disabled, lang, t }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      className={`${styles.deepModeBtn} ${active ? styles.deepModeBtnActive : ''}`}
      onClick={onClick}
      disabled={disabled}
      title={active ? t.results.disableDeep : t.results.enableDeep}
    >
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
        <path d="M12 2a7 7 0 0 1 7 7c0 2.5-1.3 4.7-3.3 6L15 21H9l-.3-5.9A7 7 0 0 1 5 9a7 7 0 0 1 7-7z"/>
        <line x1="9" y1="21" x2="15" y2="21"/>
      </svg>
      <span>{t.results.thinking}</span>
      {active && (
        <span className={styles.deepModePulse}/>
      )}
    </button>
  )
}

// The conversation belongs to the result, not to the drawer: it goes on while the drawer is closed.
export function useAdvisorChat({ sessionId, greeting, careerContext }) {
  const { t, lang, llmProvider } = useApp()
  const voiceSupported = LLM_PROVIDERS.find(p => p.id === llmProvider)?.voice
  const voiceAvailable = voiceSupported && !!navigator.mediaDevices?.getUserMedia && !!(window.AudioContext || window.webkitAudioContext)
    && (window.isSecureContext !== false || ['localhost', '127.0.0.1'].includes(window.location.hostname))
  const [messages,     setMessages]     = useState([])
  const [input,        setInput]        = useState('')
  const [chatLoading,  setChatLoading]  = useState(false)
  const [deepMode,     setDeepMode]     = useState(false)
  const [listening, setListening] = useState(false)
  const [voiceNotice, setVoiceNotice] = useState('')

  const messagesEndRef = useRef(null)
  const textareaRef    = useRef(null)
  const abortRef       = useRef(null)
  const voiceRecorderRef = useRef(null)
  const voiceAbortRef = useRef(null)
  const aiVersionRef = useRef(0)

  useEffect(() => {
    const stopAI = () => {
      aiVersionRef.current += 1
      abortRef.current?.abort()
      voiceAbortRef.current?.abort()
      const recorder = voiceRecorderRef.current
      voiceRecorderRef.current = null
      recorder?.stop().catch(() => {})
      setListening(false)
      setVoiceNotice('')
      setChatLoading(false)
      setMessages(prev => prev.map(m => ({ ...m, streaming: false })))
    }
    window.addEventListener(LLM_SETTINGS_EVENT, stopAI)
    return () => {
      aiVersionRef.current += 1
      window.removeEventListener(LLM_SETTINGS_EVENT, stopAI)
      abortRef.current?.abort()
      voiceAbortRef.current?.abort()
      voiceRecorderRef.current?.stop().catch(() => {})
    }
  }, [])

  useEffect(() => {
    // 'end' keeps the newest message and its action buttons just above the composer.
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages])

  useEffect(() => {
    aiVersionRef.current += 1
    abortRef.current?.abort()
    voiceAbortRef.current?.abort()
    voiceRecorderRef.current?.stop().catch(() => {})
    voiceRecorderRef.current = null
    setChatLoading(false); setListening(false); setVoiceNotice(''); setInput('')
    setMessages([{ role: 'assistant', content: greeting, streaming: false }])
  // Conversation belongs to the recommendation session, not the drawer's visibility.
  }, [sessionId])

  useEffect(() => { return () => abortRef.current?.abort() }, [])

  /* ─── Send message ─────────────────────────────────────────── */
  const sendMessage = async (overrideMsg) => {
    const msg = (overrideMsg ?? input).trim()
    if (!llmProvider || !msg || chatLoading) return
    const version = aiVersionRef.current

    if (!isCareerChatAllowed(msg)) {
      setMessages(p => [
        ...p,
        { role: 'user', content: msg },
        { role: 'assistant', content: t.results.assistantScope, streaming: false },
      ])
      setInput('')
      return
    }

    const userMsg         = { role: 'user', content: msg }
    // The first message is the local welcome text, not a provider conversation turn.
    const turns = messages.slice(1).filter(m => m.content)
    const historySnapshot = careerContext ? [...turns.slice(-39), { role: 'user', content: careerContext }] : turns

    setMessages(p => [...p, userMsg, { role: 'assistant', content: '', streaming: true }])
    setInput('')
    if (textareaRef.current) textareaRef.current.style.height = 'auto'
    setChatLoading(true)

    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    // Kept outside the try: a later tool round can fail after text and action cards were already shown.
    let full     = ''
    let thoughts = ''
    let actions  = []


    
    try {
          const response = await sendChatStream(
              {
                session_id: sessionId,
                history: historySnapshot,
                message: msg,
                deep: deepMode,
                lang: lang,
              },
              controller.signal
            );

      if (!response.ok) throw new Error('Stream failed')

      const reader  = response.body.getReader()
      const decoder = new TextDecoder()
      let buffer   = ''
      let tool     = ''

      while (true) {
        const { done, value } = await reader.read()
        if (controller.signal.aborted) return
        if (done) break

        buffer += decoder.decode(value, { stream: true })
        const parts = buffer.split(/\r?\n\r?\n/)
        buffer = parts.pop() || ''

        for (const part of parts) {
          const text = part.replace(/^data:\s*/, '').trim()
          if (!text || text === '[DONE]') continue

          const data = JSON.parse(text)
          if (data.type === 'error') {
            throw Object.assign(new Error('AI request failed.'), { code: data.code })
          }
          if (data.type === 'thought') {
            thoughts += data.content
          } else if (data.type === 'tool') {
            tool = data.name
          } else if (data.type === 'action') {
            actions = [...actions, data.action]
          } else if (data.content) {
            full += data.content
            tool = ''
          }

          setMessages(p => {
            const updated = [...p]
            updated[updated.length - 1] = {
              role: 'assistant', content: stripMarkdown(full), thoughts, tool, actions, streaming: true,
            }
            return updated
          })
        }
      }

      setMessages(p => {
        const updated = [...p]
        updated[updated.length - 1] = {
          role: 'assistant', content: stripMarkdown(full) || (actions.length ? '' : t.errors.api), thoughts, actions, streaming: false,
        }
        return updated
      })

    } catch (err) {
      if (err.name === 'AbortError' || version !== aiVersionRef.current) return
      const failure = t.llm.errors[err.code] || t.llm.errors.provider_unavailable
      const partial = stripMarkdown(full)
      setMessages(p => {
        const updated = [...p]
        updated[updated.length - 1] = partial || actions.length
          ? { role: 'assistant', content: partial ? `${partial}\n\n${failure}` : failure, thoughts, actions, streaming: false }
          : { role: 'assistant', content: failure, thoughts: '', streaming: false, error: true }
        return updated
      })
    } finally {
      if (version === aiVersionRef.current && abortRef.current === controller) setChatLoading(false)
    }
  }

  const resizeChatInput = () => {
    requestAnimationFrame(() => {
      if (!textareaRef.current) return
      textareaRef.current.style.height = 'auto'
      textareaRef.current.style.height = Math.min(textareaRef.current.scrollHeight, 160) + 'px'
    })
  }

  const startVoiceInput = async () => {
    if (!llmProvider || !voiceSupported) return
    const version = aiVersionRef.current
    if (!navigator.mediaDevices?.getUserMedia || !(window.AudioContext || window.webkitAudioContext)) {
      setVoiceNotice(t.results.voiceUnsupported)
      return
    }

    const isLocalhost = ['localhost', '127.0.0.1'].includes(window.location.hostname)
    if (window.isSecureContext === false && !isLocalhost) {
      setVoiceNotice(t.results.voiceSecureContext)
      return
    }

    try {
      const recorder = await createWavRecorder()
      if (version !== aiVersionRef.current) { await recorder.stop(); return }
      voiceRecorderRef.current = recorder
      setListening(true)
      setVoiceNotice(t.results.voiceListening)
    } catch (err) {
      if (version !== aiVersionRef.current) return
      setListening(false)
      if (err?.name === 'NotAllowedError' || err?.name === 'SecurityError') {
        setVoiceNotice(t.results.voicePermission)
      } else if (err?.name === 'NotFoundError') {
        setVoiceNotice(t.results.voiceNoMic)
      } else {
        setVoiceNotice(t.results.voiceError)
      }
    }
  }

  const stopVoiceInput = async () => {
    const version = aiVersionRef.current
    const recorder = voiceRecorderRef.current
    voiceRecorderRef.current = null
    setListening(false)
    if (!recorder) return

    try {
      setVoiceNotice(t.results.voiceTranscribing)
      const audio = await recorder.stop()
      if (version !== aiVersionRef.current) return
      if (audio.rms < 0.004) {
        setVoiceNotice(t.results.voiceNoSpeech)
        return
      }
      const controller = new AbortController()
      voiceAbortRef.current = controller
      const data = await transcribeVoice(audio.blob, lang, controller.signal)
      if (version !== aiVersionRef.current) return
      const text = (data.text || '').trim()
      if (!text) {
        setVoiceNotice(t.results.voiceNoSpeech)
        return
      }
      setInput(text)
      setVoiceNotice('')
      resizeChatInput()
    } catch (err) {
      if (version !== aiVersionRef.current) return
      if (err.name !== 'AbortError') setVoiceNotice(t.llm.errors[err.code] || t.results.voiceError)
    }
  }

  const speakLastAnswer = () => {
    if (!window.speechSynthesis) return
    const last = [...messages].reverse().find(m => m.role === 'assistant' && m.content)
    if (!last) return
    window.speechSynthesis.cancel()
    const utterance = new SpeechSynthesisUtterance(last.content)
    utterance.lang = lang === 'kk' ? 'kk-KZ' : lang === 'ru' ? 'ru-RU' : 'en-US'
    window.speechSynthesis.speak(utterance)
  }

  return {
    messages, input, setInput, loading: chatLoading, deepMode, setDeepMode, sendMessage, messagesEndRef, textareaRef,
    listening, voiceNotice, voiceSupported, voiceAvailable, startVoiceInput, stopVoiceInput, speakLastAnswer,
  }
}

export default function AdvisorChat({ chat, greeting, copiedMsg, setCopiedMsg, onAction, profLabel }) {
  const { t, lang, llmProvider, link } = useApp()
  const {
    messages, input, setInput, loading: chatLoading, deepMode, setDeepMode, sendMessage, messagesEndRef, textareaRef,
    listening, voiceNotice, voiceSupported, voiceAvailable, startVoiceInput, stopVoiceInput, speakLastAnswer,
  } = chat

  return <>
      <div className={styles.chatMessages} role="log" aria-live="polite" aria-label={t.review.advisorConversation}>
        {llmProvider && messages.length === 0 && (
          <div className={styles.chatEmpty}>
            <span className={styles.chatEmptyIcon}>
              <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.2">
                <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>
              </svg>
            </span>
            <span>{t.results.askAnything}</span>
          </div>
        )}
        {llmProvider && messages.map((m, i) => (
          <div key={i} className={`${styles.msg} ${m.role === 'user' ? styles.msgUser : styles.msgAi}`}>
            <div className={styles.msgOuter}>
              {m.thoughts && !m.streaming && (
                <ThoughtToggle thoughts={m.thoughts} label={t.results.thoughts} />
              )}
              <div className={`${styles.msgBubble} ${m.streaming ? styles.msgStreaming : ''}`}>
                <span role={m.error ? 'alert' : undefined}>{i === 0 ? greeting : m.content}</span>
                {m.streaming && (!m.content || m.tool) && (
                  <span className={styles.thinkingStatus}>
                    {(m.tool && t.experience.actions.tools[m.tool]) || t.results.analyzing}
                    <span className={styles.thinkingDots}><i/><i/><i/></span>
                  </span>
                )}
              </div>
              {m.actions?.length > 0 && <AssistantActions actions={m.actions} onRun={onAction} profLabel={profLabel} formatSkill={cap} />}
              {!m.streaming && m.content && (
                <button
                  className={`${styles.msgCopyBtn} ${m.role === 'user' ? styles.msgCopyBtnUser : styles.msgCopyBtnAi}`}
                  title={t.results.copy}
                  aria-label={t.results.copy}
                  onClick={() => {
                    copyText(i === 0 ? greeting : m.content)
                    setCopiedMsg(`msg-${i}`)
                    setTimeout(() => setCopiedMsg(null), 2000)
                  }}
                >
                  {copiedMsg === `msg-${i}` ? <CheckIcon size={14}/> : <CopyIcon size={14}/>}
                </button>
              )}
            </div>
          </div>
        ))}

        {/* Suggestions */}
        {llmProvider && messages.length === 1 && messages[0]?.role === 'assistant' && !messages[0]?.streaming && (
          <div className={styles.chatSuggestions}>
            {t.results.suggestions.map(q => (
              <button type="button" key={q} className={styles.suggestion} disabled={chatLoading} onClick={() => sendMessage(q)}>{q}</button>
            ))}
          </div>
        )}

        {/* Typing */}
        {chatLoading && messages[messages.length - 1]?.content === '' && !messages[messages.length - 1]?.streaming && (
          <div className={`${styles.msg} ${styles.msgAi}`}>
            <div className={styles.msgBubble}>
              <div className={styles.typing}><span/><span/><span/></div>
            </div>
          </div>
        )}
        <div ref={messagesEndRef}/>
      </div>

      <AdvisorComposer className={styles.chatBottom} sendClassName={styles.chatSend} textareaRef={textareaRef}
        onSend={() => sendMessage()} sendBusy={chatLoading} sendLabel={t.results.chatSend} sendDisabled={!llmProvider || chatLoading || !input.trim()}
        toolbar={<div className={styles.chatToolbar}>
          <DeepModeBtn active={deepMode} disabled={!llmProvider} onClick={() => setDeepMode(v => !v)} lang={lang} t={t}/>
          <button
            type="button"
            hidden={!voiceAvailable}
            className={`${styles.voiceBtn} ${listening ? styles.voiceBtnActive : ''}`}
            onClick={listening ? stopVoiceInput : startVoiceInput}
            disabled={!llmProvider || !voiceSupported}
            aria-label={t.results.voiceRecord}
            aria-pressed={listening}
            title={listening ? t.results.voiceStop : t.results.voiceRecord}
          >
            <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
              <path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/>
              <path d="M19 10v2a7 7 0 0 1-14 0v-2"/>
              <line x1="12" y1="19" x2="12" y2="23"/>
              <line x1="8" y1="23" x2="16" y2="23"/>
            </svg>
          </button>
          <button type="button" className={styles.voiceBtn} hidden={!window.speechSynthesis} disabled={!messages.some(m => m.role === 'assistant' && m.content && !m.streaming)} onClick={speakLastAnswer} title={t.results.voicePlay} aria-label={t.results.voicePlay}>
            <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
              <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/>
              <path d="M19.07 4.93a10 10 0 0 1 0 14.14"/>
              <path d="M15.54 8.46a5 5 0 0 1 0 7.07"/>
            </svg>
          </button>
        </div>}
        status={(voiceNotice || !voiceSupported) && <div className={styles.chatScope}>{voiceNotice || t.llm.voiceGemini}</div>}
        textareaProps={{ className: styles.chatInputField, value: input, disabled: !llmProvider,
          'aria-label': t.results.chatPlaceholder, placeholder: t.results.chatPlaceholder, onChange: e => setInput(e.target.value) }}
        privacy={<p className={styles.advisorPrivacy}>{t.review.advisorByokPrivacy} <a href={link('/privacy')}>{t.experience.privacyLink}</a></p>} />
  </>
}
