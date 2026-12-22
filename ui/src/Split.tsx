import { useRef } from 'react'
import { Chat } from './Chat'
import { type Target, targetAt } from './dragTarget'
import type { Layout } from './layout'
import type { Tab } from './types'
import type { Send } from './useServer'

const BADGE = { idle: '', working: '●', needs_you: '!', failed: '✗' }

type Props = {
  layout: Layout
  tabs: Tab[]
  send: Send
  onFocus: (slot: number, id: string) => void // the pane the operator is in; its session comes forward
  onClose: (slot: number) => void
  onAside: (id: string, target: Target | null, dropped: boolean) => void // a header dragged over a pane
}

/** The chats of several sessions side by side. The pane with the focus is the session in front. */
const SLACK = 6 // pixels the pointer can move in a click

export function Split({ layout, tabs, send, onFocus, onClose, onAside }: Props) {
  const held = useRef<{ id: string; x: number; y: number; moving: boolean } | null>(null)
  const free = tabs.filter(tab => !layout.ids.includes(tab.id))
  return (
    <div className="split">
      {layout.ids.map((id, slot) => {
        const tab = tabs.find(t => t.id === id)
        return (
          <div
            key={`${slot}:${id}`}
            className={`pane ${slot === layout.slot ? 'on' : ''}`}
            data-pane={slot}
            onPointerDownCapture={() => id && slot !== layout.slot && onFocus(slot, id)}
          >
            <header
              title={tab ? 'Drag onto another pane to move it' : ''}
              onPointerDown={event => {
                if (!tab || event.button !== 0 || (event.target as HTMLElement).closest('button')) return
                held.current = { id, x: event.clientX, y: event.clientY, moving: false }
                event.currentTarget.setPointerCapture(event.pointerId)
              }}
              onPointerMove={event => {
                const now = held.current
                if (!now) return
                if (!now.moving && Math.hypot(event.clientX - now.x, event.clientY - now.y) < SLACK) return
                now.moving = true
                onAside(now.id, targetAt(event.clientX, event.clientY), false)
              }}
              onPointerUp={event => {
                const now = held.current
                held.current = null
                if (now?.moving) onAside(now.id, targetAt(event.clientX, event.clientY), true)
              }}
              onPointerCancel={() => {
                const now = held.current
                held.current = null
                if (now?.moving) onAside(now.id, null, false)
              }}
            >
              <span title={tab ? `${tab.title}\n${tab.cwd}` : ''}>{tab ? tab.title : 'No session yet'}</span>
              {tab && <b className={tab.state}>{BADGE[tab.state] || (tab.unread ? '○' : '')}</b>}
              <button aria-label={`Close pane ${slot + 1}`} title="Close this pane" onClick={() => onClose(slot)}>
                ×
              </button>
            </header>
            {tab ? (
              <Chat key={tab.id} tab={tab} send={send} />
            ) : (
              <div className="pane-empty">
                {free.length ? (
                  <>
                    <p>Pick a session for this pane:</p>
                    {free.map(each => (
                      <button key={each.id} onClick={() => onFocus(slot, each.id)}>
                        {each.title}
                      </button>
                    ))}
                  </>
                ) : (
                  <p>Open another session from the list, or start one with +.</p>
                )}
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}
