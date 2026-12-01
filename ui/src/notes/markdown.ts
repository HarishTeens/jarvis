// A note as Markdown text, and the notes as the server gets them, so that Jarvis can read
// them and hand them to a session.

import { type Block, numbers } from './blocks'
import type { Note } from './store'

const MARK: Partial<Record<Block['kind'], string>> = { h1: '# ', h2: '## ', h3: '### ', bullet: '- ' }

export function markdown(blocks: Block[]): string {
  const counted = numbers(blocks)
  const lines = blocks.map((b, i) => {
    if (b.kind === 'code') {
      // a fence longer than any run of backticks in the code closes only where it should
      const longest = Math.max(2, ...(b.text.match(/`+/g) ?? []).map(run => run.length))
      const fence = '`'.repeat(longest + 1)
      return `${fence}\n${b.text}\n${fence}`
    }
    return b.kind === 'number' ? `${counted[i]}. ${b.text}` : `${MARK[b.kind] ?? ''}${b.text}`
  })
  const isList = (i: number) => blocks[i]?.kind === 'bullet' || blocks[i]?.kind === 'number'
  // the items of a list stand together; other blocks have a blank line between them
  return lines.reduce((all, line, i) => (i === 0 ? line : `${all}${isList(i) && isList(i - 1) ? '\n' : '\n\n'}${line}`), '').trim()
}

export function shared(notes: Note[], titles: ReadonlyMap<string, string>) {
  return notes.map(note => ({
    id: note.id,
    title: note.title,
    text: markdown(note.blocks),
    session: note.session?.id ?? '',
    session_title: note.session ? titles.get(note.session.id) || note.session.title : '',
    updated: note.updated,
  }))
}
