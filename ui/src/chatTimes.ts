// When the lines of Jarvis's chat were said. `at` is in seconds, as the server keeps it.

const day = (at: number) => new Date(at * 1000).toDateString()

export const newDay = (at: number | undefined, before: number | undefined) =>
  at !== undefined && (before === undefined || day(at) !== day(before))

/** "Today", "Yesterday", or the date, with the year when it is not this one. */
export function dayName(at: number, now = Date.now()): string {
  const date = new Date(at * 1000)
  const yesterday = new Date(now)
  yesterday.setDate(yesterday.getDate() - 1)
  if (date.toDateString() === new Date(now).toDateString()) return 'Today'
  if (date.toDateString() === yesterday.toDateString()) return 'Yesterday'
  const year = date.getFullYear() === new Date(now).getFullYear() ? undefined : 'numeric'
  return date.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short', year })
}

export const clock = (at: number) => new Date(at * 1000).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })

export const full = (at: number) => new Date(at * 1000).toLocaleString(undefined, { dateStyle: 'full', timeStyle: 'medium' })
