import { lazy, StrictMode, Suspense, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Chat } from './Chat'
import { Resizer, useWidth } from './Resizer'
import { Notes } from './notes/Notes'
import { Scratch } from './Scratch'
import { Split } from './Split'
import type { Target } from './dragTarget'
import { added, beside, dropped, fit, loadLayout, MOST, saveLayout, toggled, without } from './layout'
import { Sidebar } from './Sidebar'
import { Tabs } from './Tabs'
import { Alerts } from './todos/Alerts'
import { useScreen } from './useScreen'
import { SideTodos } from './todos/SideTodos'
import { useSharedNotes } from './notes/useSharedNotes'
import './style.css'
import { useServer } from './useServer'

declare global {
  interface Window {
    EXCALIDRAW_ASSET_PATH?: string
  }
}
// set before Excalidraw loads: its fonts come from this server, not a CDN
window.EXCALIDRAW_ASSET_PATH = `${location.origin}/assets/`

// the left pane takes at most this share of the window
const LEFT = { initial: 320, min: 220, max: () => window.innerWidth * 0.45 }

// Excalidraw is large: it loads when the canvas first opens
const Canvas = lazy(() => import('./Canvas'))

function App() {
  const { state, dispatch, send, online, canvas: canvasEvents } = useServer()
  const active = state.tabs.find(t => t.id === state.active)
  const left = useWidth('jarvis.leftWidth', LEFT)
  const [canvas, setCanvas] = useState(false)
  const [notes, setNotes] = useState(false) // the notepad, in place of a chat or the canvas
  const [todos, setTodos] = useState(false) // the to-dos beside a chat: closed until asked for
  const [layout, setLayout] = useState(loadLayout) // sessions side by side; none when off
  const view = fit(layout, state.tabs.map(t => t.id), state.active) // closed ones gone, the one in front in
  useEffect(() => {
    if (view !== layout) setLayout(view)
    saveLayout(view)
  }, [view, layout])
  const [hover, setHover] = useState<Target | null>(null) // where a dragged session would go
  // a session dragged onto a chat: beside it, in place of it, or moved from another pane
  const aside = (id: string, target: Target | null, drop: boolean) => {
    setHover(drop ? null : target)
    if (!drop || !target) return
    setLayout(dropped(view, id, target.slot, target.zone, state.active))
    dispatch({ type: 'select', id })
    showChat()
  }
  const viewed = view.ids.join()
  useEffect(() => {
    if (viewed) dispatch({ type: 'seen', ids: viewed.split(',') }) // what is in view is read
  }, [viewed, state.tabs, dispatch])
  // the present names of the sessions, for their notes and to-dos
  const titles = new Map([...(state.sessions ?? []), ...state.tabs].map(s => [s.id, s.title]))
  useSharedNotes(online, titles, send) // so that Jarvis can read them and send them on
  useScreen(online && state.screenWanted, active?.id ?? '', canvas ? 'canvas' : notes ? 'notes' : 'chat', send)
  const showChat = () => {
    setCanvas(false)
    setNotes(false)
  }
  const [pad, setPad] = useState(false) // in the canvas view, the scratchpad instead
  useEffect(showChat, [state.focused])
  // once opened the canvas stays mounted, so the agent can draw while a chat shows
  const [used, setUsed] = useState(false)
  useEffect(() => {
    if (!state.canvasShown) return
    setNotes(false)
    setCanvas(true)
    setPad(false)
  }, [state.canvasShown])
  useEffect(() => {
    if (!state.scratch.shown) return
    setNotes(false)
    setCanvas(true)
    setPad(true)
  }, [state.scratch.shown])
  useEffect(() => {
    if (canvas && pad && state.scratch.fresh) dispatch({ type: 'scratch_seen' })
  }, [canvas, pad, state.scratch.fresh, dispatch])
  useEffect(() => {
    if (canvas) setUsed(true)
  }, [canvas])
  return (
    <div className="app" style={{ gridTemplateColumns: `${left.width}px auto minmax(0, 1fr)` }}>
      <Sidebar
        state={state}
        dispatch={dispatch}
        send={send}
        online={online}
        onOpen={showChat}
      />
      <Resizer label="Width of the left pane" pane="left" size={left} />
      <main>
        <nav>
          <Tabs
            tabs={state.tabs}
            active={state.active}
            inView={view.ids}
            onAside={aside}
            onSelect={(id, aside) => {
              if (aside) setLayout(beside(view, id, state.active))
              dispatch({ type: 'select', id })
              showChat()
            }}
            onClose={tab => {
              if (
                ((tab.state === 'idle' || tab.state === 'failed') && !tab.tasks?.length) ||
                confirm('Stop this worker, and anything it runs in the background, and close the tab?')
              )
                send({ type: 'close', id: tab.id })
            }}
          />
          <button
            className={`canvas-toggle ${canvas ? 'on' : ''}`}
            aria-pressed={canvas}
            onClick={() => {
              setNotes(false)
              setCanvas(!canvas)
            }}
          >
            Canvas
          </button>
          <button
            className={`notes-toggle ${notes ? 'on' : ''}`}
            aria-pressed={notes}
            onClick={() => {
              setNotes(!notes)
              setCanvas(false)
            }}
          >
            Notes
          </button>
          <button
            className={`split-toggle ${view.ids.length ? 'on' : ''}`}
            aria-pressed={view.ids.length > 0}
            title="Show sessions side by side. Shift+click a tab to open it beside the others."
            onClick={() => {
              setLayout(toggled(view, state.tabs, state.active))
              showChat()
            }}
          >
            Split
          </button>
          {view.ids.length > 0 && view.ids.length < MOST && (
            <button className="split-toggle" aria-label="Add a pane" title="Add a pane" onClick={() => setLayout(added(view, state.tabs))}>
              +
            </button>
          )}
        </nav>
        {!online && <p className="failure">Connecting to the workspace server…</p>}
        <Alerts titles={titles} />
        {state.errors.map((error, i) => (
          <p key={i} className="failure" onClick={() => dispatch({ type: 'dismiss', index: i })}>
            {error} (click to dismiss)
          </p>
        ))}
        {notes && (
          <div className="notes-view">
            <Notes titles={titles} />
          </div>
        )}
        {canvas && (
          <div className="views">
            <button className={pad ? '' : 'on'} aria-pressed={!pad} onClick={() => setPad(false)}>Canvas</button>
            <button className={pad ? 'on' : ''} aria-pressed={pad} onClick={() => setPad(true)}>
              Scratchpad {state.scratch.fresh && !pad ? '○' : ''}
            </button>
          </div>
        )}
        {canvas && pad && (
          <Scratch
            items={state.scratch.items}
            current={state.scratch.current}
            onSelect={id => dispatch({ type: 'scratch_select', id })}
          />
        )}
        {used && (
          <div className={canvas && !pad ? 'canvas' : 'canvas hidden'}>
            <Suspense fallback={<p className="empty">Loading the canvas…</p>}>
              <Canvas events={canvasEvents} send={send} online={online} />
            </Suspense>
          </div>
        )}
        {canvas || notes ? null : view.ids.length ? (
          <Split
            layout={view}
            tabs={state.tabs}
            send={send}
            onFocus={(slot, id) => {
              setLayout({ ...view, slot })
              dispatch({ type: 'select', id })
            }}
            onAside={aside}
            onClose={slot => {
              const next = without(view, slot)
              setLayout(next)
              const stays = next.ids[next.slot]
              if (stays) dispatch({ type: 'select', id: stays })
            }}
          />
        ) : active ? (
          <div className="work">
            <div className="work-main" data-pane={0}>
              <Chat key={active.id} tab={active} send={send} />
            </div>
            <SideTodos session={{ id: active.id, title: active.title }} open={todos} onToggle={setTodos} />
          </div>
        ) : (
          <p className="empty">Open a session from the list, or start one with +.</p>
        )}
      </main>
      {hover && <div className={`drop-hint ${hover.zone}`} style={hover.hint} aria-hidden="true" />}
    </div>
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
