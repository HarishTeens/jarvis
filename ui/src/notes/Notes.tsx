import { useState } from 'react'
import { TodoList } from '../todos/TodoList'
import { useTodos } from '../todos/useTodos'
import { Page } from './Page'
import { groups, preview } from './summary'
import { create, discard, keep, useNotes } from './useNotes'

type Props = { titles: ReadonlyMap<string, string> }

const when = (at: number) => new Date(at).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })

/** All notes at once: the general ones, then those of each session. One opens to edit. */
export function Notes({ titles }: Props) {
  const { notes, unsaved } = useNotes()
  // sessions with something left to do, so a to-do is in reach when its tab is closed
  const { todos } = useTodos()
  const [listed, setListed] = useState<string[]>([])
  const waiting = [...new Set(todos.filter(t => !t.done).map(t => t.session.id))].filter(id => !listed.includes(id))
  if (waiting.length) setListed([...listed, ...waiting]) // a list stays while its last item is ticked
  const lists = listed.flatMap(id => todos.find(t => t.session.id === id)?.session ?? [])
  const [openId, setOpenId] = useState('')
  const open = notes.find(n => n.id === openId)

  if (open) {
    const place = open.session ? titles.get(open.session.id) || open.session.title || 'A session' : 'General'
    return (
      <div className="notes">
        <div className="note-head">
          <button onClick={() => setOpenId('')}>← All notes</button>
          <small>{open.session ? `Session: ${place}` : 'General note'}</small>
        </div>
        <Page
          key={open.id}
          note={open}
          unsaved={unsaved.has(open.id)}
          onChange={note => setOpenId(keep(note).id)}
          onDelete={() => discard(open) && setOpenId('')}
        />
      </div>
    )
  }
  return (
    <div className="notes">
      <div className="note-head">
        <button onClick={() => setOpenId(create().id)}>+ New general note</button>
        <small>
          {notes.length} {notes.length === 1 ? 'note' : 'notes'}. Kept in this browser only: clearing its site data
          deletes them.
        </small>
      </div>
      <div className="all-notes">
        {lists.map(session => (
          <section key={session.id} aria-label={`To-dos: ${titles.get(session.id) || session.title}`}>
            <h2>To-dos: {titles.get(session.id) || session.title}</h2>
            <TodoList session={session} />
          </section>
        ))}
        {groups(notes, titles).map(group => (
          <section key={group.id} aria-label={group.label}>
            <h2>{group.label}</h2>
            {group.notes.length === 0 && <p className="note">No general notes yet.</p>}
            {group.notes.map(note => (
              <button key={note.id} className="note-row" onClick={() => setOpenId(note.id)}>
                <strong>{note.title || 'Untitled'}</strong>
                <span>{preview(note)}</span>
                <small>{unsaved.has(note.id) ? 'Not saved' : when(note.updated)}</small>
              </button>
            ))}
          </section>
        ))}
      </div>
    </div>
  )
}
