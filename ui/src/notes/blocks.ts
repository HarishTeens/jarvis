// A note is a list of blocks. These are the rules of editing them, with no screen.

export const KINDS = ['text', 'h1', 'h2', 'h3', 'bullet', 'number', 'code'] as const
export type Kind = (typeof KINDS)[number]
export type Block = { id: string; kind: Kind; text: string }

/** Blocks after an edit, and where the cursor goes. */
export type Edit = { blocks: Block[]; focus: string; caret: number }

export const newId = () => crypto.randomUUID()
export const block = (kind: Kind = 'text', text = ''): Block => ({ id: newId(), kind, text })

/** Stored blocks as the editor needs them: at least one, each of a known kind. */
export function tidy(stored: unknown[]): Block[] {
  const blocks = stored.flatMap(each => {
    const one = each as Partial<Block> | null
    if (!one || typeof one.text !== 'string') return []
    const kind = KINDS.includes(one.kind as Kind) ? (one.kind as Kind) : 'text'
    return [{ id: typeof one.id === 'string' ? one.id : newId(), kind, text: one.text }]
  })
  return blocks.length ? blocks : [block()]
}

const PREFIXES: [RegExp, Kind][] = [
  [/^# /, 'h1'],
  [/^## /, 'h2'],
  [/^### /, 'h3'],
  [/^[-*] /, 'bullet'],
  [/^1[.)] /, 'number'],
  [/^```/, 'code'],
]

/** A text block that now starts as Markdown does becomes that kind, without the mark. */
export function shortcut(one: Block, text: string): Block {
  if (one.kind === 'text') {
    for (const [mark, kind] of PREFIXES) {
      // only as the mark is typed: text that already began so stays as it is
      if (mark.test(text) && !mark.test(one.text)) return { ...one, kind, text: text.replace(mark, '') }
    }
  }
  return { ...one, text }
}

const isList = (kind: Kind) => kind === 'bullet' || kind === 'number'

/** Enter, with the cursor or a selection from `start` to `end`. */
export function enter(blocks: Block[], id: string, start: number, end = start): Edit {
  const at = blocks.findIndex(b => b.id === id)
  const one = blocks[at]
  if (isList(one.kind) && !one.text) return turn(blocks, id, 'text') // ends the list
  const next = block(isList(one.kind) ? one.kind : 'text', one.text.slice(end))
  const kept = { ...one, text: one.text.slice(0, start) }
  return { blocks: [...blocks.slice(0, at), kept, next, ...blocks.slice(at + 1)], focus: next.id, caret: 0 }
}

/** A new text block after one, as when the cursor leaves a code block. */
export function after(blocks: Block[], id: string): Edit {
  const at = blocks.findIndex(b => b.id === id)
  const next = block()
  return { blocks: [...blocks.slice(0, at + 1), next, ...blocks.slice(at + 1)], focus: next.id, caret: 0 }
}

/** Backspace with the cursor at the start. Null: nothing to do. */
export function backspace(blocks: Block[], id: string): Edit | null {
  const at = blocks.findIndex(b => b.id === id)
  const one = blocks[at]
  // first the block loses its kind; code with text keeps it, so no code turns into prose
  if (one.kind !== 'text' && (one.kind !== 'code' || !one.text)) return turn(blocks, id, 'text')
  if (one.kind === 'code' || at === 0) {
    if (one.text || at > 0 || blocks.length === 1) return null
    return { blocks: blocks.slice(1), focus: blocks[1].id, caret: 0 }
  }
  const before = blocks[at - 1]
  const joined = { ...before, text: before.text + one.text }
  return {
    blocks: [...blocks.slice(0, at - 1), joined, ...blocks.slice(at + 1)],
    focus: before.id,
    caret: before.text.length,
  }
}

export function turn(blocks: Block[], id: string, kind: Kind): Edit {
  const changed = blocks.map(b => (b.id === id ? { ...b, kind } : b))
  return { blocks: changed, focus: id, caret: blocks.find(b => b.id === id)?.text.length ?? 0 }
}

/** The number each numbered block shows: they count up while they follow each other. */
export function numbers(blocks: Block[]): number[] {
  let count = 0
  return blocks.map(b => (count = b.kind === 'number' ? count + 1 : 0))
}

/** Pasted lines as blocks, read as Markdown: headings, lists and fenced code. */
export function parse(text: string): Block[] {
  const found: Block[] = []
  let code: string[] | null = null
  for (const line of text.replace(/\r\n?/g, '\n').split('\n')) {
    if (line.trimStart().startsWith('```')) {
      if (code) found.push(block('code', code.join('\n')))
      code = code ? null : []
    } else if (code) {
      code.push(line)
    } else if (line.trim()) {
      const numbered = /^\s*\d+[.)] /
      if (numbered.test(line)) found.push(block('number', line.replace(numbered, '')))
      else found.push(shortcut(block(), line.replace(/^\s+(?=[-*] )/, '')))
    }
  }
  if (code) found.push(block('code', code.join('\n')))
  return found
}

/** Several lines pasted into a block that is not code. */
export function paste(blocks: Block[], id: string, start: number, end: number, text: string): Edit {
  const at = blocks.findIndex(b => b.id === id)
  const one = blocks[at]
  const added = parse(text)
  if (!added.length) return { blocks, focus: id, caret: start }
  const head = one.text.slice(0, start)
  const tail = one.text.slice(end)
  // plain first words continue the block; any other pasted line is a block of its own
  const list = head ? [{ ...one, text: head }, ...added] : added
  if (head && added[0].kind === 'text') list.splice(0, 2, { ...one, text: head + added[0].text })
  const last = list[list.length - 1]
  const caret = last.text.length
  if (tail) list[list.length - 1] = { ...last, text: last.text + tail }
  return { blocks: [...blocks.slice(0, at), ...list, ...blocks.slice(at + 1)], focus: last.id, caret }
}

// Several whole blocks at once: from `from` to `to`, both included, in either order.

const span = (blocks: Block[], from: string, to: string): [number, number] => {
  const a = blocks.findIndex(b => b.id === from)
  const b = blocks.findIndex(each => each.id === to)
  return a < 0 || b < 0 ? [-1, -1] : [Math.min(a, b), Math.max(a, b)]
}

/** The selected blocks, in the order of the note; none when either end is gone. */
export function between(blocks: Block[], from: string, to: string): Block[] {
  const [first, last] = span(blocks, from, to)
  return first < 0 ? [] : blocks.slice(first, last + 1)
}

/** The blocks without the selected ones, and `added` in their place. */
export function replace(blocks: Block[], from: string, to: string, added: Block[] = []): Edit {
  const [first, last] = span(blocks, from, to)
  if (first < 0) return { blocks, focus: blocks[0].id, caret: 0 }
  const left = [...blocks.slice(0, first), ...added, ...blocks.slice(last + 1)]
  if (!left.length) left.push(block())
  // the cursor goes to the end of what was added, else to the start of what moved up
  const focus = added.at(-1) ?? left[Math.min(first, left.length - 1)]
  return { blocks: left, focus: focus.id, caret: added.length ? focus.text.length : 0 }
}

/** All selected blocks become one kind. For a list, each line is an item of its own; for
 * code, they become one block. Gives the ends of what is selected afterwards. */
export function turnAll(blocks: Block[], from: string, to: string, kind: Kind): { blocks: Block[]; from: string; to: string } {
  const chosen = between(blocks, from, to)
  if (!chosen.length) return { blocks, from, to }
  let made: Block[]
  if (kind === 'code') {
    made = [{ ...chosen[0], kind, text: chosen.map(b => b.text).join('\n') }]
  } else {
    made = chosen.flatMap(one => {
      // what is code keeps its lines together, unless a list is asked for
      if (!isList(kind)) return [{ ...one, kind }]
      const lines = one.text.split('\n').filter(line => line.trim())
      if (lines.length < 2) return [{ ...one, kind, text: lines[0] ?? '' }]
      return lines.map((text, i) => (i ? block(kind, text) : { ...one, kind, text }))
    })
    // empty lines between the others would be empty items of the list
    if (isList(kind) && made.some(b => b.text)) made = made.filter(b => b.text)
  }
  return { blocks: replace(blocks, from, to, made).blocks, from: made[0].id, to: made[made.length - 1].id }
}
