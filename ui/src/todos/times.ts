// Reminder times: which are due, how they read, and the quick choices.

import type { Todo } from './store'

export const SNOOZE_MS = 10 * 60_000

const isDue = (t: Todo, now: number) => !t.done && t.due !== undefined && t.due <= now

/** Reminders that are due and not yet closed by the operator, the oldest first. */
export const alerts = (todos: Todo[], now: number) =>
  todos.filter(t => isDue(t, now) && t.seen !== t.due).sort((a, b) => a.due! - b.due!)

/** The alerts no system notification went out for. */
export const untold = (todos: Todo[], now: number) => alerts(todos, now).filter(t => t.told !== t.due)

export const overdue = isDue

const dayOf = (at: number) => new Date(at).setHours(0, 0, 0, 0)

/** "Today 17:00", "Tomorrow 09:00" or "3 Dec 09:00", in the browser's own formats. */
export function when(at: number, now: number): string {
  const date = new Date(at)
  const time = date.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })
  const days = Math.round((dayOf(at) - dayOf(now)) / 86_400_000)
  const day = { [-1]: 'Yesterday', 0: 'Today', 1: 'Tomorrow' }[days]
  if (day) return `${day} ${time}`
  const year = date.getFullYear() === new Date(now).getFullYear() ? undefined : 'numeric'
  return `${date.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year })} ${time}`
}

export function quick(now: number): [string, number][] {
  const tomorrow = new Date(now)
  tomorrow.setDate(tomorrow.getDate() + 1)
  tomorrow.setHours(9, 0, 0, 0)
  return [
    ['In 10 min', now + SNOOZE_MS],
    ['In 1 hour', now + 3_600_000],
    ['Tomorrow 9:00', tomorrow.getTime()],
  ]
}

/** A time as a date and time field of the browser writes it, in local time. */
export function field(at: number): string {
  const d = new Date(at)
  const two = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T${two(d.getHours())}:${two(d.getMinutes())}`
}
