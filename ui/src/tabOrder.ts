// The order the operator gave the tabs. It is kept in this browser, with the ids of closed
// tabs, so a session that opens again takes its old place.

const KEPT = 200

/** The tabs in the saved order. Those with no saved place follow, as they were. */
export function ordered<T extends { id: string }>(tabs: T[], order: string[]): T[] {
  const place = (tab: T) => {
    const at = order.indexOf(tab.id)
    return at < 0 ? order.length : at
  }
  return [...tabs].sort((a, b) => place(a) - place(b))
}

/** The order after tab `id` moves to just before or after tab `target`. `shown` has the
 * ids of the open tabs as they are on screen. */
export function moved(order: string[], shown: string[], id: string, target: string, after: boolean): string[] {
  if (id === target || !shown.includes(id) || !shown.includes(target)) return order
  const all = [...order, ...shown.filter(one => !order.includes(one))].filter(one => one !== id)
  all.splice(all.indexOf(target) + (after ? 1 : 0), 0, id)
  // past the limit, the ids of closed tabs go first
  let spare = all.length - KEPT
  return all.filter(one => shown.includes(one) || spare-- <= 0)
}
