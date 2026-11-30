import { useEffect, useRef, useState } from 'react'

type Props = {
  start: string | Promise<string> // a promise while the whole text of a cut cell loads
  label: string
  onDone: (value: string | null, move: [number, number]) => void // null: no change
  onSave: () => void
  onProblem: (message: string) => void
}

/** The field over a cell while it is edited. Enter and Tab keep the text and move on,
 * Alt+Enter breaks the line, Escape drops the change. Leaving the field keeps the text,
 * also when the whole sheet goes from the screen. */
export function CellEditor({ start, label, onDone, onSave, onProblem }: Props) {
  const [text, setText] = useState(typeof start === 'string' ? start : null)
  const field = useRef<HTMLTextAreaElement>(null)
  const latest = useRef<string | null>(text)
  latest.current = text
  const over = useRef(false)
  const done = useRef(onDone)
  done.current = onDone
  const loaded = useRef<string | null>(null) // the whole text of a cut cell, as it came

  const finish = (wanted: string | null, move: [number, number] = [0, 0]) => {
    // while the text loads there is nothing to keep
    const value = latest.current === null ? null : wanted
    if (over.current) return
    over.current = true
    done.current(value !== null && value === loaded.current ? null : value, move)
  }

  useEffect(() => {
    if (typeof start === 'string') return
    let gone = false
    start.then(
      value => {
        if (gone) return
        loaded.current = value
        setText(value)
      },
      error => {
        if (gone) return
        onProblem(String(error.message ?? error))
        finish(null)
      },
    )
    return () => {
      gone = true
    }
    // the text is asked for once
  }, [])
  const ready = text !== null
  useEffect(() => {
    const box = field.current!
    box.focus({ preventScroll: true })
    box.setSelectionRange(box.value.length, box.value.length)
  }, [ready])
  useEffect(() => {
    over.current = false
    return () => {
      // taken from the screen while open: what was typed is kept
      const value = latest.current
      queueMicrotask(() => {
        if (!field.current?.isConnected) finish(value)
      })
    }
  }, [])

  return (
    <textarea
      ref={field}
      className="gsheet-editor"
      aria-label={label}
      readOnly={!ready}
      value={text ?? 'Loading…'}
      rows={(text ?? '').split('\n').length}
      onChange={event => setText(event.target.value)}
      onPointerDown={event => event.stopPropagation()}
      onDoubleClick={event => event.stopPropagation()}
      onBlur={() => finish(text)}
      onKeyDown={event => {
        event.stopPropagation()
        if (event.nativeEvent.isComposing) return
        if (event.key === 'Escape') {
          event.preventDefault()
          finish(null)
        } else if (event.key === 'Enter' && event.altKey) {
          event.preventDefault()
          const box = event.currentTarget
          box.setRangeText('\n', box.selectionStart, box.selectionEnd, 'end')
          setText(box.value)
        } else if (event.key === 'Enter') {
          event.preventDefault()
          finish(text, [event.shiftKey ? -1 : 1, 0])
        } else if (event.key === 'Tab') {
          event.preventDefault()
          finish(text, [0, event.shiftKey ? -1 : 1])
        } else if (event.key.toLowerCase() === 's' && (event.metaKey || event.ctrlKey)) {
          event.preventDefault()
          finish(text)
          onSave()
        }
      }}
    />
  )
}
