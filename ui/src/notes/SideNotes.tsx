import { useState } from 'react'
import { Page } from './Page'
import type { Session } from './store'
import { create, discard, keep, useNotes } from './useNotes'

type Props = { session: Session; open: boolean; onToggle: (open: boolean) => void }

/** The notes of one session, beside its chat. A narrow strip until it is opened. */
export function SideNotes({ session, open, onToggle }: Props) {
  const { notes, unsaved } = useNotes()
  const [chosen, setChosen] = useState<Record<string, string>>({}) // session id: note id
  const mine = notes.filter(n => n.session?.id === session.id)
  const note = mine.find(n => n.id === chosen[session.id]) ?? mine[0]
  const choose = (id: string) => setChosen(each => ({ ...each, [session.id]: id }))
  // in the order they were made, so that the one being written does not jump
  const [order, setOrder] = useState<string[]>([])
  const fresh = mine.map(n => n.id).filter(id => !order.includes(id))
  if (fresh.length) setOrder([...order, ...fresh])
  const listed = [...mine].sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id))

  if (!open) {
    return (
      <button className="side-strip" aria-expanded={false} onClick={() => onToggle(true)}>
        ‹ Notes{mine.length ? ` (${mine.length})` : ''}
      </button>
    )
  }
  return (
    <div className="side-notes">
      <div className="side-head">
        <strong title={session.title}>Notes: {session.title}</strong>
        <button aria-expanded onClick={() => onToggle(false)}>Hide ›</button>
      </div>
      <div className="side-list">
        {listed.map(each => (
          <button key={each.id} className={each.id === note?.id ? 'on' : ''} onClick={() => choose(each.id)}>
            {each.title || 'Untitled'}
          </button>
        ))}
        <button onClick={() => choose(create(session).id)}>+ New</button>
      </div>
      {note ? (
        <Page
          key={note.id}
          note={note}
          unsaved={unsaved.has(note.id)}
          onChange={edited => choose(keep({ ...edited, session }).id)}
          onDelete={() => void discard(note)}
        />
      ) : (
        <p className="empty">No notes for this session yet.</p>
      )}
    </div>
  )
}
