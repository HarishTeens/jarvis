import { lazy, StrictMode, Suspense, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Chat } from './Chat'
import { Notes } from './notes/Notes'
import { Scratch } from './Scratch'
import { Sidebar } from './Sidebar'
import { Tabs } from './Tabs'
import './style.css'
import { useServer } from './useServer'

declare global {
  interface Window {
    EXCALIDRAW_ASSET_PATH?: string
  }
}
// set before Excalidraw loads: its fonts come from this server, not a CDN
window.EXCALIDRAW_ASSET_PATH = `${location.origin}/assets/`

// Excalidraw is large: it loads when the canvas first opens
const Canvas = lazy(() => import('./Canvas'))

function App() {
  const { state, dispatch, send, online, canvas: canvasEvents } = useServer()
  const active = state.tabs.find(t => t.id === state.active)
  const [canvas, setCanvas] = useState(false)
  const [notes, setNotes] = useState(false) // the notepad, in place of a chat or the canvas
  const [noted, setNoted] = useState(false) // once opened it stays, so unsaved text stays too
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
    <div className="app">
      <Sidebar
        state={state}
        dispatch={dispatch}
        send={send}
        online={online}
        onOpen={showChat}
      />
      <main>
        <nav>
          <Tabs
            tabs={state.tabs}
            active={state.active}
            onSelect={id => {
              dispatch({ type: 'select', id })
              showChat()
            }}
            onClose={tab => {
              if (tab.state === 'idle' || tab.state === 'failed' || confirm('Stop this worker and close the tab?'))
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
              setNoted(true)
            }}
          >
            Notes
          </button>
        </nav>
        {!online && <p className="failure">Connecting to the workspace server…</p>}
        {state.errors.map((error, i) => (
          <p key={i} className="failure" onClick={() => dispatch({ type: 'dismiss', index: i })}>
            {error} (click to dismiss)
          </p>
        ))}
        {noted && (
          <div className={notes ? 'notes-view' : 'notes-view hidden'}>
            <Notes />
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
        {canvas || notes ? null : active ? (
          <Chat key={active.id} tab={active} send={send} />
        ) : (
          <p className="empty">Open a session from the list, or start one with +.</p>
        )}
      </main>
    </div>
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
