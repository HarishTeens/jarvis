import type { Row } from './types'

const GROUPS = ['Today', 'A day ago', 'Past week', 'Past month', 'Over a month ago'] as const

/** The start of the local day, this many days before today, in seconds. */
function daysAgo(days: number): number {
  const day = new Date()
  day.setHours(0, 0, 0, 0)
  day.setDate(day.getDate() - days)
  return day.getTime() / 1000
}

/** Rows by how recently each session was used, in the order given. Empty groups are left out. */
export function grouped(rows: Row[]): { label: (typeof GROUPS)[number]; rows: Row[] }[] {
  const starts = [daysAgo(0), daysAgo(1), daysAgo(7), daysAgo(30), -Infinity]
  const groups = GROUPS.map(label => ({ label, rows: [] as Row[] }))
  for (const row of rows) groups[starts.findIndex(start => row.last >= start)]!.rows.push(row)
  return groups.filter(group => group.rows.length > 0)
}
