// The to-dos of the sessions, kept in this browser's local storage, one entry for each, so
// that two windows rarely touch the same entry. A change is laid over the latest stored
// version, and only the fields it names.

import type { Area, Session } from '../notes/store'

const PREFIX = 'jarvis.todo.'

export type Todo = {
  id: string
  session: Session
  text: string
  made: number
  done?: number // when it was ticked
  due?: number // when to remind
  told?: number // the reminder time a system notification was sent for
  seen?: number // the reminder time the operator closed the alert of
}

export type Change = Partial<Pick<Todo, 'text' | 'done' | 'due' | 'told' | 'seen'>>
export type Todos = { todos: Todo[]; unsaved: boolean }

function parse(id: string, raw: string | null): Todo | null {
  try {
    const held = JSON.parse(raw ?? 'null')
    if (!held || typeof held.text !== 'string' || typeof held.session?.id !== 'string') return null
    const times = Object.fromEntries(
      (['done', 'due', 'told', 'seen'] as const).flatMap(k => (Number.isFinite(held[k]) ? [[k, held[k]]] : [])),
    )
    const session = { id: held.session.id, title: String(held.session.title ?? '') }
    return { id, session, text: held.text, made: Number(held.made) || 0, ...times }
  } catch {
    return null
  }
}

export function createTodos(area: () => Area, newId: () => string, now = Date.now) {
  const drafts = new Map<string, Todo>() // the browser refused to store these
  const listeners = new Set<() => void>()

  const stored = (id: string) => parse(id, area().getItem(PREFIX + id))
  const read = (): Todos => {
    const found = new Map<string, Todo>()
    try {
      const store = area()
      for (let i = 0; i < store.length; i++) {
        const key = store.key(i)
        if (!key?.startsWith(PREFIX)) continue
        const todo = stored(key.slice(PREFIX.length))
        if (todo) found.set(todo.id, todo)
      }
    } catch {
      // the browser forbids storage: only the drafts show
    }
    for (const [id, draft] of drafts) found.set(id, draft)
    return { todos: [...found.values()].sort((a, b) => a.made - b.made), unsaved: drafts.size > 0 }
  }
  let held: Todos | null = null
  const reload = () => {
    held = read()
    listeners.forEach(tell => tell())
  }
  const write = (todo: Todo) => {
    const { id, ...entry } = todo
    try {
      area().setItem(PREFIX + id, JSON.stringify(entry))
      drafts.delete(id)
    } catch {
      drafts.set(id, todo)
    }
    reload()
  }

  return {
    snapshot: (): Todos => (held ??= read()),
    subscribe(tell: () => void) {
      listeners.add(tell)
      return () => void listeners.delete(tell)
    },
    /** Another window changed the entry `key`; null: all of them. */
    changed(key: string | null) {
      if (key === null || key.startsWith(PREFIX)) reload()
    },
    add(session: Session, text: string): Todo {
      const todo = { id: newId(), session, text, made: now() }
      write(todo)
      return todo
    },
    /** A field given as undefined is cleared. A to-do deleted meanwhile stays deleted. */
    update(id: string, change: Change) {
      let todo = drafts.get(id) ?? null
      try {
        todo ??= stored(id)
      } catch {
        // storage is forbidden, so there are only drafts
      }
      if (todo) write({ ...todo, ...change })
    },
    remove(id: string) {
      try {
        area().removeItem(PREFIX + id)
      } catch {
        // a draft that was never stored
      }
      drafts.delete(id)
      reload()
    },
  }
}
