// The requests about the operator's words, and their answers.

export type Entry = { word: string; heard: string[] }
type Answer = { type: string; request: string; error?: string; words?: Entry[]; now?: string; with_word?: string }

const WAIT_MS = 90_000 // the first take can load a model
const waiting = new Map<string, (answer: Answer) => void>()
let send: (command: Record<string, unknown>) => void = () => {}

export const connect = (to: typeof send) => {
  send = to
}
export const receive = (answer: Answer) => waiting.get(answer.request)?.(answer)

export function ask(command: Record<string, unknown>): Promise<Answer> {
  return new Promise((resolve, reject) => {
    const request = crypto.randomUUID()
    const timer = setTimeout(() => {
      waiting.delete(request)
      reject(new Error('No answer from the server. Restart Jarvis if it is older than this page.'))
    }, WAIT_MS)
    waiting.set(request, answer => {
      clearTimeout(timer)
      waiting.delete(request)
      if (answer.type === 'words_error') reject(new Error(answer.error))
      else resolve(answer)
    })
    send({ ...command, request })
  })
}
