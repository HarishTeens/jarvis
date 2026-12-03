// Selecting several whole blocks of a note: each block is a text field of its own, and the
// browser's selection cannot run from one field into another.

import { type ClipboardEvent, type KeyboardEvent, type MouseEvent, useEffect, useRef, useState } from 'react'
import * as rules from './blocks'
import type { Block, Kind } from './blocks'
import { markdown } from './markdown'

type Range = { from: string; to: string }
type Props = {
  blocks: Block[]
  change: (blocks: Block[]) => void
  focus: (id: string, caret: number) => void // puts the cursor back into a block
}

const blockAt = (x: number, y: number) =>
  document.elementFromPoint(x, y)?.closest<HTMLElement>('[data-block]')?.dataset.block

export function useSelection({ blocks, change, focus }: Props) {
  const [range, setRange] = useState<Range | null>(null)
  const sheet = useRef<HTMLDivElement>(null)
  const dragFrom = useRef<string | null>(null)
  const before = useRef<Block[] | null>(null) // as it was before the last change of several
  const chosen = range ? rules.between(blocks, range.from, range.to) : []
  const selected = new Set(chosen.map(b => b.id))

  // the keys of a selection go to the sheet, not into one of its fields
  useEffect(() => {
    if (range && document.activeElement !== sheet.current) {
      getSelection()?.removeAllRanges()
      sheet.current?.focus({ preventScroll: true })
    }
  }, [range])

  useEffect(() => {
    const move = (event: globalThis.MouseEvent) => {
      const from = dragFrom.current
      if (!from || !(event.buttons & 1)) return
      const to = blockAt(event.clientX, event.clientY)
      if (!to) return
      // within one block, the browser selects its words as ever
      setRange(held => (to !== from || held ? { from, to } : held))
    }
    const up = () => {
      dragFrom.current = null
    }
    window.addEventListener('mousemove', move)
    window.addEventListener('mouseup', up)
    return () => {
      window.removeEventListener('mousemove', move)
      window.removeEventListener('mouseup', up)
    }
  }, [])

  const mutate = (next: Block[]) => {
    before.current = blocks
    change(next)
  }
  const leave = (id: string, caret: number) => {
    setRange(null)
    focus(id, caret)
  }
  const swap = (added: Block[]) => {
    if (!range) return
    const edit = rules.replace(blocks, range.from, range.to, added)
    mutate(edit.blocks)
    leave(edit.focus, edit.caret)
  }
  const undo = () => {
    const old = before.current
    if (!old) return false
    before.current = null
    change(old)
    leave(old[0].id, 0)
    return true
  }

  /** Mouse down on a block. With Shift, from the block with the cursor to this one. */
  const down = (event: MouseEvent, id: string, cursor: string) => {
    if (event.button !== 0) return
    const anchor = range?.from ?? cursor
    if (event.shiftKey && (range || anchor !== id)) {
      event.preventDefault()
      setRange({ from: anchor, to: id })
      return
    }
    setRange(null)
    dragFrom.current = id
  }

  /** A key in a block's own field. True: it began a selection of blocks, or undid one. */
  const fromField = (event: KeyboardEvent<HTMLTextAreaElement>, index: number): boolean => {
    const field = event.currentTarget
    const { selectionStart: start, selectionEnd: end, value } = field
    const command = event.metaKey || event.ctrlKey
    const id = blocks[index].id
    if (command && event.key.toLowerCase() === 'z' && !event.shiftKey && before.current) {
      event.preventDefault()
      return undo()
    }
    // a second "select all", or one on an empty line, takes every block
    if (command && event.key.toLowerCase() === 'a' && start === 0 && end === value.length) {
      event.preventDefault()
      setRange({ from: blocks[0].id, to: blocks[blocks.length - 1].id })
      return true
    }
    const next = event.key === 'ArrowUp' && start === 0 ? index - 1 : event.key === 'ArrowDown' && end === value.length ? index + 1 : -1
    if (event.shiftKey && !command && next >= 0 && next < blocks.length) {
      event.preventDefault()
      setRange({ from: id, to: blocks[next].id })
      return true
    }
    return false
  }

  const keys = (event: KeyboardEvent) => {
    if (!range || event.target !== sheet.current) return
    const command = event.metaKey || event.ctrlKey
    const key = event.key
    if (key === 'Backspace' || key === 'Delete') {
      event.preventDefault()
      swap([])
    } else if (key === 'Escape' || key === 'Enter') {
      event.preventDefault()
      leave(range.to, 0)
    } else if (key === 'ArrowUp' || key === 'ArrowDown') {
      event.preventDefault()
      const at = blocks.findIndex(b => b.id === range.to)
      const next = blocks[Math.max(0, Math.min(blocks.length - 1, at + (key === 'ArrowUp' ? -1 : 1)))]
      if (event.shiftKey) setRange({ from: range.from, to: next.id })
      else leave(next.id, 0)
    } else if (command && key.toLowerCase() === 'a') {
      event.preventDefault()
      setRange({ from: blocks[0].id, to: blocks[blocks.length - 1].id })
    } else if (command && key.toLowerCase() === 'z' && !event.shiftKey) {
      event.preventDefault()
      undo()
    } else if (!command && !event.altKey && key.length === 1) {
      event.preventDefault()
      swap([rules.block('text', key)]) // typing takes the place of what is selected
    }
  }

  const copy = (event: ClipboardEvent) => {
    if (!range || event.target !== sheet.current) return false
    event.preventDefault()
    event.clipboardData.setData('text/plain', markdown(chosen))
    return true
  }
  const cut = (event: ClipboardEvent) => {
    if (copy(event)) swap([])
  }
  const paste = (event: ClipboardEvent) => {
    if (!range || event.target !== sheet.current) return
    event.preventDefault()
    const added = rules.parse(event.clipboardData.getData('text/plain'))
    if (added.length) swap(added)
  }

  /** The toolbar, while blocks are selected: they all become that kind. */
  const turn = (kind: Kind) => {
    if (!range) return false
    const made = rules.turnAll(blocks, range.from, range.to, kind)
    mutate(made.blocks)
    setRange({ from: made.from, to: made.to })
    return true
  }

  return {
    selected,
    sheet,
    down,
    fromField,
    turn,
    /** Typing in a block ends what could be undone here: the field has its own undo then. */
    typed: () => {
      before.current = null
    },
    handlers: { onKeyDown: keys, onCopy: (e: ClipboardEvent) => void copy(e), onCut: cut, onPaste: paste },
  }
}
