// What the list of all notes shows.

import type { Note } from './store'

const PREVIEW_CHARS = 160

/** The first words of a note, on one line. */
export function preview(note: Note): string {
  const text = note.blocks.map(b => b.text.trim()).filter(Boolean).join(' · ').replace(/\s+/g, ' ')
  return text.length > PREVIEW_CHARS ? `${text.slice(0, PREVIEW_CHARS)}…` : text
}

export type Group = { id: string; label: string; notes: Note[] } // id '': general notes

/** The general notes, then the notes of each session, the latest changed first. `titles`
 * has the present names of sessions; any other keeps the name stored with its note. */
export function groups(notes: Note[], titles: ReadonlyMap<string, string>): Group[] {
  const found = new Map<string, Group>([['', { id: '', label: 'General', notes: [] }]])
  for (const note of [...notes].sort((a, b) => b.updated - a.updated)) {
    const id = note.session?.id ?? ''
    const group = found.get(id) ?? { id, label: titles.get(id) || note.session?.title || 'A session', notes: [] }
    group.notes.push(note)
    found.set(id, group)
  }
  return [...found.values()]
}
