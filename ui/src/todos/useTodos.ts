import { useEffect, useState, useSyncExternalStore } from 'react'
import { newId } from '../notes/blocks'
import { createTodos } from './store'

const CHECK_MS = 5000

// reading `localStorage` itself throws when the browser forbids it
export const shelf = createTodos(() => localStorage, newId)

window.addEventListener('storage', event => shelf.changed(event.key))
window.addEventListener('beforeunload', event => {
  if (shelf.snapshot().unsaved) event.preventDefault() // text would be lost
})

export function useTodos() {
  return useSyncExternalStore(shelf.subscribe, shelf.snapshot)
}

/** The time now, renewed every few seconds and when the page comes back into view. */
export function useNow() {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const tick = () => setNow(Date.now())
    const timer = window.setInterval(tick, CHECK_MS)
    document.addEventListener('visibilitychange', tick)
    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', tick)
    }
  }, [])
  return now
}

/** Asks once to show system notifications. Called when the operator sets a reminder. */
export function askToNotify() {
  if ('Notification' in window && Notification.permission === 'default') void Notification.requestPermission()
}
