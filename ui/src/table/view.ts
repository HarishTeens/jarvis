// How a table is looked at: the order of its columns, the hidden ones, the sorting and the
// filters. A column is named by its place in the file. The data is never changed.

export type Data = {
  columns: string[]
  rows: string[][]
  total: number
  cut: boolean
  long: [number, number][] // the cells that are shown cut
  digest: string // of the file as read; empty: it cannot be edited
  locked: string // why it cannot be edited
}
export type Sort = { column: number; down: boolean }
export type View = {
  order: number[]
  hidden: number[]
  sort: Sort | null
  search: string
  filters: Record<number, string> // by condition
  excluded: Record<number, string[]> // by value: the values unticked
  widths: Record<number, number>
}

export const NARROW = 40
export const WIDE = 800

export const fresh = (columns: number): View => ({
  order: Array.from({ length: columns }, (_, i) => i),
  hidden: [],
  sort: null,
  search: '',
  filters: {},
  excluded: {},
  widths: {},
})

/** A table as the server wrote it; null when it is none. */
export function read(content: string): Data | null {
  try {
    const held = JSON.parse(content)
    const strings = (list: unknown) => Array.isArray(list) && list.every(x => typeof x === 'string')
    if (!strings(held.columns) || !held.columns.length || !Array.isArray(held.rows) || !held.rows.every(strings)) return null
    return {
      columns: held.columns,
      rows: held.rows,
      total: Number(held.total) || held.rows.length,
      cut: held.cut === true,
      long: Array.isArray(held.long) ? held.long : [],
      digest: typeof held.digest === 'string' ? held.digest : '',
      locked: typeof held.locked === 'string' ? held.locked : '',
    }
  } catch {
    return null
  }
}

/** A saved view made to fit the table; anything that does not fit is left out. */
export function fit(saved: unknown, columns: number): View {
  const base = fresh(columns)
  const held = (saved ?? {}) as Partial<View>
  const real = (i: unknown): i is number => Number.isInteger(i) && (i as number) >= 0 && (i as number) < columns
  const kept = Array.isArray(held.order) ? [...new Set(held.order.filter(real))] : []
  const hidden = Array.isArray(held.hidden) ? [...new Set(held.hidden.filter(real))] : []
  const by = <T>(map: unknown, good: (v: unknown) => v is T): Record<number, T> =>
    Object.fromEntries(Object.entries((map ?? {}) as object).filter(([k, v]) => real(Number(k)) && good(v)))
  const isText = (v: unknown): v is string => typeof v === 'string'
  const isList = (v: unknown): v is string[] => Array.isArray(v) && v.every(isText)
  const isWidth = (v: unknown): v is number => typeof v === 'number' && v >= NARROW && v <= WIDE
  return {
    order: [...kept, ...base.order.filter(i => !kept.includes(i))],
    hidden: hidden.length < columns ? hidden : [],
    sort: held.sort && real(held.sort.column) ? { column: held.sort.column, down: held.sort.down === true } : null,
    search: typeof held.search === 'string' ? held.search : '',
    filters: by(held.filters, isText),
    excluded: by(held.excluded, isList),
    widths: by(held.widths, isWidth),
  }
}

export const visible = (view: View) => view.order.filter(i => !view.hidden.includes(i))

/** A cell as a number: "1,234.5", "$20", "-3%", Indian grouping too. Null for other text. */
export function number(cell: string): number | null {
  const text = cell.trim().replace(/^(-?)\s*[$€£₹]\s*/, '$1').replace(/\s*%$/, '')
  if (!/^[+-]?(\d{1,3}(,\d{2,3})*,\d{3}|\d+)?(\.\d+)?([eE][+-]?\d+)?$/.test(text) || !/\d/.test(text)) return null
  return Number(text.replace(/,/g, ''))
}

const byText = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' })

/** The rows in order of one column: as numbers when every filled cell is one, else as
 * text. Empty cells go last both ways, and equal ones keep the order of the file. */
export function sorted(rows: string[][], sort: Sort): string[][] {
  const at = (row: string[]) => (row[sort.column] ?? '').trim()
  const numeric = rows.every(r => !at(r) || number(at(r)) !== null)
  const way = sort.down ? -1 : 1
  return [...rows].sort((a, b) => {
    const [x, y] = [at(a), at(b)]
    if (!x || !y) return x ? -1 : y ? 1 : 0
    return way * (numeric ? number(x)! - number(y)! : byText.compare(x, y))
  })
}

/** What a column filter asks of a cell: it contains the text; "=text" is the whole cell;
 * "!text" does not contain it; ">5", ">=5", "<5", "<=5" compare numbers. */
export function matches(cell: string, filter: string): boolean {
  const wanted = filter.trim().toLowerCase()
  if (!wanted) return true
  const held = cell.toLowerCase()
  const compare = /^(>=|<=|>|<)\s*(.*)$/.exec(wanted)
  if (compare) {
    const limit = number(compare[2])
    if (limit === null) return true // still being typed
    const value = number(cell)
    if (value === null) return false
    return { '>': value > limit, '>=': value >= limit, '<': value < limit, '<=': value <= limit }[compare[1]]!
  }
  if (wanted.startsWith('=')) return held.trim() === wanted.slice(1).trim()
  if (wanted.startsWith('!')) return wanted.length === 1 || !held.includes(wanted.slice(1))
  return held.includes(wanted)
}

export type Line = { cells: string[]; number: number; at: number } // the shown row number, and the place in the file

/** The rows to show. As in a sheet, sorting moves rows and numbers them anew, while
 * filtering leaves rows out and keeps the numbers; the header is row 1. The search looks
 * in the columns in sight, and the filter of a hidden column does not count, so no row goes
 * missing for a reason that is not on screen. */
export function shown(data: Data, view: View): Line[] {
  const columns = visible(view)
  const search = view.search.trim().toLowerCase()
  const out = columns.map(i => [i, new Set(view.excluded[i] ?? [])] as const)
  const ordered = view.sort ? sorted(data.rows, view.sort) : data.rows
  const places = new Map(data.rows.map((cells, at) => [cells, at]))
  const found: Line[] = []
  ordered.forEach((cells, at) => {
    const kept =
      (!search || columns.some(i => (cells[i] ?? '').toLowerCase().includes(search))) &&
      columns.every(i => matches(cells[i] ?? '', view.filters[i] ?? '')) &&
      out.every(([i, values]) => !values.has(cells[i] ?? ''))
    if (kept) found.push({ cells, number: at + 2, at: places.get(cells)! })
  })
  return found
}

export const filtering = (view: View, column: number) =>
  Boolean(view.filters[column]?.trim() || view.excluded[column]?.length)

/** The different values of a column, in sorted order with the empty one last. */
export function values(data: Data, column: number): string[] {
  const unique = [...new Set(data.rows.map(row => row[column] ?? ''))]
  return sorted(unique.map(v => [v]), { column: 0, down: false }).map(v => v[0])
}

export const CONDITIONS = [
  ['', 'Text contains'],
  ['!', 'Text does not contain'],
  ['=', 'Text is exactly'],
  ['>', 'Greater than'],
  ['>=', 'Greater than or equal to'],
  ['<', 'Less than'],
  ['<=', 'Less than or equal to'],
] as const

/** A column filter as its condition and its value. */
export function condition(filter: string): [string, string] {
  const [, sign, value] = /^(>=|<=|>|<|=|!)?(.*)$/s.exec(filter)!
  return [sign ?? '', value]
}

/** The letters of a column: A to Z, then AA. */
export function letters(at: number): string {
  return (at >= 26 ? letters(Math.floor(at / 26) - 1) : '') + String.fromCharCode(65 + (at % 26))
}

/** The hidden columns that sit just before (-1) or after (1) a column in sight. */
export function hiddenBeside(view: View, column: number, side: -1 | 1): number[] {
  const run: number[] = []
  for (let at = view.order.indexOf(column) + side; view.hidden.includes(view.order[at]); at += side) run.push(view.order[at])
  return run
}

/** Selected cells as text a spreadsheet pastes into cells. */
export function clipboard(cells: string[][]): string {
  return cells
    .map(row => row.map(c => (/[\t\n\r"]/.test(c) ? `"${c.replace(/"/g, '""')}"` : c)).join('\t'))
    .join('\n')
}

/** Up, then down, then the order of the file. */
export function nextSort(sort: Sort | null, column: number): Sort | null {
  if (sort?.column !== column) return { column, down: false }
  return sort.down ? null : { column, down: true }
}

/** Column `from` moved to just before or after column `to`. */
export function move(view: View, from: number, to: number, after: boolean): View {
  if (from === to) return view
  const order = view.order.filter(i => i !== from)
  order.splice(order.indexOf(to) + (after ? 1 : 0), 0, from)
  return { ...view, order }
}

/** Hides or shows a column. One always stays in sight. A hidden one loses its filter. */
export function toggle(view: View, column: number): View {
  if (view.hidden.includes(column)) return { ...view, hidden: view.hidden.filter(i => i !== column) }
  if (visible(view).length <= 1) return view
  const { [column]: _, ...filters } = view.filters
  const { [column]: __, ...excluded } = view.excluded
  return { ...view, hidden: [...view.hidden, column], filters, excluded }
}
