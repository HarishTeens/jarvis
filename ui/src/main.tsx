import { lazy, StrictMode, Suspense, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Chat } from './Chat'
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
  useEffect(showChat, [state.focused])
  // once opened the canvas stays mounted, so the agent can draw while a chat shows
  const [used, setUsed] = useState(false)
  useEffect(() => {
    if (state.canvasShown) setCanvas(true)
  }, [state.canvasShown])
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
        {used && (
          <div className={canvas ? 'canvas' : 'canvas hidden'}>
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
