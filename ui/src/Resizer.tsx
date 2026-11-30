import { useEffect, useRef, useState } from 'react'

const STEP = 16 // pixels for one press of an arrow key

export type Bounds = { initial: number; min: number; max: () => number } // max depends on the window

const clamp = (width: number, { min, max }: Bounds) => Math.round(Math.min(Math.max(width, min), Math.max(min, max())))

/** The width of a pane, kept in this browser. What is shown always leaves room for the
 * rest of the window; the width the operator chose comes back when the window grows. */
export function useWidth(key: string, bounds: Bounds) {
  const [chosen, setChosen] = useState(() => {
    try {
      return Number(localStorage.getItem(key)) || bounds.initial
    } catch {
      return bounds.initial
    }
  })
  const [, setWindow] = useState(0)
  useEffect(() => {
    const resized = () => setWindow(window.innerWidth)
    window.addEventListener('resize', resized)
    return () => window.removeEventListener('resize', resized)
  }, [])
  const choose = (width: number) => {
    const next = clamp(width, bounds)
    setChosen(next)
    try {
      localStorage.setItem(key, String(next))
    } catch {
      // the width lasts until the page reloads
    }
  }
  return { width: clamp(chosen, bounds), choose, reset: () => choose(bounds.initial), bounds }
}

type Props = {
  label: string
  pane: 'left' | 'right' // the side of the handle that the pane is on
  size: ReturnType<typeof useWidth>
}

/** The line between two panes. It is dragged, or moved with the arrow keys; a double
 * click gives the pane its first width again. */
export function Resizer({ label, pane, size }: Props) {
  const start = useRef<{ x: number; width: number } | null>(null)
  const [dragged, setDragged] = useState(false)
  const toward = pane === 'left' ? 1 : -1 // a move to the right widens the left pane
  const end = () => {
    start.current = null
    setDragged(false)
  }
  return (
    <div
      className={dragged ? 'resizer dragged' : 'resizer'}
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      aria-valuenow={size.width}
      aria-valuemin={size.bounds.min}
      aria-valuemax={Math.round(size.bounds.max())}
      tabIndex={0}
      title={`${label}: drag, or use the arrow keys. Double-click to reset.`}
      onPointerDown={event => {
        if (event.button !== 0) return
        event.preventDefault() // no text is selected by the drag
        event.currentTarget.setPointerCapture(event.pointerId)
        // from the width on screen: with little room the pane is narrower than was chosen
        const handle = event.currentTarget
        const beside = pane === 'left' ? handle.previousElementSibling : handle.nextElementSibling
        start.current = { x: event.clientX, width: beside?.getBoundingClientRect().width ?? size.width }
        setDragged(true)
      }}
      onPointerMove={event => {
        if (start.current) size.choose(start.current.width + toward * (event.clientX - start.current.x))
      }}
      onPointerUp={end}
      onPointerCancel={end}
      onDoubleClick={size.reset}
      onKeyDown={event => {
        const step = { ArrowLeft: -STEP, ArrowRight: STEP }[event.key]
        if (!step) return
        event.preventDefault()
        size.choose(size.width + toward * step)
      }}
    />
  )
}
