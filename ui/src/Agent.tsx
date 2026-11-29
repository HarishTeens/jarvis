import { useEffect, useRef, useState } from 'react'
import type { State } from './state'
import type { Send } from './useServer'

type Props = { agent: State['agent']; send: Send; online: boolean; canvas: boolean; onCanvas: () => void }

/** The top half of the left pane: the voice agent, typed to until voice exists. */
export function Agent({ agent, send, online, canvas, onCanvas }: Props) {
  const [text, setText] = useState('')
  const log = useRef<HTMLDivElement>(null)
  const talked = agent.log.length > 0

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight
  }, [agent])

  return (
    <div className={talked ? 'agent talked' : 'agent'}>
      <div className="face">
        <svg viewBox="0 0 100 120" aria-hidden="true" className={agent.busy ? 'busy' : ''}>
          <circle cx="52" cy="24" r="20" />
          <path d="M10 112 C14 70 28 46 52 46 C76 46 98 80 96 108 Q94 112 88 112 Z" />
        </svg>
        <strong>Voice Agent</strong>
        <small role="status">{agent.busy ? 'Thinking…' : 'Type to it. Voice is not connected yet.'}</small>
        <div className="controls">
          {/* off and disabled until the voice pipeline exists */}
          <button role="switch" aria-checked="false" aria-label="Voice" className="switch" disabled>
            <i /> Off
          </button>
          <button className={canvas ? 'on' : ''} aria-pressed={canvas} onClick={onCanvas}>
            Canvas
          </button>
        </div>
      </div>
      {talked && (
        <div className="said" ref={log} aria-live="polite">
          {agent.log.map(line => (
            <p key={line.id} className={line.who}>{line.text}</p>
          ))}
        </div>
      )}
      <form
        onSubmit={event => {
          event.preventDefault()
          if (!text.trim() || !online) return
          send({ type: 'agent', text })
          setText('')
        }}
      >
        <input value={text} onChange={e => setText(e.target.value)} placeholder="What was I working on yesterday?" />
      </form>
    </div>
  )
}
