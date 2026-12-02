import { useEffect, useRef, useState } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Card } from './Cards'
import { type Image, MOST, prepare, source } from './images'
import { Tasks } from './Tasks'
import type { Block, Tab } from './types'
import type { Send } from './useServer'

const NEAR_END_PX = 120

function Text({ text }: { text: string }) {
  return (
    <Markdown
      remarkPlugins={[remarkGfm]}
      components={{ a: props => <a href={props.href} target="_blank" rel="noreferrer">{props.children}</a> }}
    >
      {text}
    </Markdown>
  )
}

function Tool({ block }: { block: Extract<Block, { type: 'tool' }> }) {
  const input = (block.input ?? {}) as Record<string, unknown>
  const target = input.command ?? input.file_path ?? input.pattern ?? input.path ?? ''
  return (
    <details className={block.error ? 'tool error' : 'tool'}>
      <summary>
        {block.name} <code>{String(target).slice(0, 80)}</code>
        {block.result === undefined ? ' …' : block.error ? ' ✗' : ' ✓'}
      </summary>
      <pre>{JSON.stringify(block.input, null, 2)}</pre>
      {block.result !== undefined && <pre>{block.result}</pre>}
    </details>
  )
}

// unsent messages by tab: the view can move to another tab while the operator types
const unsent = new Map<string, string>()
const attached = new Map<string, Image[]>()

export function Chat({ tab, send }: { tab: Tab; send: Send }) {
  const [text, setText] = useState(() => unsent.get(tab.id) ?? '')
  useEffect(() => {
    unsent.set(tab.id, text)
  }, [tab.id, text])
  const [images, setImages] = useState(() => attached.get(tab.id) ?? [])
  useEffect(() => {
    attached.set(tab.id, images)
  }, [tab.id, images])
  const [problem, setProblem] = useState('')
  const picker = useRef<HTMLInputElement>(null)
  const attach = async (files: ArrayLike<File>) => {
    setProblem('')
    for (const file of Array.from(files)) {
      try {
        const image = await prepare(file)
        setImages(held => {
          if (held.length < MOST) return [...held, image]
          setProblem(`At most ${MOST} images with one message.`)
          return held
        })
      } catch {
        setProblem(`${file.name || 'That file'} is not an image this browser can read.`)
      }
    }
  }
  const takes = Boolean(tab.takes_images) && !tab.readonly
  const log = useRef<HTMLDivElement>(null)
  const follow = useRef(true)

  useEffect(() => {
    if (follow.current && log.current) log.current.scrollTop = log.current.scrollHeight
  }, [tab.messages, tab.draft, tab.asks])

  const submit = () => {
    if (!text.trim() && !images.length) return
    follow.current = true
    send({ type: 'send', id: tab.id, text, ...(images.length ? { images } : {}) })
    setText('')
    setImages([])
    setProblem('')
  }

  return (
    <section
      onDragOver={e => {
        if (e.dataTransfer.types.includes('Files')) e.preventDefault() // else the browser opens the file
      }}
      onDrop={e => {
        if (!e.dataTransfer.files.length) return
        e.preventDefault()
        if (takes) void attach(e.dataTransfer.files)
      }}
    >
      <header>
        <span>{tab.cwd}</span>
        <span>{tab.live ? 'worker running' : 'history'}</span>
      </header>
      <div
        className="log"
        ref={log}
        onScroll={e => {
          const box = e.currentTarget
          follow.current = box.scrollHeight - box.scrollTop - box.clientHeight < NEAR_END_PX
        }}
      >
        {tab.messages.map(message => (
          <article key={message.id} className={message.role}>
            {message.blocks.map((block, i) =>
              block.type === 'text' ? (
                <Text key={i} text={block.text} />
              ) : block.type === 'image' ? (
                <img key={i} className="sent-image" src={source(block)} alt="Attached" />
              ) : (
                <Tool key={block.id} block={block} />
              ),
            )}
            {message.delivery === 'queued' && (
              <div className="delivery" role="status">
                <span>Queued: Claude has not read it yet</span>
                <button
                  title="Stops what Claude is doing, so that it reads this at once"
                  onClick={() => send({ type: 'send_now', id: tab.id, message_id: message.id })}
                >
                  Send now
                </button>
              </div>
            )}
            {message.delivery === 'read' && <div className="delivery">✓ Picked up</div>}
            {message.delivery === 'dropped' && (
              <div className="delivery dropped">Not picked up: the session stopped. Send it again.</div>
            )}
          </article>
        ))}
        {tab.draft && (
          <article className="assistant">
            <Text text={tab.draft} />
          </article>
        )}
        {tab.asks.map(ask => (
          <Card key={ask.request_id} tab={tab.id} ask={ask} send={send} />
        ))}
        {tab.error && <p className="failure">{tab.error}</p>}
      </div>
      <Tasks tasks={tab.tasks ?? []} />
      {tab.readonly ? (
        <div className="readonly">
          This session is open in another process, so it is read-only here. Close it there, then open it again, or{' '}
          <button onClick={() => send({ type: 'fork', id: tab.id })}>continue in a copy</button>{' '}
          <button onClick={() => send({ type: 'open', id: tab.id })}>check again</button>
        </div>
      ) : (
        <>
        {(images.length > 0 || problem) && (
          <div className="attached">
            {images.map((image, i) => (
              <figure key={i}>
                <img src={source(image)} alt={`Image ${i + 1} to send`} />
                <button aria-label={`Remove image ${i + 1}`} onClick={() => {
                  setImages(images.filter((_, at) => at !== i))
                  setProblem('')
                }}>×</button>
              </figure>
            ))}
            {problem && <span className="failure" role="alert">{problem}</span>}
          </div>
        )}
        <footer>
          {takes && (
            <>
              <input
                ref={picker}
                type="file"
                accept="image/*"
                multiple
                hidden
                onChange={e => {
                  void attach(Array.from(e.target.files ?? []))
                  e.target.value = '' // the same file can be picked again
                }}
              />
              <button aria-label="Attach images" title="Attach images; you can also paste or drop them" onClick={() => picker.current?.click()}>
                + Image
              </button>
            </>
          )}
          <textarea
            value={text}
            placeholder={tab.state === 'working' ? 'Add to the running turn…' : 'Message this session…'}
            onChange={e => setText(e.target.value)}
            onPaste={e => {
              const files = Array.from(e.clipboardData.files).filter(f => f.type.startsWith('image/'))
              if (!takes || !files.length) return // text pastes as ever
              e.preventDefault()
              void attach(files)
            }}
            onKeyDown={e => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault()
                submit()
              }
            }}
          />
          <button onClick={submit}>Send</button>
          <button disabled={tab.state === 'idle' || !tab.live} onClick={() => send({ type: 'interrupt', id: tab.id })}>
            Stop
          </button>
        </footer>
        </>
      )}
    </section>
  )
}
