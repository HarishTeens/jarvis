import { type Dispatch, useCallback, useEffect, useState } from 'react'
import { Agent } from './Agent'
import { grouped } from './groups'
import type { Action, State } from './state'
import type { Send } from './useServer'

type Props = {
  state: State
  dispatch: Dispatch<Action>
  send: Send
  online: boolean
  canvas: boolean
  onCanvas: () => void
  onOpen: () => void
}

export function Sidebar(props: Props) {
  return (
    <aside>
      <Agent
        agent={props.state.agent}
        activity={props.state.activity}
        send={props.send}
        online={props.online}
        canvas={props.canvas}
        onCanvas={props.onCanvas}
      />
      <Sessions {...props} />
    </aside>
  )
}

function Sessions({ state, dispatch, send, online, onOpen }: Props) {
  const [automated, setAutomated] = useState(false)
  const [adding, setAdding] = useState(false)
  const [folder, setFolder] = useState('')
  const [toggled, setToggled] = useState<Record<string, boolean>>({})

  const list = useCallback(() => {
    const key = `${automated}:${Date.now()}`
    dispatch({ type: 'listing', key })
    send({ type: 'list', automated, key })
  }, [automated, dispatch, send])

  // a finished turn moves its session to the top
  const turns = state.turns
  useEffect(() => {
    if (online) list()
  }, [online, turns, list])

  return (
    <div className="sessions">
      <div className="heading">
        <span>SESSIONS</span>
        <button title="New session" aria-label="New session" onClick={() => setAdding(!adding)}>+</button>
        <button title="Refresh" aria-label="Refresh" onClick={list}>↻</button>
      </div>
      {adding && (
        <form
          onSubmit={event => {
            event.preventDefault()
            if (!folder.trim()) return
            send({ type: 'new', folder: folder.trim() })
            onOpen()
          }}
        >
          <input autoFocus value={folder} onChange={e => setFolder(e.target.value)} placeholder="Project folder path" />
        </form>
      )}
      <div className="rows">
        {state.sessions === null && <p className="note">Loading…</p>}
        {state.sessions?.length === 0 && <p className="note">No sessions yet.</p>}
        {grouped(state.sessions ?? []).map(group => {
          const open = toggled[group.label] ?? group.label !== 'Over a month ago'
          return (
            <div key={group.label}>
              <button
                className="group"
                aria-expanded={open}
                onClick={() => setToggled({ ...toggled, [group.label]: !open })}
              >
                {open ? '⌄' : '›'} {group.label} <small>{group.rows.length}</small>
              </button>
              {open &&
                group.rows.map(row => {
                  const tab = state.tabs.find(t => t.id === row.id)
                  const used = new Date(row.last * 1000).toLocaleString()
                  return (
                    <button
                      key={row.id}
                      className={row.id === state.active ? 'row on' : 'row'}
                      title={`${row.title}\n${row.cwd}${row.branch ? ` (${row.branch})` : ''}\n${used}`}
                      onClick={() => {
                        send({ type: 'open', id: row.id, title: row.title })
                        onOpen()
                      }}
                    >
                      <span className={`dot ${tab?.state ?? ''}`} />
                      <span className="title">{row.title}</span>
                      <small>{row.cwd.split('/').at(-1)}</small>
                    </button>
                  )
                })}
            </div>
          )
        })}
      </div>
      <label className="check">
        <input type="checkbox" checked={automated} onChange={e => setAutomated(e.target.checked)} />
        show script and SDK runs
      </label>
    </div>
  )
}
