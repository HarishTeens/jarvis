import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import * as clipLog from './clips/server'
import { addTodo } from './todos/fromJarvis'
import { initial, reduce } from './state'
import { edits } from './table/edits'
import type { CanvasEvent } from './types'
import * as ownWords from './words/server'

const RETRY_MS = 2000
const SELECTED = 'jarvis.activeTab' // the tab that was in front, for the next visit

function selected(): string | null {
  try {
    return localStorage.getItem(SELECTED)
  } catch {
    return null
  }
}

export type Send = (command: Record<string, unknown>) => void

export function useServer() {
  const [state, dispatch] = useReducer(reduce, initial, start => ({ ...start, active: selected() }))
  useEffect(() => {
    if (!state.active) return
    try {
      localStorage.setItem(SELECTED, state.active)
    } catch {
      // the first tab is in front next time
    }
  }, [state.active])
  const [online, setOnline] = useState(false)
  const socket = useRef<WebSocket | null>(null)
  // canvas events go to the canvas itself, in order: they are too large and frequent for state
  const canvas = useRef<((event: CanvasEvent) => void) | null>(null)

  useEffect(() => {
    let timer: number | undefined
    let stopped = false
    const connect = () => {
      const ws = new WebSocket(`ws://${location.host}/ws`)
      socket.current = ws
      ws.onopen = () => {
        const token = document.querySelector<HTMLMetaElement>('meta[name=token]')?.content
        ws.send(JSON.stringify({ token }))
      }
      ws.onmessage = event => {
        setOnline(true)
        const data = JSON.parse(event.data)
        if (String(data.type).startsWith('words_')) ownWords.receive(data)
        else if (String(data.type).startsWith('clips_') && data.type !== 'clips_status') clipLog.receive(data)
        else if (String(data.type).startsWith('table_')) edits.receive(data)
        else if (String(data.type).startsWith('canvas_')) canvas.current?.(data)
        else if (data.type === 'todo_add') ws.send(JSON.stringify(addTodo(data)))
        else dispatch(data)
      }
      ws.onclose = () => {
        setOnline(false)
        if (!stopped) timer = window.setTimeout(connect, RETRY_MS)
      }
    }
    connect()
    return () => {
      stopped = true
      window.clearTimeout(timer)
      socket.current?.close()
    }
  }, [])

  const send = useCallback<Send>(command => {
    if (socket.current?.readyState === WebSocket.OPEN) socket.current.send(JSON.stringify(command))
    else dispatch({ type: 'error', text: 'Not connected to the workspace server.' })
  }, [])

  useEffect(() => edits.connect(send), [send])
  useEffect(() => ownWords.connect(send), [send])
  useEffect(() => clipLog.connect(send), [send])

  return { state, dispatch, send, online, canvas }
}
