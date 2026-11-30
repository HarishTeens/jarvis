import type { Session } from '../notes/store'
import { Resizer, useWidth } from '../Resizer'
import { TodoList } from './TodoList'
import { useTodos } from './useTodos'

// the panel leaves the chat room to be read
const CHAT = 360
const room = () => (document.querySelector('.work')?.clientWidth ?? window.innerWidth) - CHAT - 1
const RIGHT = { initial: 380, min: 260, max: () => Math.min(760, room()) }

type Props = { session: Session; open: boolean; onToggle: (open: boolean) => void }

/** The to-dos of one session, beside its chat. A narrow strip until it is opened. */
export function SideTodos({ session, open, onToggle }: Props) {
  const { todos } = useTodos()
  const size = useWidth('jarvis.todosWidth', RIGHT)
  const left = todos.filter(t => t.session.id === session.id && !t.done).length
  if (!open) {
    return (
      <button className="side-strip" aria-expanded={false} onClick={() => onToggle(true)}>
        ‹ To-dos{left ? ` (${left})` : ''}
      </button>
    )
  }
  return (
    <>
      <Resizer label="Width of the to-do panel" pane="right" size={size} />
      <div className="side-todos" style={{ width: size.width }}>
      <div className="side-head">
        <strong title={session.title}>To-dos: {session.title}</strong>
        <button aria-expanded onClick={() => onToggle(false)}>Hide ›</button>
      </div>
      {/* a new list for each session, so no half typed line moves to another one */}
      <TodoList key={session.id} session={session} />
      </div>
    </>
  )
}
