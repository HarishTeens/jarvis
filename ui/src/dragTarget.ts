import type { Zone } from './layout'

export type Target = { slot: number; zone: Zone; hint: { left: number; top: number; width: number; height: number } }
const EDGE = 0.3 // the share of a pane at each side that means "beside it"

/** The pane under the pointer, and what dropping there does. Panes carry data-pane (their
 * slot); with no split, the one chat is pane 0. */
export function targetAt(x: number, y: number): Target | null {
  for (const pane of Array.from(document.querySelectorAll<HTMLElement>('[data-pane]'))) {
    const box = pane.getBoundingClientRect()
    if (x < box.left || x > box.right || y < box.top || y > box.bottom) continue
    const across = (x - box.left) / box.width
    const zone: Zone = across < EDGE ? 'before' : across > 1 - EDGE ? 'after' : 'replace'
    const half = box.width / 2
    const hint =
      zone === 'replace'
        ? { left: box.left, top: box.top, width: box.width, height: box.height }
        : { left: zone === 'before' ? box.left : box.left + half, top: box.top, width: half, height: box.height }
    return { slot: Number(pane.dataset.pane), zone, hint }
  }
  return null
}
