// The requests about the audio log, and their answers.

export type Status = { on: boolean; days: number; most_bytes: number }

export type Segment = {
  start: number
  end: number
  text: string
  no_speech: number
  logprob: number
  repetition: number
  kept: boolean
}

export type Label = '' | 'noise' | 'someone_else' | 'me'

export type Clip = {
  id: string
  began: number // all times are seconds since 1970
  ended: number
  quiet: number
  received: number
  finished: number | null
  shown: number | null
  seconds: number
  raw: string | null
  heard: string | null
  final: string | null
  shared: number
  ignored: boolean | null // null until it is known
  reason: string
  level: number
  segments: Segment[] | null
  match: number | null
  label: Label
  corrected: string | null
}

export type Listing = Status & { clips: Clip[]; total: number; bytes: number }

type Answer = { type: string; request: string; error?: string; sound?: string } & Partial<Listing>

const WAIT_MS = 30_000
const waiting = new Map<string, (answer: Answer) => void>()
const watchers = new Set<() => void>()
let send: (command: Record<string, unknown>) => void = () => {}

export const connect = (to: typeof send) => {
  send = to
}

export function receive(answer: Answer) {
  if (answer.type === 'clips_changed') watchers.forEach(changed => changed())
  else waiting.get(answer.request)?.(answer)
}

/** Calls `changed` when the voice adds to the log. Returns how to stop. */
export function watch(changed: () => void) {
  watchers.add(changed)
  return () => {
    watchers.delete(changed)
  }
}

export function ask(command: Record<string, unknown>): Promise<Answer> {
  return new Promise((resolve, reject) => {
    const request = crypto.randomUUID()
    const timer = setTimeout(() => {
      waiting.delete(request)
      reject(new Error('No answer from the server.'))
    }, WAIT_MS)
    waiting.set(request, answer => {
      clearTimeout(timer)
      waiting.delete(request)
      if (answer.type === 'clips_error') reject(new Error(answer.error))
      else resolve(answer)
    })
    send({ ...command, request })
  })
}
