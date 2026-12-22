import { useRef, useState } from 'react'
import { moved, ordered } from './tabOrder'
import type { Target } from './dragTarget'
import { targetAt } from './dragTarget'
import type { Tab } from './types'

const BADGE = { idle: '', working: '●', needs_you: '!', failed: '✗' }
const KEY = 'jarvis.tabOrder'
const SLACK = 6 // pixels the pointer can move in a click
const EDGE = 40 // this near an end of the bar, a drag scrolls it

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
  onSelect: (id: string, beside: boolean) => void // beside: Shift was held
  inView?: string[] // sessions shown in the split
  onAside?: (id: string, target: Target | null, dropped: boolean) => void // dragged below the bar, over a chat
  onClose: (tab: Tab) => void
}

/** The session tabs. They move by dragging, or with Alt+Shift+Left and Right. */
export function Tabs({ tabs, active, onSelect, inView = [], onAside, onClose }: Props) {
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
  // Dragging follows the pointer. The drag and drop of browsers does not work in all of them.
  const press = useRef<{ id: string; x: number; moving: boolean } | null>(null)
  const swallow = useRef(false) // the click that ends a drag selects nothing

  const done = () => {
    if (press.current?.moving) onAside?.(press.current.id, null, false)
    press.current = null
    setDragged('')
    setDrop(null)
  }
  /** Where a tab dropped at `x` goes: beside the tab there, or the one at that end. */
  const place = (bar: Element, x: number): Drop | null => {
    const all = Array.from(bar.querySelectorAll<HTMLElement>('.tab'))
    const under = all.find(one => x < one.getBoundingClientRect().right) ?? all.at(-1)
    if (!under?.dataset.id) return null
    const box = under.getBoundingClientRect()
    return { id: under.dataset.id, after: x > box.left + box.width / 2 }
  }
  const follow = (event: React.PointerEvent<HTMLElement>) => {
    const held = press.current
    if (!held) return
    if (!held.moving && Math.abs(event.clientX - held.x) < SLACK) return
    held.moving = true
    setDragged(held.id)
    const bar = event.currentTarget.closest('nav')
    if (!bar) return
    const box = bar.getBoundingClientRect()
    if (event.clientY > box.bottom && onAside) {
      setDrop(null) // below the bar the tab is meant for a chat, not for another place in the bar
      onAside(held.id, targetAt(event.clientX, event.clientY), false)
      return
    }
    onAside?.(held.id, null, false)
    if (event.clientX < box.left + EDGE) bar.scrollLeft -= 16
    if (event.clientX > box.right - EDGE) bar.scrollLeft += 16
    setDrop(place(bar, event.clientX))
  }
  const release = (event: React.PointerEvent<HTMLElement>) => {
    const held = press.current
    const bar = event.currentTarget.closest('nav')
    if (held?.moving && bar) {
      swallow.current = true
      if (event.clientY > bar.getBoundingClientRect().bottom && onAside) {
        onAside(held.id, targetAt(event.clientX, event.clientY), true)
      } else {
        onAside?.(held.id, null, false)
        const to = place(bar, event.clientX)
        if (to) move(held.id, to.id, to.after)
      }
    }
    done()
  }

  return (
    <>
      {shown.map((tab, index) => (
        <span
          key={tab.id}
          className={[
            'tab',
            tab.id === active ? 'on' : '',
            tab.id !== active && inView.includes(tab.id) ? 'in-view' : '',
            tab.state,
            tab.id === dragged ? 'dragged' : '',
            drop?.id === tab.id ? (drop.after ? 'drop-after' : 'drop-before') : '',
          ].join(' ')}
          data-id={tab.id}
        >
          <button
            onClick={event => {
              // a key press gives a click with no count, and always selects
              if (!swallow.current || event.detail === 0) onSelect(tab.id, event.shiftKey)
              swallow.current = false
            }}
            onPointerDown={event => {
              swallow.current = false
              if (event.button !== 0) return
              press.current = { id: tab.id, x: event.clientX, moving: false }
              event.currentTarget.setPointerCapture(event.pointerId)
            }}
            onPointerMove={follow}
            onPointerUp={release}
            onPointerCancel={done}
            onKeyDown={event => {
              if (event.key === 'Escape' && press.current) {
                swallow.current = true
                done()
                return
              }
              const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key]
              if (!step || !event.altKey || !event.shiftKey) return
              event.preventDefault()
              const neighbour = shown[index + step]
              if (neighbour) move(tab.id, neighbour.id, step > 0)
            }}
            aria-keyshortcuts="Alt+Shift+ArrowLeft Alt+Shift+ArrowRight"
            title={`${tab.title}\n${tab.cwd}\n${tab.model ? `Model: ${tab.model}\n` : ''}Drag to move, or press Alt+Shift+Left or Right\nShift+click: open it beside the others`}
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
