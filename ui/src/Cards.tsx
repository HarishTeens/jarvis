import { useState } from 'react'
import type { Ask, Question } from './types'
import type { Send } from './useServer'

type Props = { tab: string; ask: Ask; send: Send }

export function Card(props: Props) {
  return props.ask.tool === 'AskUserQuestion' ? <QuestionCard {...props} /> : <PermissionCard {...props} />
}

function PermissionCard({ tab, ask, send }: Props) {
  const decide = (allow: boolean) => send({ type: 'decide', id: tab, request_id: ask.request_id, allow })
  return (
    <div className="card">
      <strong>Claude wants to use {ask.tool}</strong>
      {/* the whole input: the operator must see what they approve */}
      <pre>{typeof ask.input.command === 'string' ? ask.input.command : JSON.stringify(ask.input, null, 2)}</pre>
      <button onClick={() => decide(true)}>Allow once</button>
      <button onClick={() => decide(false)}>Deny</button>
    </div>
  )
}

function QuestionCard({ tab, ask, send }: Props) {
  const questions = (ask.input.questions ?? []) as Question[]
  const [picked, setPicked] = useState<Record<string, string[]>>({})
  const toggle = (q: Question, label: string) =>
    setPicked(now => {
      const had = now[q.question] ?? []
      const next = q.multiSelect
        ? had.includes(label) ? had.filter(l => l !== label) : [...had, label]
        : [label]
      return { ...now, [q.question]: next }
    })
  const complete = questions.every(q => picked[q.question]?.length)
  return (
    <div className="card">
      {questions.map(q => (
        <fieldset key={q.question}>
          <legend>{q.question}</legend>
          {q.options.map(option => (
            <button
              key={option.label}
              className={picked[q.question]?.includes(option.label) ? 'on' : ''}
              title={option.description}
              onClick={() => toggle(q, option.label)}
            >
              {option.label}
            </button>
          ))}
        </fieldset>
      ))}
      <button
        disabled={!complete}
        onClick={() =>
          send({
            type: 'decide',
            id: tab,
            request_id: ask.request_id,
            allow: true,
            answers: Object.fromEntries(Object.entries(picked).map(([k, v]) => [k, v.join(', ')])),
          })
        }
      >
        Answer
      </button>
      <button onClick={() => send({ type: 'decide', id: tab, request_id: ask.request_id, allow: false })}>Skip</button>
    </div>
  )
}
