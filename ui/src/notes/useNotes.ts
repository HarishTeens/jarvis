import { useSyncExternalStore } from 'react'
import { newId } from './blocks'
import { createShelf } from './shelf'
import type { Note, Session } from './store'

// reading `localStorage` itself throws when the browser forbids it
const shelf = createShelf(() => localStorage, newId)

window.addEventListener('storage', event => shelf.changed(event.key))
window.addEventListener('beforeunload', event => {
  if (shelf.snapshot().unsaved.size) event.preventDefault() // text would be lost
})

export function useNotes() {
  return useSyncExternalStore(shelf.subscribe, shelf.snapshot)
}

export const keep = (note: Note) => shelf.keep(note)

/** A new empty note: for a session, or a general one. */
export const create = (session?: Session) =>
  keep({ id: newId(), title: '', blocks: [{ id: newId(), kind: 'text', text: '' }], updated: 0, rev: 0, session })

/** Deletes a note after the operator agrees. True when it is gone. */
export function discard(note: Note): boolean {
  if (!confirm(`Delete "${note.title || 'Untitled'}"? This cannot be undone.`)) return false
  shelf.remove(note.id)
  return true
}
