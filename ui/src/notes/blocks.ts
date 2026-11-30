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
