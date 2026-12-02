import { useEffect } from 'react'
import type { Send } from './useServer'

/** Tells the server which session tab is in front, so that "this session" means something to
 * Jarvis. A window that gets the focus says so again: the last one to speak counts. */
export function useScreen(wanted: boolean, tab: string, view: 'chat' | 'canvas' | 'notes', send: Send) {
  useEffect(() => {
    if (!wanted) return
    const tell = () => send({ type: 'viewing', tab, view })
    tell()
    window.addEventListener('focus', tell)
    return () => window.removeEventListener('focus', tell)
  }, [wanted, tab, view, send])
}
