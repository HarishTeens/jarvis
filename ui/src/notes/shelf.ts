// The notes as the screen shows them, one copy for every place that shows notes. It has
// what is stored, with the text the browser refused to store laid over it, so that no view
// loses that text or shows an older one.

import { type Area, isNote, list, type Note, remove, save } from './store'

export type Shelf = { notes: Note[]; unsaved: ReadonlySet<string> }

export function createShelf(area: () => Area, newId: () => string) {
  const drafts = new Map<string, Note>() // not stored yet
  const listeners = new Set<() => void>()

  const read = (): Shelf => {
    let stored: Note[] = []
    try {
      stored = list(area())
    } catch {
      // the browser forbids storage: only the drafts show
    }
    const notes = [...drafts.values(), ...stored.filter(n => !drafts.has(n.id))]
    return { notes: notes.sort((a, b) => b.updated - a.updated), unsaved: new Set(drafts.keys()) }
  }
  let shelf: Shelf | null = null
  const reload = () => {
    shelf = read()
    listeners.forEach(tell => tell())
  }

  return {
    snapshot: (): Shelf => (shelf ??= read()),
    subscribe(tell: () => void) {
      listeners.add(tell)
      return () => void listeners.delete(tell)
    },
    /** Another window changed the entry `key`; null: all of them. */
    changed(key: string | null) {
      if (isNote(key)) reload()
    },
    /** Stores an edited note and gives it as it now is. Its id differs when it had to be
     * saved as a copy. */
    keep(edited: Note): Note {
      // an edit builds on the version the screen has, also before it has caught up
      const shown = (shelf ??= read()).notes.find(n => n.id === edited.id)
      const note = shown ? { ...edited, rev: shown.rev } : edited
      let kept: Note
      try {
        kept = save(area(), note, newId)
        drafts.delete(note.id)
      } catch {
        kept = { ...note, updated: Date.now() }
        drafts.set(note.id, kept)
      }
      reload()
      return kept
    },
    remove(id: string) {
      try {
        remove(area(), id)
      } catch {
        // a draft that was never stored
      }
      drafts.delete(id)
      reload()
    },
  }
}
