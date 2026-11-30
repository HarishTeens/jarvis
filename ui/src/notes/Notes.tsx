import { type ClipboardEvent, type KeyboardEvent, useEffect, useLayoutEffect, useRef, useState } from 'react'
import * as rules from './blocks'
import type { Block, Edit, Kind } from './blocks'
import { isNote, list, load, type Note, remove, save } from './store'

const OPEN = 'jarvis.notesOpen'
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

// reading local storage throws when the browser forbids it
function stored(): Note[] {
  try {
    return list(localStorage)
  } catch {
    return []
  }
}

function remembered(notes: Note[]): Note | null {
  try {
    const id = localStorage.getItem(OPEN)
    return notes.find(n => n.id === id) ?? notes[0] ?? null
  } catch {
    return null
  }
}

/** A page of notes: titles, headings, lists, code and text. */
export function Notes() {
  const [notes, setNotes] = useState(stored)
  const [note, setNote] = useState(() => remembered(notes))
  const [unsaved, setUnsaved] = useState(false) // the browser refused the last write
  const current = useRef(note)
  current.current = note

  const show = (next: Note | null) => {
    current.current = next
    setNote(next)
    try {
      if (next) localStorage.setItem(OPEN, next.id)
    } catch {
      // only which note opens next time is lost
    }
  }

  const keep = (edited: Note) => {
    // an edit builds on the version last saved here, also before the screen has caught up
    const open = current.current
    const changed = open?.id === edited.id ? { ...edited, rev: open.rev } : edited
    try {
      const saved = save(localStorage, changed, rules.newId)
      show(saved)
      setNotes(stored())
      setUnsaved(false)
    } catch {
      show(changed) // the text stays on screen
      setUnsaved(true)
    }
  }

  // another window changed the notes: show them as they are now
  useEffect(() => {
    const changed = (event: StorageEvent) => {
      if (!isNote(event.key)) return
      setNotes(stored())
      const open = current.current
      if (open && !unsaved) {
        const now = load(localStorage, open.id)
        if (!now || now.rev !== open.rev) show(now)
      }
    }
    window.addEventListener('storage', changed)
    return () => window.removeEventListener('storage', changed)
  }, [unsaved])

  useEffect(() => {
    if (!unsaved) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [unsaved])

  const leave = () => !unsaved || confirm('The open note is not saved. Leave it and lose the last changes?')
  const add = () => {
    if (!leave()) return
    setUnsaved(false)
    keep({ id: rules.newId(), title: '', blocks: [rules.block()], updated: 0, rev: 0 })
  }

  return (
    <div className="notes">
      <div className="note-list">
        <button onClick={add}>+ New note</button>
        {notes.map(each => (
          <button
            key={each.id}
            className={each.id === note?.id ? 'on' : ''}
            onClick={() => {
              if (each.id === note?.id || !leave()) return
              setUnsaved(false)
              show(load(localStorage, each.id))
            }}
          >
            {each.title || 'Untitled'}
          </button>
        ))}
        <small>Notes are kept in this browser only. Clearing its site data deletes them.</small>
      </div>
      {note ? (
        <Page
          key={note.id}
          note={note}
          unsaved={unsaved}
          onChange={keep}
          onDelete={() => {
            if (!confirm(`Delete "${note.title || 'Untitled'}"? This cannot be undone.`)) return
            remove(localStorage, note.id)
            const rest = stored()
            setNotes(rest)
            setUnsaved(false)
            show(rest[0] ?? null)
          }}
        />
      ) : (
        <p className="empty">Start a note with “New note”.</p>
      )}
    </div>
  )
}

type PageProps = { note: Note; unsaved: boolean; onChange: (note: Note) => void; onDelete: () => void }

function Page({ note, unsaved, onChange, onDelete }: PageProps) {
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

  const apply = (edit: Edit) => {
    cursor.current = { id: edit.focus, caret: edit.caret }
    setFocused(edit.focus)
    onChange({ ...note, blocks: edit.blocks })
  }

  const type = (one: Block, text: string, caret: number) => {
    const next = rules.shortcut(one, text)
    if (next.kind !== one.kind) cursor.current = { id: one.id, caret: Math.max(0, caret - (text.length - next.text.length)) }
    onChange({ ...note, blocks: note.blocks.map(b => (b.id === one.id ? next : b)) })
  }

  const keys = (event: KeyboardEvent<HTMLTextAreaElement>, one: Block, index: number) => {
    if (event.nativeEvent.isComposing) return // Enter ends a composed character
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
      <div className="sheet">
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
          <div key={one.id} className={`block ${one.kind}`}>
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
