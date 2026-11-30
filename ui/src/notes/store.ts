// The notes are kept in this browser, in local storage, one entry for each note. They stay
// when Jarvis or the browser restarts. Every change is written at once.

import { type Block, tidy } from './blocks'

const PREFIX = 'jarvis.note.'

/** The session a note belongs to, with its title for when the session is not in sight.
 * A note with none is a general note. */
export type Session = { id: string; title: string }
export type Note = { id: string; title: string; blocks: Block[]; updated: number; rev: number; session?: Session }

function sessionOf(held: unknown): { session?: Session } {
  const one = held as Partial<Session> | null | undefined
  return typeof one?.id === 'string' && one.id ? { session: { id: one.id, title: String(one.title ?? '') } } : {}
}

/** What of the browser's local storage the notes need. */
export type Area = Pick<Storage, 'getItem' | 'setItem' | 'removeItem' | 'key' | 'length'>

/** The note of an entry; null when there is none or it cannot be read. */
export function load(area: Area, id: string): Note | null {
  try {
    const held = JSON.parse(area.getItem(PREFIX + id) ?? 'null')
    if (!held || typeof held.title !== 'string' || !Array.isArray(held.blocks)) return null
    return { id, title: held.title, blocks: tidy(held.blocks), updated: Number(held.updated) || 0, rev: Number(held.rev) || 0, ...sessionOf(held.session) }
  } catch {
    return null
  }
}

/** All notes, the latest changed first. An entry that cannot be read is left as it is. */
export function list(area: Area): Note[] {
  const found: Note[] = []
  for (let i = 0; i < area.length; i++) {
    const key = area.key(i)
    const note = key?.startsWith(PREFIX) ? load(area, key.slice(PREFIX.length)) : null
    if (note) found.push(note)
  }
  return found.sort((a, b) => b.updated - a.updated)
}

/** Writes a note over the version it was made from, and gives it as saved. When another
 * window changed or deleted that version, nothing is overwritten: the text is saved as a
 * copy. Throws when the browser cannot store it. */
export function save(area: Area, note: Note, newId: () => string, now = Date.now()): Note {
  const stored = load(area, note.id)
  const unread = !stored && area.getItem(PREFIX + note.id) !== null
  const clash = unread || (stored ? stored.rev !== note.rev : note.rev > 0)
  const saved: Note = clash
    ? { ...note, id: newId(), title: `${note.title || 'Untitled'} (copy)`, rev: 1, updated: now }
    : { ...note, rev: note.rev + 1, updated: now }
  const { id, ...entry } = saved
  area.setItem(PREFIX + id, JSON.stringify(entry))
  return saved
}

export function remove(area: Area, id: string): void {
  area.removeItem(PREFIX + id)
}

/** True for a storage key that holds a note. */
export function isNote(key: string | null): boolean {
  return key === null || key.startsWith(PREFIX)
}
