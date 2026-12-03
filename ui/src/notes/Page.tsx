import { type ClipboardEvent, type KeyboardEvent, useLayoutEffect, useRef, useState } from 'react'
import * as rules from './blocks'
import type { Block, Edit, Kind } from './blocks'
import type { Note } from './store'
import { useSelection } from './useSelection'

const BUTTONS: [Kind, string][] = [
  ['text', 'Text'],
  ['h1', 'Heading 1'],
  ['h2', 'Heading 2'],
  ['h3', 'Heading 3'],
  ['bullet', '• List'],
  ['number', '1. List'],
  ['code', 'Code'],
]
const HINT: Record<Kind, string> = {
  text: 'Write, or start with #, -, 1. or ```',
  h1: 'Heading 1',
  h2: 'Heading 2',
  h3: 'Heading 3',
  bullet: 'List item',
  number: 'List item',
  code: 'Code. Shift+Enter leaves the block.',
}

type Props = { note: Note; unsaved: boolean; onChange: (note: Note) => void; onDelete: () => void }

/** The editor of one note. */
export function Page({ note, unsaved, onChange, onDelete }: Props) {
  const fields = useRef(new Map<string, HTMLTextAreaElement>())
  const cursor = useRef<{ id: string; caret: number } | null>(null)
  const [focused, setFocused] = useState(note.blocks[0].id)
  const numbers = rules.numbers(note.blocks)

  // for browsers that do not size a text field to its content by themselves
  useLayoutEffect(() => {
    if (CSS.supports('field-sizing', 'content')) return
    for (const field of fields.current.values()) {
      field.style.height = 'auto'
      field.style.height = `${field.scrollHeight}px`
    }
  })

  useLayoutEffect(() => {
    const wanted = cursor.current
    const field = wanted && fields.current.get(wanted.id)
    if (!wanted || !field) return
    cursor.current = null
    field.focus()
    field.setSelectionRange(wanted.caret, wanted.caret)
  })

  const select = useSelection({
    blocks: note.blocks,
    change: blocks => onChange({ ...note, blocks }),
    focus: (id, caret) => {
      cursor.current = { id, caret }
      setFocused(id)
    },
  })

  const apply = (edit: Edit) => {
    cursor.current = { id: edit.focus, caret: edit.caret }
    setFocused(edit.focus)
    onChange({ ...note, blocks: edit.blocks })
  }

  const type = (one: Block, text: string, caret: number) => {
    select.typed()
    const next = rules.shortcut(one, text)
    if (next.kind !== one.kind) cursor.current = { id: one.id, caret: Math.max(0, caret - (text.length - next.text.length)) }
    onChange({ ...note, blocks: note.blocks.map(b => (b.id === one.id ? next : b)) })
  }

  const keys = (event: KeyboardEvent<HTMLTextAreaElement>, one: Block, index: number) => {
    if (event.nativeEvent.isComposing) return // Enter ends a composed character
    if (select.fromField(event, index)) return
    const field = event.currentTarget
    const { selectionStart: start, selectionEnd: end, value } = field
    const code = one.kind === 'code'
    if (event.key === 'Enter') {
      if (code && (event.shiftKey || event.metaKey || event.ctrlKey)) {
        event.preventDefault()
        apply(rules.after(note.blocks, one.id))
      } else if (!code && !event.shiftKey) {
        event.preventDefault()
        apply(rules.enter(note.blocks, one.id, start, end))
      }
    } else if (event.key === 'Backspace' && start === 0 && end === 0) {
      const edit = rules.backspace(note.blocks, one.id)
      if (edit) {
        event.preventDefault()
        apply(edit)
      }
    } else if (event.key === 'Tab' && code && !event.shiftKey) {
      event.preventDefault()
      field.setRangeText('  ', start, end, 'end')
      type(one, field.value, start + 2)
      cursor.current = { id: one.id, caret: start + 2 }
    } else if (event.key === 'ArrowUp' && end === 0 && index > 0) {
      event.preventDefault()
      const above = fields.current.get(note.blocks[index - 1].id)
      above?.focus()
      above?.setSelectionRange(above.value.length, above.value.length)
    } else if (event.key === 'ArrowDown' && start === value.length && index < note.blocks.length - 1) {
      event.preventDefault()
      const below = fields.current.get(note.blocks[index + 1].id)
      below?.focus()
      below?.setSelectionRange(0, 0)
    }
  }

  const pasted = (event: ClipboardEvent<HTMLTextAreaElement>, one: Block) => {
    const text = event.clipboardData.getData('text/plain')
    if (one.kind === 'code' || !text.includes('\n')) return // the browser pastes it
    event.preventDefault()
    const field = event.currentTarget
    apply(rules.paste(note.blocks, one.id, field.selectionStart, field.selectionEnd, text))
  }

  return (
    <div className="page">
      <div className="page-tools">
        {BUTTONS.map(([kind, label]) => (
          <button
            key={kind}
            className={note.blocks.find(b => b.id === focused)?.kind === kind ? 'on' : ''}
            onMouseDown={event => event.preventDefault()} // the cursor stays in its block
            onClick={() => {
              if (select.turn(kind)) return
              const target = note.blocks.some(b => b.id === focused) ? focused : note.blocks[0].id
              const caret = fields.current.get(target)?.selectionStart
              const edit = rules.turn(note.blocks, target, kind)
              apply({ ...edit, caret: caret ?? edit.caret })
            }}
          >
            {label}
          </button>
        ))}
        <span className={unsaved ? 'failure' : 'saved'} role="status">
          {unsaved ? 'Not saved: the browser could not store it. Copy your text.' : 'Saved'}
        </span>
        <button onClick={onDelete}>Delete note</button>
      </div>
      <div className="sheet" ref={select.sheet} tabIndex={-1} {...select.handlers}>
        <input
          className="page-title"
          aria-label="Title"
          placeholder="Untitled"
          value={note.title}
          onChange={event => onChange({ ...note, title: event.target.value })}
          onKeyDown={event => {
            if (event.key !== 'Enter' || event.nativeEvent.isComposing) return
            event.preventDefault()
            fields.current.get(note.blocks[0].id)?.focus()
          }}
        />
        {note.blocks.map((one, index) => (
          <div
            key={one.id}
            data-block={one.id}
            className={`block ${one.kind}${select.selected.has(one.id) ? ' selected' : ''}`}
            onMouseDown={event => select.down(event, one.id, focused)}
          >
            {one.kind === 'bullet' && <span className="mark">•</span>}
            {one.kind === 'number' && <span className="mark">{numbers[index]}.</span>}
            <textarea
              ref={field => {
                if (field) fields.current.set(one.id, field)
                else fields.current.delete(one.id)
              }}
              aria-label={`${one.kind} block`}
              rows={Math.max(1, one.text.split('\n').length)}
              value={one.text}
              placeholder={note.blocks.length === 1 || one.id === focused ? HINT[one.kind] : ''}
              spellCheck={one.kind !== 'code'}
              onFocus={() => setFocused(one.id)}
              onChange={event => type(one, event.target.value, event.target.selectionStart)}
              onKeyDown={event => keys(event, one, index)}
              onPaste={event => pasted(event, one)}
            />
          </div>
        ))}
      </div>
    </div>
  )
}
