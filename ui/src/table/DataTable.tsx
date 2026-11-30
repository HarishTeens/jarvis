import { type ClipboardEvent, type KeyboardEvent, type PointerEvent, useCallback, useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react'
import { CellEditor } from './CellEditor'
import { ColumnMenu } from './ColumnMenu'
import { cellKey, count, edits } from './edits'
import './sheet.css'
import {
  clipboard, type Data, filtering, fit, fresh, hiddenBeside, letters, move, NARROW, number, read, shown, toggle,
  type View, visible, WIDE,
} from './view'

const ROW = 21 // pixels, as in a sheet; every row is this high, so only those in sight are drawn
const SPARE = 20 // rows drawn above and below those in sight
const NUMBERS = 46 // the width of the row numbers
const SLACK = 6 // pixels the pointer can move in a click

type Props = { item: string; title: string; content: string }

export function DataTable({ item, title, content }: Props) {
  const data = read(content)
  if (!data) return <p className="failure">This table could not be read. Ask to see the file again.</p>
  // one view for each file with these columns, so it is as it was when shown again
  const key = `jarvis.table.${JSON.stringify([title, data.columns])}`
  return <Sheet key={key} storage={key} item={item} title={title} data={data} />
}

/** A cell by its place on screen: row 0 is the header, columns count those in sight. */
type Spot = { r: number; c: number }

/** About as wide as what the column holds, within reason. */
function usualWidth(data: Data, column: number) {
  const longest = Math.max(data.columns[column].length + 3, ...data.rows.slice(0, 200).map(r => (r[column] ?? '').length))
  return Math.min(300, Math.max(100, longest * 7 + 14))
}

function Sheet({ storage, item, title, data }: { storage: string; item: string; title: string; data: Data }) {
  const [view, setView] = useState<View>(() => {
    try {
      return fit(JSON.parse(localStorage.getItem(storage) ?? 'null'), data.columns.length)
    } catch {
      return fresh(data.columns.length)
    }
  })
  const [anchor, setAnchor] = useState<Spot>({ r: 0, c: 0 })
  const [head, setHead] = useState<Spot>({ r: 0, c: 0 }) // the other corner of the selection
  const [menu, setMenu] = useState<{ column: number; x: number; y: number } | null>(null)
  const [drag, setDrag] = useState<{ column: number; to: number; after: boolean } | null>(null)
  const [scroll, setScroll] = useState({ top: 0, height: 600 })
  const grid = useRef<HTMLDivElement>(null)
  const press = useRef<{ column: number; x: number; moving: boolean } | null>(null)
  const sizing = useRef<{ column: number; x: number; width: number } | null>(null)
  const closeMenu = useCallback(() => setMenu(null), [])
  const draft = useSyncExternalStore(edits.subscribe, () => edits.get(item))
  // the cell being edited, by its place in the file, so it stays the same cell
  const [editing, setEditing] = useState<{ row: number; column: number; start: string | Promise<string> } | null>(null)
  const [notice, setNotice] = useState('')
  const editable = Boolean(data.digest) && !data.locked
  const changes = count(draft)
  // saved from elsewhere since the changes were made: they cannot go into the file now
  const stale = changes > 0 && !draft.saving && draft.digest !== data.digest

  const columns = visible(view)
  const lines = shown(data, view)
  const width = (i: number) => view.widths[i] ?? usualWidth(data, i)
  const name = (i: number) => data.columns[i] || `Column ${i + 1}`
  const filtered = Boolean(view.search.trim()) || columns.some(i => filtering(view, i))
  const text = (at: number, column: number) => draft.cells[cellKey(at, column)] ?? data.rows[at]?.[column] ?? ''
  const cell = ({ r, c }: Spot) => {
    if (r === 0) return data.columns[columns[c]] ?? ''
    return lines[r - 1] ? text(lines[r - 1].at, columns[c]) : ''
  }
  const within = (value: Spot): Spot => ({
    r: Math.max(0, Math.min(value.r, lines.length)),
    c: Math.max(0, Math.min(value.c, columns.length - 1)),
  })
  const from = within(anchor)
  const to = within(head)
  const box = {
    top: Math.min(from.r, to.r), bottom: Math.max(from.r, to.r),
    left: Math.min(from.c, to.c), right: Math.max(from.c, to.c),
  }
  const many = box.top !== box.bottom || box.left !== box.right

  const change = (next: View) => {
    // another order or other rows: the selection would name other cells
    if (next.widths === view.widths) {
      setAnchor({ r: 0, c: 0 })
      setHead({ r: 0, c: 0 })
      if (grid.current) grid.current.scrollTop = 0
    }
    setView(next)
    try {
      localStorage.setItem(storage, JSON.stringify(next))
    } catch {
      // the view lasts until the table is left
    }
  }

  useLayoutEffect(() => {
    const box = grid.current!
    const measure = () => setScroll({ top: box.scrollTop, height: box.clientHeight })
    measure()
    const watch = new ResizeObserver(measure)
    watch.observe(box)
    return () => watch.disconnect()
  }, [])

  const first = Math.max(0, Math.floor(scroll.top / ROW) - SPARE)
  const last = Math.min(lines.length, Math.ceil((scroll.top + scroll.height) / ROW) + SPARE)

  const select = (spot: Spot, extend = false) => {
    if (!extend) setAnchor(spot)
    setHead(spot)
  }
  const reveal = ({ r, c }: Spot) => {
    const view_ = grid.current!
    if (r > 0) {
      const top = (r - 1) * ROW
      const room = view_.clientHeight - 3 * ROW // under the letters and the header
      if (top < view_.scrollTop) view_.scrollTop = top
      else if (top > view_.scrollTop + room) view_.scrollTop = top - room
    }
    const left = columns.slice(0, c).reduce((sum, i) => sum + width(i), 0)
    if (left < view_.scrollLeft) view_.scrollLeft = left
    const end = left + width(columns[c]) + NUMBERS
    if (end > view_.scrollLeft + view_.clientWidth) view_.scrollLeft = end - view_.clientWidth
  }
  const isLong = (row: number, column: number) => data.long.some(([r, c]) => r === row && c === column)
  /** The text a cell gets, or null when it is the text the file has. */
  const change_ = (row: number, column: number, value: string): [string, string | null] => [
    cellKey(row, column),
    !isLong(row, column) && value === (data.rows[row]?.[column] ?? '') ? null : value,
  ]
  /** Opens the editor; `typed` replaces what the cell holds, as typing over it does. */
  const edit = (spot: Spot, typed?: string) => {
    setNotice('')
    if (!editable || draft.saving) return
    if (spot.r === 0) return setNotice('The header row cannot be edited.')
    const line = lines[spot.r - 1]
    if (!line) return
    const column = columns[spot.c]
    const held = draft.cells[cellKey(line.at, column)]
    const start = typed ?? held ?? (isLong(line.at, column) ? edits.whole(item, data.digest, line.at, column) : text(line.at, column))
    select(spot)
    reveal(spot)
    setEditing({ row: line.at, column, start })
  }
  const clear = () => {
    const cleared: [string, string | null][] = []
    for (let r = Math.max(1, box.top); r <= box.bottom; r++) {
      for (let c = box.left; c <= box.right; c++) {
        const line = lines[r - 1]
        if (line) cleared.push(change_(line.at, columns[c], ''))
      }
    }
    if (cleared.length) edits.set(item, data.digest, cleared)
  }
  const save = () => void edits.save(item)
  const keys = (event: KeyboardEvent) => {
    const command = event.metaKey || event.ctrlKey
    if (command && event.key.toLowerCase() === 's') {
      event.preventDefault()
      save()
      return
    }
    if (event.target === grid.current && editable) {
      if (command && event.key.toLowerCase() === 'z') {
        event.preventDefault()
        if (event.shiftKey) edits.redo(item)
        else edits.undo(item)
        return
      }
      if (!command && !event.altKey && !event.nativeEvent.isComposing) {
        if (event.key === 'Enter' || event.key === 'F2') {
          event.preventDefault()
          return edit(from)
        }
        if (event.key === 'Backspace' || event.key === 'Delete') {
          event.preventDefault()
          return clear()
        }
        if (event.key.length === 1) {
          event.preventDefault()
          return edit(from, event.key)
        }
      }
    }
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'a') {
      event.preventDefault()
      setAnchor({ r: 0, c: 0 })
      setHead({ r: lines.length, c: columns.length - 1 })
      return
    }
    const step = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] }[event.key]
    if (!step || event.altKey || event.target !== grid.current) return
    event.preventDefault()
    const far = event.metaKey || event.ctrlKey ? 1_000_000 : 1
    const next = within({ r: to.r + step[0] * far, c: to.c + step[1] * far })
    select(next, event.shiftKey)
    reveal(next)
  }
  const copy = (event: ClipboardEvent) => {
    if (event.target !== grid.current) return // text in a field copies as usual
    const rows = []
    for (let r = box.top; r <= box.bottom; r++) {
      rows.push(Array.from({ length: box.right - box.left + 1 }, (_, c) => cell({ r, c: box.left + c })))
    }
    event.clipboardData.setData('text/plain', clipboard(rows))
    event.preventDefault()
  }
  const cellEvents = (spot: Spot) => ({
    onPointerDown: (event: PointerEvent) => {
      if (event.button !== 0) return
      select(spot, event.shiftKey)
      grid.current!.focus({ preventScroll: true })
      event.preventDefault()
    },
    onPointerEnter: (event: PointerEvent) => event.buttons === 1 && !press.current && !sizing.current && setHead(spot),
    onDoubleClick: () => edit(spot),
  })
  const marks = (r: number, c: number) => {
    if (r < box.top || r > box.bottom || c < box.left || c > box.right) return ''
    if (r === from.r && c === from.c) return 'active'
    return 'selected'
  }

  // a column letter selects its column, and dragged it moves; the pointer is followed,
  // since the drag and drop of browsers does not work in all of them
  const under = (x: number) => {
    const all = Array.from(grid.current!.querySelectorAll<HTMLElement>('th[data-column]'))
    const found = all.find(th => x < th.getBoundingClientRect().right) ?? all.at(-1)!
    const at = found.getBoundingClientRect()
    return { to: Number(found.dataset.column), after: x > at.left + at.width / 2 }
  }
  const endDrag = () => {
    press.current = null
    setDrag(null)
  }
  const selectColumn = (c: number) => {
    setAnchor({ r: 0, c })
    setHead({ r: lines.length, c })
  }

  const numbers = []
  for (let r = box.top; r <= box.bottom && many; r++) {
    for (let c = box.left; c <= box.right; c++) {
      const value = r > 0 ? number(cell({ r, c })) : null
      if (value !== null) numbers.push(value)
    }
  }
  let filled = 0
  for (let r = box.top; r <= box.bottom && many; r++) {
    for (let c = box.left; c <= box.right; c++) if (cell({ r, c })) filled++
  }
  const sum = numbers.reduce((a, b) => a + b, 0)
  const plain = (n: number) => n.toLocaleString(undefined, { maximumFractionDigits: 4 })
  const address = (spot: Spot) =>
    `${letters(view.order.indexOf(columns[spot.c]))}${spot.r === 0 ? 1 : (lines[spot.r - 1]?.number ?? 2)}`

  // the columns of numbers stand at the right, as in a sheet
  const numeric = new Set(
    columns.filter(i => {
      const some = data.rows.slice(0, 200).map(r => r[i] ?? '').filter(v => v.trim())
      return some.length > 0 && some.every(v => number(v) !== null)
    }),
  )

  return (
    <div className="gsheet">
      <div className="gsheet-toolbar">
        <label className="gsheet-search">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15.5 14h-.8l-.3-.3A6.5 6.5 0 1 0 14 14.4l.3.3v.8l5 5 1.5-1.5zm-6 0a4.5 4.5 0 1 1 0-9 4.5 4.5 0 0 1 0 9z" /></svg>
          <input aria-label="Search the sheet" placeholder="Search the sheet" value={view.search} onChange={e => change({ ...view, search: e.target.value })} />
        </label>
        <i />
        <button
          disabled={!filtered}
          onClick={() => change({ ...view, search: '', filters: {}, excluded: {} })}
        >
          Clear filters
        </button>
        <button disabled={!view.hidden.length} onClick={() => change({ ...view, hidden: [] })}>
          Show hidden columns{view.hidden.length ? ` (${view.hidden.length})` : ''}
        </button>
        <button onClick={() => change(fresh(data.columns.length))}>Reset view</button>
        {editable ? (
          <>
            <i />
            <button disabled={!draft.past.length || draft.saving} title="Undo (Cmd+Z)" onClick={() => edits.undo(item)}>Undo</button>
            <button disabled={!draft.future.length || draft.saving} title="Redo (Shift+Cmd+Z)" onClick={() => edits.redo(item)}>Redo</button>
            <button disabled={!changes || draft.saving} onClick={() => confirm(`Drop ${changes} unsaved ${changes === 1 ? 'change' : 'changes'}?`) && edits.discard(item)}>
              Discard
            </button>
            <span className="gsheet-state" role="status">
              {draft.saving ? 'Saving…' : changes ? `${changes} unsaved ${changes === 1 ? 'change' : 'changes'}` : draft.saved ? 'Saved to the file' : 'Double-click a cell to edit'}
            </span>
            <button
              className="gsheet-save"
              disabled={!changes || draft.saving || stale}
              title="Overwrites the CSV file with your changes. No backup is kept. (Cmd+S)"
              onClick={save}
            >
              Save to file
            </button>
          </>
        ) : (
          <span className="gsheet-badge">View only: {data.locked || 'show the file again to edit it'}</span>
        )}
      </div>
      <div className="gsheet-formula">
        <output aria-label="Selected cells">{many ? `${address({ r: box.top, c: box.left })}:${address({ r: box.bottom, c: box.right })}` : address(from)}</output>
        <b aria-hidden="true">fx</b>
        <div aria-label="Cell content" role="status">{cell(from)}</div>
      </div>
      {(draft.error || notice) && <p className="gsheet-error" role="alert">{draft.error || notice}</p>}
      {stale && (
        <p className="gsheet-error" role="alert">
          The file was saved after you made these changes, so they cannot be saved. Copy what you need, then press Discard.
        </p>
      )}
      {data.total > data.rows.length && (
        <p className="gsheet-warning">
          Only the first {data.rows.length.toLocaleString()} of the file’s {data.total.toLocaleString()} rows are here.
          Sorting, search and filters do not see the rest.
        </p>
      )}
      {data.cut && <p className="gsheet-warning">Some columns or long cells of the file are cut.</p>}
      <div
        ref={grid}
        className="gsheet-grid"
        tabIndex={0}
        role="grid"
        aria-label={title}
        aria-rowcount={lines.length + 1}
        onKeyDown={keys}
        onCopy={copy}
        onScroll={event => {
          setScroll({ top: event.currentTarget.scrollTop, height: event.currentTarget.clientHeight })
          setMenu(null)
        }}
      >
        <table style={{ width: NUMBERS + columns.reduce((total, i) => total + width(i), 0) }}>
          <colgroup>
            <col style={{ width: NUMBERS }} />
            {columns.map(i => (
              <col key={i} style={{ width: width(i) }} />
            ))}
          </colgroup>
          <thead>
            <tr className="gsheet-letters">
              <th
                className="gsheet-corner"
                aria-label="Select all"
                onClick={() => {
                  setAnchor({ r: 0, c: 0 })
                  setHead({ r: lines.length, c: columns.length - 1 })
                  grid.current!.focus({ preventScroll: true })
                }}
              />
              {columns.map((i, c) => {
                const before = hiddenBeside(view, i, -1)
                const after = hiddenBeside(view, i, 1)
                const unhide = (hidden: number[]) =>
                  change({ ...view, hidden: view.hidden.filter(h => !hidden.includes(h)) })
                return (
                  <th
                    key={i}
                    data-column={i}
                    className={[
                      c >= box.left && c <= box.right ? (box.top === 0 && box.bottom === lines.length && lines.length ? 'full' : 'near') : '',
                      drag?.column === i ? 'dragged' : '',
                      drag?.to === i ? (drag.after ? 'drop-after' : 'drop-before') : '',
                    ].join(' ')}
                  >
                    <button
                      className="gsheet-letter"
                      title="Drag to move. Alt+Shift+Left or Right moves it too."
                      aria-label={`Column ${letters(view.order.indexOf(i))}: ${name(i)}`}
                      onClick={event => event.detail === 0 && selectColumn(c)}
                      onPointerDown={event => {
                        if (event.button !== 0) return
                        press.current = { column: i, x: event.clientX, moving: false }
                        event.currentTarget.setPointerCapture(event.pointerId)
                      }}
                      onPointerMove={event => {
                        const held = press.current
                        if (!held || (!held.moving && Math.abs(event.clientX - held.x) < SLACK)) return
                        held.moving = true
                        const area = grid.current!.getBoundingClientRect()
                        if (event.clientX < area.left + 70) grid.current!.scrollLeft -= 16
                        if (event.clientX > area.right - 40) grid.current!.scrollLeft += 16
                        setDrag({ column: held.column, ...under(event.clientX) })
                      }}
                      onPointerUp={event => {
                        const held = press.current
                        if (held?.moving) {
                          const target = under(event.clientX)
                          change(move(view, held.column, target.to, target.after))
                        } else if (held) {
                          selectColumn(c)
                          grid.current!.focus({ preventScroll: true })
                        }
                        endDrag()
                      }}
                      onPointerCancel={endDrag}
                      onKeyDown={event => {
                        if (event.key === 'Escape') endDrag()
                        const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key]
                        if (!step || !event.altKey || !event.shiftKey) return
                        event.preventDefault()
                        const neighbour = columns[c + step]
                        if (neighbour !== undefined) change(move(view, i, neighbour, step > 0))
                      }}
                    >
                      {letters(view.order.indexOf(i))}
                    </button>
                    {before.length > 0 && (
                      <button className="gsheet-unhide left" aria-label={`Show hidden columns before ${name(i)}`} onClick={() => unhide(before)}>▸</button>
                    )}
                    {after.length > 0 && (
                      <button className="gsheet-unhide right" aria-label={`Show hidden columns after ${name(i)}`} onClick={() => unhide(after)}>◂</button>
                    )}
                    <span
                      className="gsheet-size"
                      title="Drag to size the column"
                      onPointerDown={event => {
                        if (event.button !== 0) return
                        event.preventDefault()
                        event.currentTarget.setPointerCapture(event.pointerId)
                        sizing.current = { column: i, x: event.clientX, width: width(i) }
                      }}
                      onPointerMove={event => {
                        const held = sizing.current
                        if (!held) return
                        const next = Math.round(Math.max(NARROW, Math.min(WIDE, held.width + event.clientX - held.x)))
                        // widths alone keep the selection and the scroll where they are
                        const sized = { ...view, widths: { ...view.widths, [held.column]: next } }
                        setView(sized)
                        try {
                          localStorage.setItem(storage, JSON.stringify(sized))
                        } catch {
                          // the width lasts until the table is left
                        }
                      }}
                      onPointerUp={() => (sizing.current = null)}
                      onPointerCancel={() => (sizing.current = null)}
                    />
                  </th>
                )
              })}
            </tr>
            <tr className="gsheet-header">
              <th scope="row" className={box.top === 0 ? 'gsheet-number near' : 'gsheet-number'}>1</th>
              {columns.map((i, c) => (
                <th
                  key={i}
                  className={marks(0, c)}
                  aria-sort={view.sort?.column === i ? (view.sort.down ? 'descending' : 'ascending') : 'none'}
                  {...cellEvents({ r: 0, c })}
                >
                  <span>{data.columns[i]}</span>
                  {view.sort?.column === i && <em aria-hidden="true">{view.sort.down ? '↓' : '↑'}</em>}
                  <button
                    className={filtering(view, i) ? 'gsheet-filter on' : 'gsheet-filter'}
                    aria-label={`Sort and filter ${name(i)}`}
                    aria-haspopup="dialog"
                    onPointerDown={event => event.stopPropagation()}
                    onClick={event => {
                      const at = event.currentTarget.getBoundingClientRect()
                      setMenu({ column: i, x: at.left, y: at.bottom + 2 })
                    }}
                  >
                    <svg viewBox="0 0 24 24" aria-hidden="true">
                      {filtering(view, i) ? <path d="M3 5h18l-7 8v6l-4-2v-4z" /> : <path d="M4 6h16v2H4zm3 5h10v2H7zm3 5h4v2h-4z" />}
                    </svg>
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {first > 0 && <tr style={{ height: first * ROW }} aria-hidden="true" />}
            {lines.slice(first, last).map((line, at) => {
              const r = first + at + 1
              return (
                <tr key={line.number} aria-rowindex={r + 1}>
                  <th
                    scope="row"
                    className={`gsheet-number ${r >= box.top && r <= box.bottom ? 'near' : ''}`}
                    onClick={event => {
                      if (!event.shiftKey) setAnchor({ r, c: 0 })
                      setHead({ r, c: columns.length - 1 })
                      grid.current!.focus({ preventScroll: true })
                    }}
                  >
                    {line.number}
                  </th>
                  {columns.map((i, c) => {
                    const open = editing?.row === line.at && editing.column === i
                    const edited = cellKey(line.at, i) in draft.cells
                    return (
                      <td
                        key={i}
                        className={`${marks(r, c)} ${numeric.has(i) ? 'num' : ''} ${edited ? 'edited' : ''} ${open ? 'editing' : ''}`}
                        {...cellEvents({ r, c })}
                      >
                        {text(line.at, i)}
                        {open && (
                          <CellEditor
                            start={editing.start}
                            label={`Edit ${letters(view.order.indexOf(i))}${line.number}`}
                            onSave={() => queueMicrotask(save)}
                            onProblem={setNotice}
                            onDone={(value, [down, right]) => {
                              setEditing(null)
                              if (value !== null) edits.set(item, data.digest, [change_(line.at, i, value)])
                              const area = grid.current
                              if (!area) return
                              if (down || right) {
                                const next = within({ r: r + down, c: c + right })
                                select(next)
                                reveal(next)
                              }
                              // not when the field was left for something else
                              requestAnimationFrame(() => {
                                if (document.activeElement === document.body) area.focus({ preventScroll: true })
                              })
                            }}
                          />
                        )}
                      </td>
                    )
                  })}
                </tr>
              )
            })}
            {last < lines.length && <tr style={{ height: (lines.length - last) * ROW }} aria-hidden="true" />}
          </tbody>
        </table>
        {lines.length === 0 && <p className="gsheet-none">{filtered || columns.some(i => filtering(view, i)) ? 'No rows match.' : 'The file has no rows.'}</p>}
      </div>
      <div className="gsheet-bottom">
        <span className="gsheet-tab">{title}</span>
        <span>
          {filtered ? `${lines.length.toLocaleString()} of ${data.rows.length.toLocaleString()} rows` : `${data.rows.length.toLocaleString()} rows`}
          {' · '}{columns.length} of {data.columns.length} columns
        </span>
        {many && (
          <strong className="gsheet-stats">
            {numbers.length > 0 && `Sum: ${plain(sum)} · Avg: ${plain(sum / numbers.length)} · `}Count: {filled.toLocaleString()}
          </strong>
        )}
      </div>
      {menu && <ColumnMenu data={data} view={view} column={menu.column} at={menu} onChange={change} onClose={closeMenu} />}
    </div>
  )
}
