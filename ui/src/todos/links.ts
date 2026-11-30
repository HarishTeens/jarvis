// The links in the text of a to-do.

export type Part = { text: string; href?: string }

const LINK = /\b(?:https?:\/\/|www\.)[^\s<>"']+/gi

/** A link as it ends: without the full stop or bracket of the sentence around it. */
function trimmed(found: string): string {
  let link = found
  for (;;) {
    const last = link.slice(-1)
    const pair = { ')': '(', ']': '[', '}': '{' }[last]
    const unmatched = pair !== undefined && link.split(last).length > link.split(pair).length
    if (!/[.,;:!?*]/.test(last) && !unmatched) return link
    link = link.slice(0, -1)
  }
}

/** The text cut into plain parts and links. Only web addresses become links, so no other
 * kind of address can be opened by a click. */
export function parts(text: string): Part[] {
  const out: Part[] = []
  let done = 0
  for (const match of text.matchAll(LINK)) {
    const link = trimmed(match[0])
    const href = /^www\./i.test(link) ? `https://${link}` : link
    if (!URL.canParse(href) || !new URL(href).hostname) continue
    if (match.index > done) out.push({ text: text.slice(done, match.index) })
    out.push({ text: link, href })
    done = match.index + link.length
  }
  if (done < text.length) out.push({ text: text.slice(done) })
  return out
}

export const hasLink = (text: string) => parts(text).some(p => p.href)
