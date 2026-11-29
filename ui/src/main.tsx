import { lazy, StrictMode, Suspense, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Chat } from './Chat'
import { Scratch } from './Scratch'
import { Sidebar } from './Sidebar'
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

const BADGE = { idle: '', working: '●', needs_you: '!', failed: '✗' }

function App() {
  const { state, dispatch, send, online, canvas: canvasEvents } = useServer()
  const active = state.tabs.find(t => t.id === state.active)
  const [canvas, setCanvas] = useState(false)
  const showChat = () => setCanvas(false)
  const [pad, setPad] = useState(false) // in the canvas view, the scratchpad instead
  useEffect(showChat, [state.focused])
  // once opened the canvas stays mounted, so the agent can draw while a chat shows
  const [used, setUsed] = useState(false)
  useEffect(() => {
    if (!state.canvasShown) return
    setCanvas(true)
    setPad(false)
  }, [state.canvasShown])
  useEffect(() => {
    if (!state.scratch.shown) return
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
        canvas={canvas}
        onCanvas={() => setCanvas(!canvas)}
        onOpen={showChat}
      />
      <main>
        <nav>
          {state.tabs.map(tab => (
            <span key={tab.id} className={`tab ${tab.id === state.active ? 'on' : ''} ${tab.state}`}>
              <button
                onClick={() => {
                  dispatch({ type: 'select', id: tab.id })
                  showChat()
                }}
                title={`${tab.title}\n${tab.cwd}`}
              >
                <span>{tab.title}</span> <b>{BADGE[tab.state] || (tab.unread ? '○' : '')}</b>
              </button>
              <button
                aria-label={`Close ${tab.title}`}
                onClick={() => {
                  if (tab.state === 'idle' || tab.state === 'failed' || confirm('Stop this worker and close the tab?'))
                    send({ type: 'close', id: tab.id })
                }}
              >
                ×
              </button>
            </span>
          ))}
          <button className="stop-all" onClick={() => send({ type: 'stop_all' })}>Stop all</button>
        </nav>
        {!online && <p className="failure">Connecting to the workspace server…</p>}
        {state.errors.map((error, i) => (
          <p key={i} className="failure" onClick={() => dispatch({ type: 'dismiss', index: i })}>
            {error} (click to dismiss)
          </p>
        ))}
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
        {canvas ? null : active ? (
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
