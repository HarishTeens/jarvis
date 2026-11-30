import { useEffect, useState } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { DataTable } from './table/DataTable'
import type { ScratchItem } from './types'

// nothing in the frame may load or run: no script, no network, no form
const FRAME_POLICY = "default-src 'none'; style-src 'unsafe-inline'; img-src data:"

/** Untrusted HTML or SVG in a frame with no scripts and no access to this page. */
function Frame({ title, body }: { title: string; body: string }) {
  const page = `<!doctype html><meta http-equiv="Content-Security-Policy" content="${FRAME_POLICY}"><style>body{margin:12px;font:14px/1.5 system-ui,sans-serif;background:#fff;color:#111}svg{max-width:100%;height:auto}</style>${body}`
  return <iframe className="pad-frame" title={title} sandbox="" srcDoc={page} />
}

let drawings = 0

function Mermaid({ title, source }: { title: string; source: string }) {
  const [drawn, setDrawn] = useState<{ svg?: string; problem?: string }>({})
  useEffect(() => {
    let over = false
    setDrawn({})
    // large: it loads with the first diagram
    import('mermaid')
      .then(async ({ default: mermaid }) => {
        mermaid.initialize({ startOnLoad: false, securityLevel: 'strict', suppressErrorRendering: true, htmlLabels: false, fontFamily: 'system-ui, sans-serif' })
        const { svg } = await mermaid.render(`pad-diagram-${++drawings}`, source)
        if (!over) setDrawn({ svg })
      })
      .catch(error => !over && setDrawn({ problem: String(error).slice(0, 300) }))
    return () => {
      over = true
    }
  }, [source])
  if (drawn.problem) {
    return (
      <>
        <p className="failure">The diagram could not be drawn: {drawn.problem}</p>
        <pre>{source}</pre>
      </>
    )
  }
  return drawn.svg ? <Frame title={title} body={drawn.svg} /> : <p className="empty">Drawing…</p>
}

type Props = { items: ScratchItem[]; current: string; onSelect: (id: string) => void }

export function Scratch({ items, current, onSelect }: Props) {
  const item = items.find(i => i.id === current) ?? items.at(-1)
  const [older, setOlder] = useState(0) // 0 is the newest version
  useEffect(() => setOlder(0), [item?.id, item?.versions.at(-1)?.at])
  if (!item) return <p className="empty">Nothing here yet. Ask Jarvis to show you something.</p>
  const index = Math.max(0, item.versions.length - 1 - older)
  const shown = item.versions[index]!
  return (
    <div className="pad">
      <div className="boards">
        <label>
          Item{' '}
          <select value={item.id} onChange={e => onSelect(e.target.value)}>
            {[...items].reverse().map(i => (
              <option key={i.id} value={i.id}>{i.versions.at(-1)!.title}</option>
            ))}
          </select>
        </label>
        {item.versions.length > 1 && (
          <label>
            Version{' '}
            <select value={older} onChange={e => setOlder(Number(e.target.value))}>
              {item.versions.map((_, i) => (
                <option key={i} value={i}>
                  {i === 0 ? 'Latest' : new Date(item.versions[item.versions.length - 1 - i]!.at * 1000).toLocaleTimeString()}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      {shown.kind === 'markdown' ? (
        <div className="pad-text">
          <Markdown
            remarkPlugins={[remarkGfm]}
            components={{
              a: props => <a href={props.href} target="_blank" rel="noreferrer">{props.children}</a>,
              // a picture would load from wherever the text says
              img: props => <span>[picture: {props.alt}]</span>,
            }}
          >
            {shown.content}
          </Markdown>
        </div>
      ) : shown.kind === 'table' ? (
        <DataTable key={item.id} item={item.id} title={shown.title} content={shown.content} />
      ) : shown.kind === 'mermaid' ? (
        <Mermaid key={`${item.id}-${index}`} title={shown.title} source={shown.content} />
      ) : (
        <Frame title={shown.title} body={shown.content} />
      )}
    </div>
  )
}
