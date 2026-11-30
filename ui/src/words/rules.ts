// What the takes of a word tell: how often it was heard right, and what to correct.

export type Take = { now: string; with_word: string } // heard without and with the word as a hint

export const TAKES = 3
const SPOKEN = 4

/** Text as corrections compare it: its words, with no case and no punctuation. */
export const spoken = (text: string) =>
  (text.toLowerCase().replace(/’/g, "'").replace(/-/g, ' ').match(/[a-z0-9']+/g) ?? []).join(' ')

/** True when the word stands in what was heard. Spaces count: "dag ster" is not "Dagster". */
export const heardRight = (heard: string, word: string) => ` ${spoken(heard)} `.includes(` ${spoken(word)} `)

/** What the takes gave in place of the word: possible corrections, the ones heard with the
 * word in the hint first. Only short ones: a long one holds other speech too. */
export function suggestions(takes: Take[], word: string): string[] {
  const wrong = [...takes.map(t => t.with_word), ...takes.map(t => t.now)]
    .filter(heard => !heardRight(heard, word))
    .map(spoken)
    .filter(heard => heard && heard.split(' ').length <= SPOKEN)
  return [...new Set(wrong)]
}

/** The takes as one 16-bit sound in base64, which the server reads. */
export function encode(samples: Float32Array): string {
  const whole = new Int16Array(samples.length)
  samples.forEach((s, i) => (whole[i] = Math.round(Math.max(-1, Math.min(1, s)) * 32767)))
  const bytes = new Uint8Array(whole.buffer)
  let text = ''
  for (let at = 0; at < bytes.length; at += 0x8000) text += String.fromCharCode(...bytes.subarray(at, at + 0x8000))
  return btoa(text)
}
