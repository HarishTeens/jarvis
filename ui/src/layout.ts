import type { Tab } from './types'

/** The split view: several sessions side by side. Pure helpers; the browser keeps the result. */

export const MOST = 3 // panes
export type Layout = { ids: string[]; slot: number } // ids empty: no split. '' is a pane with no session yet
export const OFF: Layout = { ids: [], slot: 0 }
const KEY = 'jarvis.split'

export function loadLayout(): Layout {
  try {
    const kept: unknown = JSON.parse(localStorage.getItem(KEY) ?? 'null')
    const { ids, slot } = kept as Layout
    if (!Array.isArray(ids) || ids.length < 2 || ids.length > MOST || !ids.every(id => typeof id === 'string')) return OFF
    return { ids, slot: Number.isInteger(slot) && slot >= 0 && slot < ids.length ? slot : 0 }
  } catch {
    return OFF
  }
}

export function saveLayout(layout: Layout) {
  try {
    localStorage.setItem(KEY, JSON.stringify(layout))
  } catch {
    // with no storage the split lasts until the page reloads
  }
}

export const same = (a: Layout, b: Layout) =>
  a.slot === b.slot && a.ids.length === b.ids.length && a.ids.every((id, i) => id === b.ids[i])

/** The split as it must be shown: sessions that were closed are gone, and the session in
 * front is in a pane, taking the pane that has the focus unless it is already in one. */
export function fit(layout: Layout, tabIds: string[], active: string | null): Layout {
  if (!layout.ids.length || !tabIds.length) return layout // nothing yet to compare with
  const ids = layout.ids.filter(id => !id || tabIds.includes(id))
  if (ids.length < 2) return OFF
  let slot = Math.min(layout.slot, ids.length - 1)
  const at = active ? ids.indexOf(active) : -1
  if (at >= 0) slot = at
  else if (active) ids[slot] = active
  const next = { ids, slot }
  return same(next, layout) ? layout : next
}

/** The session to put beside the others: one that needs the operator, then one at work,
 * then one with news, then the first. Empty when none is left. */
export function partner(tabs: Tab[], shown: string[]): string {
  const left = tabs.filter(tab => !shown.includes(tab.id))
  const pick =
    left.find(tab => tab.state === 'needs_you') ??
    left.find(tab => tab.state === 'working') ??
    left.find(tab => tab.unread) ??
    left[0]
  return pick?.id ?? ''
}

/** Turns the split on with the session in front and a partner, or off. */
export function toggled(layout: Layout, tabs: Tab[], active: string | null): Layout {
  if (layout.ids.length) return OFF
  const first = active ?? tabs[0]?.id ?? ''
  return { ids: [first, partner(tabs, [first])], slot: 0 }
}

export function added(layout: Layout, tabs: Tab[]): Layout {
  if (!layout.ids.length || layout.ids.length >= MOST) return layout
  return { ids: [...layout.ids, partner(tabs, layout.ids)], slot: layout.ids.length }
}

/** A session opened beside the ones in view: in an empty pane, a new pane, or the pane that
 * has not the focus when all are taken. With no split, beside the one in front. */
export function beside(layout: Layout, id: string, active: string | null): Layout {
  if (!layout.ids.length) return { ids: [active ?? '', id], slot: 1 }
  const at = layout.ids.indexOf(id)
  if (at >= 0) return { ids: layout.ids, slot: at }
  const empty = layout.ids.indexOf('')
  if (empty >= 0) return { ids: layout.ids.map((each, i) => (i === empty ? id : each)), slot: empty }
  if (layout.ids.length < MOST) return { ids: [...layout.ids, id], slot: layout.ids.length }
  const other = layout.ids.map((_, i) => i).filter(i => i !== layout.slot).at(-1) ?? 0
  return { ids: layout.ids.map((each, i) => (i === other ? id : each)), slot: other }
}

/** Without pane `i`; with one left, no split. The focus stays on the same session, or moves
 * to the pane that took the place of the one closed. */
export function without(layout: Layout, i: number): Layout {
  const ids = layout.ids.filter((_, at) => at !== i)
  if (ids.length < 2) return OFF
  const slot = i < layout.slot ? layout.slot - 1 : layout.slot
  return { ids, slot: Math.min(slot, ids.length - 1) }
}

export type Zone = 'before' | 'after' | 'replace'

/** What dropping session `id` on pane `slot` makes. `before` and `after` put it in a pane
 * beside that one (a session already in view moves; when all panes are taken, it takes the
 * place of that pane); `replace` gives the pane to it, and a session in view swaps places.
 * With no split, the one in front is the only pane. */
export function dropped(layout: Layout, id: string, slot: number, zone: Zone, active: string | null): Layout {
  const base = layout.ids.length ? layout : { ids: active ? [active] : [], slot: 0 }
  if (slot < 0 || slot >= base.ids.length || !id) return layout
  const from = base.ids.indexOf(id)
  if (from === slot) return layout // on itself
  const ids = [...base.ids]
  if (zone === 'replace') {
    if (!layout.ids.length) return OFF // the session just comes forward
    if (from >= 0) [ids[from], ids[slot]] = [ids[slot], ids[from]]
    else ids[slot] = id
    return { ids, slot: ids.indexOf(id) }
  }
  if (from < 0 && ids.length >= MOST) {
    ids[slot] = id
    return { ids, slot }
  }
  let target = slot
  if (from >= 0) {
    ids.splice(from, 1)
    if (from < slot) target -= 1
  }
  ids.splice(zone === 'before' ? target : target + 1, 0, id)
  return { ids, slot: ids.indexOf(id) }
}
