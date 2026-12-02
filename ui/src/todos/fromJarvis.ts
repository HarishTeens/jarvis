import type { Session } from '../notes/store'
import { shelf } from './useTodos'

type Asked = { request: string; session: Session; text: string; due?: number }

/** Adds the to-do Jarvis was asked for, and says whether the browser stored it. */
export function addTodo({ request, session, text, due }: Asked) {
  const todo = shelf.add(session, text)
  if (due !== undefined) shelf.update(todo.id, { due })
  const saved = !shelf.snapshot().unsaved
  if (!saved) shelf.remove(todo.id) // Jarvis says it failed, so none is left behind
  return { type: 'todo_added', request, saved }
}
