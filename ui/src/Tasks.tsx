import { useEffect, useState } from 'react'
import type { Task } from './types'

const elapsed = (seconds: number) => {
  const s = Math.max(0, Math.floor(seconds))
  if (s < 60) return `${s}s`
  const m = Math.floor(s / 60)
  return m < 60 ? `${m}m ${s % 60}s` : `${Math.floor(m / 60)}h ${m % 60}m`
}

/** What the session runs in the background now: shells, monitors and agents. */
export function Tasks({ tasks }: { tasks: Task[] }) {
  const [now, setNow] = useState(() => Date.now() / 1000)
  useEffect(() => {
    if (!tasks.length) return
    setNow(Date.now() / 1000)
    const timer = window.setInterval(() => setNow(Date.now() / 1000), 1000)
    return () => window.clearInterval(timer)
  }, [tasks.length])
  if (!tasks.length) return null
  return (
    <details className="tasks" open>
      <summary>Running in the background ({tasks.length})</summary>
      <ul>
        {tasks.map(task => (
          <li key={task.id}>
            <span className="kind">{task.kind}</span>
            <span>{task.description}</span>
            <code title={task.command}>{task.command}</code>
            <time>{elapsed(now - task.since)}</time>
          </li>
        ))}
      </ul>
    </details>
  )
}
