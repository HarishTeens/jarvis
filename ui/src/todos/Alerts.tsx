import { useEffect } from 'react'
import { Linked } from './Linked'
import { alerts, SNOOZE_MS, untold, when } from './times'
import { shelf, useNow, useTodos } from './useTodos'

type Props = { titles: ReadonlyMap<string, string> }

/** The reminders that are due: shown over every view, and sent as system notifications
 * when the browser allows them. They ring only while this page is open. */
export function Alerts({ titles }: Props) {
  const { todos } = useTodos()
  const now = useNow()
  const due = alerts(todos, now)
  const name = (id: string, kept: string) => titles.get(id) || kept

  useEffect(() => {
    if (!('Notification' in window) || Notification.permission !== 'granted') return
    for (const todo of untold(shelf.snapshot().todos, now)) {
      // the tag makes two open windows show one notification
      try {
        new Notification(todo.text || 'Reminder', { body: name(todo.session.id, todo.session.title), tag: todo.id })
      } catch {
        continue // the alert on the page still shows
      }
      shelf.update(todo.id, { told: todo.due })
    }
  }, [now, todos])

  if (!due.length) return null
  return (
    <div className="alerts" role="alert">
      {due.map(todo => (
        <div key={todo.id} className="alert">
          <div>
            <strong>⏰ <Linked text={todo.text || 'Reminder'} /></strong>
            <small>
              {name(todo.session.id, todo.session.title)} · {when(todo.due!, now)}
            </small>
          </div>
          <button onClick={() => shelf.update(todo.id, { done: Date.now() })}>Done</button>
          <button onClick={() => shelf.update(todo.id, { due: Date.now() + SNOOZE_MS, told: undefined, seen: undefined })}>
            Snooze 10 min
          </button>
          <button aria-label={`Dismiss ${todo.text}`} onClick={() => shelf.update(todo.id, { seen: todo.due })}>×</button>
        </div>
      ))}
    </div>
  )
}
