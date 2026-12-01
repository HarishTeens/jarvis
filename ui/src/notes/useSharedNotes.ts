import { useEffect } from 'react'
import { shared } from './markdown'
import { useNotes } from './useNotes'

const SETTLE_MS = 300 // while the operator types, one send after a pause is enough

/** Keeps the server's copy of the notes as they are here. It is held in memory there, for
 * as long as this page is connected. */
export function useSharedNotes(online: boolean, titles: ReadonlyMap<string, string>, send: (command: Record<string, unknown>) => void) {
  const { notes } = useNotes()
  const names = JSON.stringify([...titles])
  useEffect(() => {
    if (!online) return
    const timer = setTimeout(() => send({ type: 'notes_sync', notes: shared(notes, new Map(JSON.parse(names))) }), SETTLE_MS)
    return () => clearTimeout(timer)
  }, [online, notes, names, send])
}
