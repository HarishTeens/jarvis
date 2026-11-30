import { type KeyboardEvent, useState } from 'react'
import type { Session } from '../notes/store'
import { Linked } from './Linked'
import { hasLink } from './links'
import type { Todo } from './store'
import { field, overdue, quick, when } from './times'
import { askToNotify, shelf, useNow, useTodos } from './useTodos'

// for browsers that do not size a text field to its content by themselves
const grow = (field: HTMLTextAreaElement | null) => {
  if (!field || CSS.supports('field-sizing', 'content')) return
  field.style.height = 'auto'
  field.style.height = `${field.scrollHeight}px`
}

/** Enter alone ends a to-do; with Shift it breaks the line, as a browser does by itself. */
const ends = (event: KeyboardEvent) => {
  // an Enter that ends a composed character is part of typing
  if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return false
  event.preventDefault()
  return true
}

/** The to-dos of one session, as a list of reminders. */
export function TodoList({ session }: { session: Session }) {
  const { todos, unsaved } = useTodos()
  const now = useNow()
  const [text, setText] = useState('')
  const [timing, setTiming] = useState('') // the to-do whose reminder is being set
  const [showDone, setShowDone] = useState(false)
  const [editing, setEditing] = useState('') // the to-do whose text is being written
  const mine = todos.filter(t => t.session.id === session.id)
  const open = mine.filter(t => !t.done)
  const done = mine.filter(t => t.done).sort((a, b) => b.done! - a.done!)

  const row = (todo: Todo) => (
    <li key={todo.id} className={todo.done ? 'todo done' : 'todo'}>
      <input
        type="checkbox"
        checked={Boolean(todo.done)}
        aria-label={`Done: ${todo.text || 'empty to-do'}`}
        onChange={event => shelf.update(todo.id, { done: event.target.checked ? Date.now() : undefined })}
      />
      <div className="todo-body">
        {editing !== todo.id && hasLink(todo.text) ? (
          // a text field cannot hold a link: until it is edited, the text is shown instead
          <div
            className="todo-text todo-linked"
            tabIndex={0}
            title="Click the text to edit it, or a link to open it"
            onFocus={event => event.target === event.currentTarget && setEditing(todo.id)}
            onClick={() => {
              if (!String(getSelection())) setEditing(todo.id) // text being copied stays
            }}
          >
            <Linked text={todo.text} />
          </div>
        ) : (
        <textarea
          ref={field => {
            grow(field)
            if (field && editing === todo.id && document.activeElement !== field) {
              field.focus()
              field.setSelectionRange(field.value.length, field.value.length)
            }
          }}
          rows={todo.text.split('\n').length}
          className="todo-text"
          aria-label="To-do"
          value={todo.text}
          onFocus={event => {
            if (editing === todo.id) return
            setEditing(todo.id) // it stays a field while a link is typed
            const end = event.target.value.length
            if (event.target.selectionStart === end) event.target.setSelectionRange(end, end)
          }}
          onChange={event => shelf.update(todo.id, { text: event.target.value })}
          onBlur={() => {
            setEditing(now => (now === todo.id ? '' : now))
            if (!todo.text.trim()) shelf.remove(todo.id) // an emptied line goes
          }}
          onKeyDown={event => {
            if (ends(event)) event.currentTarget.blur()
          }}
        />
        )}
        {todo.due !== undefined && (
          <small className={overdue(todo, now) ? 'due late' : 'due'}>⏰ {when(todo.due, now)}</small>
        )}
        {timing === todo.id && <Reminder todo={todo} onDone={() => setTiming('')} />}
      </div>
      <button
        className="todo-tool"
        aria-label={`Reminder for ${todo.text}`}
        aria-expanded={timing === todo.id}
        title="Reminder"
        onClick={() => setTiming(timing === todo.id ? '' : todo.id)}
      >
        ⏰
      </button>
      <button className="todo-tool" aria-label={`Delete ${todo.text}`} title="Delete" onClick={() => shelf.remove(todo.id)}>
        ×
      </button>
    </li>
  )

  return (
    <div className="todos">
      {unsaved && (
        <p className="failure" role="status">Not saved: the browser could not store it. Copy your text.</p>
      )}
      <ul>{open.map(row)}</ul>
      <form
        className="todo-new"
        onSubmit={event => {
          event.preventDefault()
          if (!text.trim()) return
          shelf.add(session, text.trim())
          setText('')
        }}
      >
        <span aria-hidden="true">+</span>
        <textarea
          ref={grow}
          rows={text.split('\n').length}
          aria-label="New to-do"
          placeholder="New to-do, then Enter"
          title="Enter adds it. Shift+Enter breaks the line."
          value={text}
          onChange={e => setText(e.target.value)}
          onKeyDown={event => {
            if (ends(event)) event.currentTarget.form?.requestSubmit()
          }}
        />
      </form>
      {done.length > 0 && (
        <div className="todo-completed">
          <button aria-expanded={showDone} onClick={() => setShowDone(!showDone)}>
            {showDone ? '▾' : '▸'} Completed ({done.length})
          </button>
          {showDone && (
            <button
              onClick={() => {
                if (confirm(`Delete ${done.length} completed?`)) done.forEach(t => shelf.remove(t.id))
              }}
            >
              Clear
            </button>
          )}
          {showDone && <ul>{done.map(row)}</ul>}
        </div>
      )}
    </div>
  )
}

function Reminder({ todo, onDone }: { todo: Todo; onDone: () => void }) {
  const now = useNow()
  // the field is only read on Set: a half typed date must not ring
  const [typed, setTyped] = useState(() => field(todo.due ?? Date.now() + 3_600_000))
  const at = new Date(typed).getTime()
  const set = (due: number | undefined) => {
    if (due !== undefined) askToNotify()
    shelf.update(todo.id, { due, told: undefined, seen: undefined })
    onDone()
  }
  return (
    <div className="reminder">
      {quick(now).map(([label, due]) => (
        <button key={label} onClick={() => set(due)}>{label}</button>
      ))}
      <input type="datetime-local" aria-label="Remind at" value={typed} onChange={e => setTyped(e.target.value)} />
      <button disabled={!(at > now)} onClick={() => set(at)}>Set</button>
      {todo.due !== undefined && <button onClick={() => set(undefined)}>Remove reminder</button>}
      {at <= now && <small>That time has passed.</small>}
    </div>
  )
}
