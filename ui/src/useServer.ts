import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { initial, reduce } from './state'

const RETRY_MS = 2000

export type Send = (command: Record<string, unknown>) => void

export function useServer() {
  const [state, dispatch] = useReducer(reduce, initial)
  const [online, setOnline] = useState(false)
  const socket = useRef<WebSocket | null>(null)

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
        dispatch(JSON.parse(event.data))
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

  return { state, dispatch, send, online }
}
