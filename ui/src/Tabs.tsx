import { useState } from 'react'
import { moved, ordered } from './tabOrder'
import type { Tab } from './types'

const BADGE = { idle: '', working: '●', needs_you: '!', failed: '✗' }
const KEY = 'jarvis.tabOrder'
const DRAG = 'application/x-jarvis-tab' // so that dragged text or files move nothing

function saved(): string[] {
  try {
    const kept: unknown = JSON.parse(localStorage.getItem(KEY) ?? '[]')
    return Array.isArray(kept) ? kept.filter(id => typeof id === 'string') : []
  } catch {
    return []
  }
}

type Drop = { id: string; after: boolean }

type Props = {
  tabs: Tab[]
  active: string | null
  onSelect: (id: string) => void
  onClose: (tab: Tab) => void
}

/** The session tabs. They move by dragging, or with Alt+Shift+Left and Right. */
export function Tabs({ tabs, active, onSelect, onClose }: Props) {
  const [order, setOrder] = useState(saved)
  const [dragged, setDragged] = useState('')
  const [drop, setDrop] = useState<Drop | null>(null)
  const shown = ordered(tabs, order)

  const move = (id: string, target: string, after: boolean) => {
    const next = moved(order, shown.map(t => t.id), id, target, after)
    setOrder(next)
    try {
      localStorage.setItem(KEY, JSON.stringify(next))
    } catch {
      // with no storage the order lasts until the page reloads
    }
  }
  const done = () => {
    setDragged('')
    setDrop(null)
  }
  const side = (event: React.DragEvent) => {
    const box = event.currentTarget.getBoundingClientRect()
    return event.clientX > box.left + box.width / 2
  }

  return (
    <>
      {shown.map((tab, index) => (
        <span
          key={tab.id}
          className={[
            'tab',
            tab.id === active ? 'on' : '',
            tab.state,
            tab.id === dragged ? 'dragged' : '',
            drop?.id === tab.id ? (drop.after ? 'drop-after' : 'drop-before') : '',
          ].join(' ')}
          draggable
          onDragStart={event => {
            event.dataTransfer.setData(DRAG, tab.id)
            event.dataTransfer.effectAllowed = 'move'
            setDragged(tab.id)
          }}
          onDragOver={event => {
            if (!event.dataTransfer.types.includes(DRAG)) return
            event.preventDefault()
            const after = side(event)
            if (drop?.id !== tab.id || drop.after !== after) setDrop({ id: tab.id, after })
          }}
          onDrop={event => {
            const id = event.dataTransfer.getData(DRAG)
            if (!id) return
            event.preventDefault()
            move(id, tab.id, side(event))
            done()
          }}
          onDragEnd={done}
        >
          <button
            onClick={() => onSelect(tab.id)}
            onKeyDown={event => {
              const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key]
              if (!step || !event.altKey || !event.shiftKey) return
              event.preventDefault()
              const neighbour = shown[index + step]
              if (neighbour) move(tab.id, neighbour.id, step > 0)
            }}
            aria-keyshortcuts="Alt+Shift+ArrowLeft Alt+Shift+ArrowRight"
            title={`${tab.title}\n${tab.cwd}\n${tab.model ? `Model: ${tab.model}\n` : ''}Drag to move, or press Alt+Shift+Left or Right`}
          >
            <span>{tab.title}</span> <b>{BADGE[tab.state] || (tab.unread ? '○' : '')}</b>
          </button>
          <button aria-label={`Close ${tab.title}`} onClick={() => onClose(tab)}>
            ×
          </button>
        </span>
      ))}
    </>
  )
}
