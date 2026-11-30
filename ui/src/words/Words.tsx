import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import type { AudioSettings } from '../useAudioSettings'
import { type Recording, record } from './record'
import { encode, heardRight, spoken, suggestions, type Take, TAKES } from './rules'
import { ask, type Entry } from './server'

type Props = {
  settings: AudioSettings
  online: boolean
  onClose: () => void
}

const said = (error: unknown) => (error instanceof Error ? error.message : String(error))

/** The operator's own words: the list, and teaching one by saying it three times. */
export function Words({ settings, online, onClose }: Props) {
  const [entries, setEntries] = useState<Entry[] | null>(null)
  const [typed, setTyped] = useState('')
  const [teaching, setTeaching] = useState<Entry | null>(null)
  const [problem, setProblem] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    if (!online) return
    ask({ type: 'words_list' }).then(a => setEntries(a.words ?? []), e => setProblem(said(e)))
  }, [online])

  const change = async (command: Record<string, unknown>) => {
    const answer = await ask(command)
    setEntries(answer.words ?? [])
    setProblem('')
  }
  const known = (word: string) => entries?.find(e => spoken(e.word) === spoken(word))

  return createPortal(
    <div className="words-back">
      <div className="words" role="dialog" aria-modal="true" aria-label="Your words" onKeyDown={e => e.key === 'Escape' && onClose()}>
        <div className="words-head">
          <h2>Your words</h2>
          <button onClick={onClose}>Close</button>
        </div>
        {problem && <p className="failure" role="alert">{problem}</p>}
        {teaching ? (
          <Teach
            key={teaching.word}
            entry={teaching}
            settings={settings}
            onCancel={() => setTeaching(null)}
            onSave={async heard => {
              await change({ type: 'words_save', word: teaching.word, heard })
              setNotice(`Saved “${teaching.word}”. It counts from the next thing you say.`)
              setTeaching(null)
            }}
          />
        ) : (
          <>
            <p className="note">Type a word Jarvis gets wrong. You then say it {TAKES} times.</p>
            <form
              onSubmit={event => {
                event.preventDefault()
                const word = typed.trim().replace(/\s+/g, ' ')
                if (!spoken(word)) return
                setNotice('')
                setTeaching({ word: known(word)?.word ?? word, heard: known(word)?.heard ?? [] })
                setTyped('')
              }}
            >
              <input autoFocus aria-label="A word Jarvis misses" placeholder="The word, spelled as you want it" maxLength={40} value={typed} onChange={e => setTyped(e.target.value)} />
              <button type="submit" disabled={!spoken(typed) || !online || entries === null}>Teach</button>
            </form>
            {notice && <p role="status">{notice}</p>}
            {entries === null ? (
              <p className="note">Loading…</p>
            ) : entries.length === 0 ? (
              <p className="note">No words yet.</p>
            ) : (
              <ul className="word-list">
                {entries.map(entry => (
                  <li key={entry.word}>
                    <strong>{entry.word}</strong>
                    <span>
                      {entry.heard.length === 0 && <small>hint only</small>}
                      {entry.heard.map(h => (
                        <button
                          key={h}
                          className="chip"
                          title={`Stop writing “${entry.word}” when “${h}” is heard`}
                          onClick={() => change({ type: 'words_save', word: entry.word, heard: entry.heard.filter(x => x !== h) }).catch(e => setProblem(said(e)))}
                        >
                          “{h}” ×
                        </button>
                      ))}
                    </span>
                    <button onClick={() => setTeaching(entry)}>Teach again</button>
                    <button
                      aria-label={`Remove ${entry.word}`}
                      onClick={() => {
                        if (confirm(`Remove “${entry.word}” and its corrections?`)) change({ type: 'words_remove', word: entry.word }).catch(e => setProblem(said(e)))
                      }}
                    >
                      Remove
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </div>
    </div>,
    document.body,
  )
}

type TeachProps = {
  entry: Entry
  settings: AudioSettings
  onSave: (heard: string[]) => Promise<void>
  onCancel: () => void
}

function Teach({ entry, settings, onSave, onCancel }: TeachProps) {
  const { word } = entry
  const [takes, setTakes] = useState<Take[]>([])
  const [step, setStep] = useState<'ready' | 'opening' | 'recording' | 'working'>('ready')
  const [problem, setProblem] = useState('')
  const [chosen, setChosen] = useState<Record<string, boolean>>({})
  const [also, setAlso] = useState('')
  const recording = useRef<Recording | null>(null)
  const gone = useRef(false)
  useEffect(() => {
    gone.current = false
    return () => {
      gone.current = true
      recording.current?.stop() // the microphone is let go
    }
  }, [])

  const take = async () => {
    setProblem('')
    setStep('opening')
    try {
      const live = await record(settings)
      recording.current = live
      if (gone.current) return live.stop()
      setStep('recording')
      const sound = await live.sound
      if (gone.current) return
      setStep('working')
      const answer = await ask({ type: 'words_take', word, sound: encode(sound) })
      if (!gone.current) setTakes(done => [...done, { now: answer.now ?? '', with_word: answer.with_word ?? '' }])
    } catch (error) {
      if (!gone.current) setProblem(said(error))
    } finally {
      if (!gone.current) setStep('ready')
    }
  }

  const offered = [...new Set([...entry.heard, ...suggestions(takes, word)])]
  // an everyday word is not ticked for the operator
  const careful = (h: string) => h.split(' ').every(w => EVERYDAY.has(w))
  const ticked = (h: string) => chosen[h] ?? (entry.heard.includes(h) || !careful(h))
  const right = takes.filter(t => heardRight(t.with_word, word)).length
  const before = takes.filter(t => heardRight(t.now, word)).length

  return (
    <div className="teach">
      <h3>“{word}”</h3>
      <ol>
        {takes.map((t, i) => (
          <li key={i}>
            Heard <q>{t.with_word || 'nothing'}</q> {heardRight(t.with_word, word) ? '✓' : '✗'}
            <small>without the new hint: “{t.now || 'nothing'}”</small>
          </li>
        ))}
      </ol>
      {problem && <p className="failure" role="alert">{problem}</p>}
      {takes.length < TAKES ? (
        <>
          <p className="prompt" role="status">
            {step === 'recording'
              ? `Say “${word}” now, then press Stop.`
              : step === 'working'
                ? 'Listening to your take…'
                : step === 'opening'
                  ? 'Opening the microphone…'
                  : `Take ${takes.length + 1} of ${TAKES}: press Record and say only “${word}”.`}
          </p>
          {step === 'recording' ? (
            <button className="record on" onClick={() => recording.current?.stop()}>■ Stop</button>
          ) : (
            <button className="record" autoFocus disabled={step !== 'ready'} onClick={() => void take()}>● Record</button>
          )}
        </>
      ) : (
        <>
          <p role="status">
            With the word as a hint, {right} of {TAKES} takes were heard right (before: {before} of {TAKES}).
          </p>
          {offered.length > 0 && <p>When Jarvis hears one of these, write “{word}” in its place:</p>}
          <ul className="corrections">
            {offered.map(h => (
              <li key={h}>
                <label>
                  <input type="checkbox" checked={ticked(h)} onChange={e => setChosen({ ...chosen, [h]: e.target.checked })} />
                  “{h}”
                </label>
                {careful(h) && <small className="warning">Everyday words: ticking this changes them every time you say them.</small>}
              </li>
            ))}
          </ul>
        </>
      )}
      <form
        onSubmit={event => {
          event.preventDefault()
          const heard = offered.filter(h => takes.length >= TAKES ? ticked(h) : entry.heard.includes(h))
          if (spoken(also)) heard.push(spoken(also))
          onSave(heard).catch(e => setProblem(said(e)))
        }}
      >
        <input aria-label="Also heard as" placeholder="Also heard as (optional): what you saw in the chat" value={also} onChange={e => setAlso(e.target.value)} />
        <div className="words-end">
          <button type="button" onClick={onCancel}>Cancel</button>
          {takes.length > 0 && <button type="button" disabled={step !== 'ready'} onClick={() => setTakes(takes.slice(0, -1))}>Redo last take</button>}
          <button type="submit" disabled={step !== 'ready'}>{takes.length < TAKES ? 'Save without more takes' : 'Save'}</button>
        </div>
      </form>
    </div>
  )
}

// as the server's list: a correction made of these could change speech that means them
const EVERYDAY = new Set(
  ('a an and are as at be but by can for from get has have he her his i if in is it its just like make me my new of on one or our out she so some that the their them then there they this to up us was we were what when which who will with would you your cloud code coat clod call cold could good file files list line test tests time work session sessions note notes tab tabs voice word words see say said delete remove push commit merge send run open close start do go all now wait undo').split(' '),
)
