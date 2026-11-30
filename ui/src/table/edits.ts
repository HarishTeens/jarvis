// The operator's changes to the tables, until they are saved into their files. They are
// kept outside the screen, so another view or another item loses none of them.

export type Changes = Record<string, string> // "row:column" of the file: the new text

export type Draft = {
  digest: string // of the file the changes were made on; a save needs it to be the same
  cells: Changes
  past: Changes[]
  future: Changes[]
  saving: boolean
  saved: boolean // the last save went through, and nothing changed since
  error: string
}

export const EMPTY: Draft = { digest: '', cells: {}, past: [], future: [], saving: false, saved: false, error: '' }
const UNDO = 200
const WAIT_MS = 30_000

export const cellKey = (row: number, column: number) => `${row}:${column}`
export const count = (draft: Draft) => Object.keys(draft.cells).length

type Send = (command: Record<string, unknown>) => void
type Answer = { type: string; id: string; request: string; value?: string; error?: string }

export function createEdits(newId: () => string, wait = WAIT_MS) {
  const drafts = new Map<string, Draft>() // by scratchpad item
  const listeners = new Set<() => void>()
  const waiting = new Map<string, (answer: Answer) => void>()
  let send: Send = () => {}

  const get = (item: string) => drafts.get(item) ?? EMPTY
  const put = (item: string, draft: Draft) => {
    drafts.set(item, draft)
    listeners.forEach(tell => tell())
  }

  /** A request to the server, and its answer; an error answer when none comes. */
  const ask = (command: Record<string, unknown>) =>
    new Promise<Answer>(resolve => {
      const request = newId()
      const timer = setTimeout(() => {
        waiting.delete(request)
        resolve({ type: 'table_error', id: '', request, error: 'No answer from the server. Show the file again to see what it holds.' })
      }, wait)
      waiting.set(request, answer => {
        clearTimeout(timer)
        waiting.delete(request)
        resolve(answer)
      })
      send({ ...command, request })
    })

  return {
    connect(to: Send) {
      send = to
    },
    receive(answer: Answer) {
      waiting.get(answer.request)?.(answer)
    },
    get,
    subscribe(tell: () => void) {
      listeners.add(tell)
      return () => void listeners.delete(tell)
    },
    unsaved: () => [...drafts.values()].some(d => count(d) > 0),
    /** New texts for cells; null gives a cell the text of the file again. */
    set(item: string, digest: string, changes: [string, string | null][]) {
      const draft = get(item)
      if (draft.saving) return
      const cells = { ...draft.cells }
      let moved = false
      for (const [key, value] of changes) {
        if (value === null ? !(key in cells) : cells[key] === value) continue
        if (value === null) delete cells[key]
        else cells[key] = value
        moved = true
      }
      if (!moved) return
      put(item, {
        ...draft,
        digest: count(draft) ? draft.digest : digest,
        cells,
        past: [...draft.past.slice(-UNDO + 1), draft.cells],
        future: [],
        saved: false,
        error: '',
      })
    },
    undo(item: string) {
      const draft = get(item)
      const before = draft.past.at(-1)
      if (before && !draft.saving) put(item, { ...draft, cells: before, past: draft.past.slice(0, -1), future: [draft.cells, ...draft.future], error: '' })
    },
    redo(item: string) {
      const draft = get(item)
      const [next, ...future] = draft.future
      if (next && !draft.saving) put(item, { ...draft, cells: next, past: [...draft.past, draft.cells], future, error: '' })
    },
    discard(item: string) {
      if (!get(item).saving) put(item, EMPTY)
    },
    async save(item: string) {
      const draft = get(item)
      if (draft.saving || !count(draft)) return
      put(item, { ...draft, saving: true, error: '' })
      const edits = Object.entries(draft.cells).map(([key, value]) => [...key.split(':').map(Number), value])
      const answer = await ask({ type: 'table_save', id: item, digest: draft.digest, edits })
      // until the server says it is saved, the changes stay
      if (answer.type === 'table_saved') put(item, { ...EMPTY, saved: true })
      else put(item, { ...get(item), saving: false, error: answer.error || 'Not saved.' })
    },
    /** The whole text of a cell that the table shows cut. */
    async whole(item: string, digest: string, row: number, column: number): Promise<string> {
      const answer = await ask({ type: 'table_cell', id: item, digest, row, column })
      if (answer.type !== 'table_value') throw new Error(answer.error || 'The cell was not read.')
      return answer.value ?? ''
    },
  }
}

export const edits = createEdits(() => crypto.randomUUID())
if (typeof window !== 'undefined') {
  window.addEventListener('beforeunload', event => {
    if (edits.unsaved()) event.preventDefault() // changes would be lost
  })
}
