import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { CONDITIONS, condition, type Data, move, toggle, values, type View, visible } from './view'

const LISTED = 1000

type Props = {
  data: Data
  view: View
  column: number
  at: { x: number; y: number }
  onChange: (view: View) => void
  onClose: () => void
}

/** The menu of a column, as the filter menu of a sheet: sorting and column actions act at
 * once, filters on OK. */
export function ColumnMenu({ data, view, column, at, onChange, onClose }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const [sign, setSign] = useState(condition(view.filters[column] ?? '')[0])
  const [wanted, setWanted] = useState(condition(view.filters[column] ?? '')[1])
  const [out, setOut] = useState(() => new Set(view.excluded[column] ?? []))
  const [find, setFind] = useState('')
  const [all] = useState(() => values(data, column))
  const found = all.filter(v => v.toLowerCase().includes(find.toLowerCase()))
  const columns = visible(view)
  const place = columns.indexOf(column)

  useLayoutEffect(() => {
    const menu = box.current!
    menu.style.left = `${Math.max(8, Math.min(at.x, window.innerWidth - menu.offsetWidth - 8))}px`
    menu.style.top = `${Math.max(8, Math.min(at.y, window.innerHeight - menu.offsetHeight - 8))}px`
    menu.querySelector('button')?.focus()
  }, [at])
  useEffect(() => {
    const outside = (event: PointerEvent) => !box.current?.contains(event.target as Node) && onClose()
    document.addEventListener('pointerdown', outside, true)
    return () => document.removeEventListener('pointerdown', outside, true)
  }, [onClose])

  const act = (next: View) => {
    onChange(next)
    onClose()
  }
  const apply = () => {
    const filters = { ...view.filters, [column]: wanted.trim() ? sign + wanted : '' }
    if (!filters[column]) delete filters[column]
    const excluded = { ...view.excluded, [column]: [...out] }
    if (!out.size) delete excluded[column]
    act({ ...view, filters, excluded })
  }
  const tick = (list: string[], on: boolean) => {
    const next = new Set(out)
    for (const value of list) if (on) next.delete(value)
    else next.add(value)
    setOut(next)
  }

  return (
    <div
      ref={box}
      className="sheet-menu"
      role="dialog"
      aria-label={`Column ${data.columns[column]}`}
      onKeyDown={event => event.key === 'Escape' && onClose()}
    >
      <button onClick={() => act({ ...view, sort: { column, down: false } })}>Sort sheet A → Z</button>
      <button onClick={() => act({ ...view, sort: { column, down: true } })}>Sort sheet Z → A</button>
      {view.sort && <button onClick={() => act({ ...view, sort: null })}>Remove sort</button>}
      <hr />
      <button disabled={columns.length === 1} onClick={() => act(toggle(view, column))}>Hide column</button>
      <button disabled={place === 0} onClick={() => act(move(view, column, columns[place - 1], false))}>
        Move column left
      </button>
      <button disabled={place === columns.length - 1} onClick={() => act(move(view, column, columns[place + 1], true))}>
        Move column right
      </button>
      <hr />
      <form
        onSubmit={event => {
          event.preventDefault()
          apply()
        }}
      >
        <h4>Filter by condition</h4>
        <select aria-label="Condition" value={sign} onChange={e => setSign(e.target.value)}>
          {CONDITIONS.map(([value, label]) => (
            <option key={value} value={value}>{label}</option>
          ))}
        </select>
        <input aria-label="Condition value" placeholder="Value" value={wanted} onChange={e => setWanted(e.target.value)} />
        <h4>Filter by values</h4>
        <div className="sheet-menu-links">
          <button type="button" onClick={() => tick(found, true)}>Select all</button> -{' '}
          <button type="button" onClick={() => tick(found, false)}>Clear</button>
        </div>
        <input type="search" aria-label="Search values" placeholder="Search" value={find} onChange={e => setFind(e.target.value)} />
        <ul>
          {found.slice(0, LISTED).map(value => (
            <li key={value}>
              <label>
                <input type="checkbox" checked={!out.has(value)} onChange={e => tick([value], e.target.checked)} />
                <span>{value || '(Blanks)'}</span>
              </label>
            </li>
          ))}
          {found.length > LISTED && <li>Search to see {found.length - LISTED} more values.</li>}
        </ul>
        <div className="sheet-menu-end">
          <button type="button" onClick={onClose}>Cancel</button>
          <button type="submit" className="primary">OK</button>
        </div>
      </form>
    </div>
  )
}
