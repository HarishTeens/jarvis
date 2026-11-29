import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Chat } from './Chat'
import { Sidebar } from './Sidebar'
import './style.css'
import { useServer } from './useServer'

const BADGE = { idle: '', working: '●', needs_you: '!', failed: '✗' }

function App() {
  const { state, dispatch, send, online } = useServer()
  const active = state.tabs.find(t => t.id === state.active)
  const [canvas, setCanvas] = useState(false)
  const showChat = () => setCanvas(false)
  useEffect(showChat, [state.focused])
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
        {canvas ? (
          <p className="empty">The canvas is not built yet. Select a tab to return to its chat.</p>
        ) : active ? (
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
