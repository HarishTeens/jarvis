import { useCallback, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { ask, type Clip, type Label, type Listing, watch } from './server'

const PAGE = 100
const DAYS = [1, 7, 30, 90]
const SETTLE_MS = 300 // the voice changes a clip several times in a row
const UNDECIDED_SECONDS = 600
const LABELS: [Label, string][] = [
  ['noise', 'Noise'],
  ['someone_else', 'Someone else'],
  ['me', 'Me'],
]

type Props = { online: boolean; speaker: string; onClose: () => void }

const said = (error: unknown) => (error instanceof Error ? error.message : String(error))
const clock = (at: number) =>
  `${new Date(at * 1000).toLocaleTimeString([], { hour12: false })}.${Math.floor((at * 10) % 10)}`
const after = (later: number, earlier: number) => `${Math.max(0, later - earlier).toFixed(1)} s`
const size = (bytes: number) => `${(bytes / 1024 / 1024).toFixed(bytes < 10 * 1024 * 1024 ? 1 : 0)} MB`

/** The audio log: what the voice heard, to play back and to correct. */
export function Clips({ online, speaker, onClose }: Props) {
  const [listing, setListing] = useState<Listing | null>(null)
  const [limit, setLimit] = useState(PAGE)
  const [problem, setProblem] = useState('')
  const [playing, setPlaying] = useState('')
  const player = useRef<{ context: AudioContext; id: string } | null>(null)

  const load = useCallback(
    () =>
      ask({ type: 'clips_list', limit }).then(
        answer => setListing(answer as unknown as Listing),
        error => setProblem(said(error)),
      ),
    [limit],
  )

  useEffect(() => {
    if (!online) return
    void load()
    let timer: number | undefined
    const stop = watch(() => {
      window.clearTimeout(timer)
      timer = window.setTimeout(() => void load(), SETTLE_MS)
    })
    return () => {
      stop()
      window.clearTimeout(timer)
    }
  }, [online, load])

  const change = async (command: Record<string, unknown>) => {
    try {
      await ask(command)
      setProblem('')
      await load()
      return true
    } catch (error) {
      setProblem(said(error))
      return false
    }
  }

  const silence = useCallback(() => {
    const old = player.current
    player.current = null
    setPlaying('')
    if (old) void old.context.close()
  }, [])
  useEffect(() => silence, [silence])

  // played from memory: the page may load no sound from an address made in the browser
  const play = async (id: string) => {
    const again = player.current?.id === id
    silence()
    if (again) return
    const context = new AudioContext()
    const mine = { context, id }
    player.current = mine
    setPlaying(id)
    try {
      const { sound = '' } = await ask({ type: 'clips_audio', id })
      const bytes = Uint8Array.from(atob(sound), c => c.charCodeAt(0))
      const buffer = await context.decodeAudioData(bytes.buffer)
      const output = context as AudioContext & { setSinkId?: (id: string) => Promise<void> }
      if (speaker) await output.setSinkId?.(speaker).catch(() => {})
      if (player.current !== mine) return
      const source = context.createBufferSource()
      source.buffer = buffer
      source.connect(context.destination)
      source.onended = () => {
        if (player.current === mine) silence()
      }
      source.start()
      setProblem('')
    } catch (error) {
      if (player.current !== mine) return
      silence()
      setProblem(said(error))
    }
  }

  return createPortal(
    <div className="words-back">
      <div className="words clips" role="dialog" aria-modal="true" aria-label="Audio log" onKeyDown={e => e.key === 'Escape' && onClose()}>
        <div className="words-head">
          <h2>Audio log</h2>
          <button autoFocus onClick={onClose}>Close</button>
        </div>
        {problem && <p className="failure" role="alert">{problem}</p>}
        {!listing ? (
          <p className="note">Loading…</p>
        ) : (
          <>
            <div className="clips-settings">
              <button
                role="switch"
                aria-checked={listing.on}
                aria-label="Record clips"
                className={listing.on ? 'switch recording' : 'switch'}
                disabled={!online}
                onClick={() => void change({ type: 'clips_set', on: !listing.on, days: listing.days })}
              >
                <i /> Record clips: {listing.on ? 'On' : 'Off'}
              </button>
              <label>
                Keep for{' '}
                <select
                  value={listing.days}
                  disabled={!online}
                  onChange={e => {
                    const days = Number(e.target.value)
                    if (days >= listing.days || confirm(`Clips older than ${days} days are deleted now. Continue?`))
                      void change({ type: 'clips_set', on: listing.on, days })
                  }}
                >
                  {DAYS.map(d => (
                    <option key={d} value={d}>{d === 1 ? '1 day' : `${d} days`}</option>
                  ))}
                </select>
              </label>
            </div>
            <p className="note">
              While on, each clip the voice detects is saved on this computer with its sound. That includes
              other people, calls and anything else the microphone picks up. Only your user account can open
              the folder. Clips are deleted after the time above, corrected ones too, and the oldest go first
              past {size(listing.most_bytes)}. Turning it off keeps what is saved. Nothing learns from the log
              or blocks a voice, and Jarvis cannot read it. Voice is muted while this window is open.
            </p>
            <div className="clips-count">
              <span>
                {listing.total === 1 ? '1 clip' : `${listing.total} clips`}, {size(listing.bytes)}
              </span>
              <button
                disabled={!online || listing.total === 0}
                onClick={() => {
                  if (!confirm('Delete every clip, with its sound and corrections? This cannot be undone.')) return
                  silence()
                  void change({ type: 'clips_delete_all' })
                }}
              >
                Delete all
              </button>
            </div>
            {listing.total === 0 && (
              <p className="note">{listing.on ? 'No clips yet. Close this window and talk with voice on.' : 'No clips.'}</p>
            )}
            <ul className="clip-list">
              {listing.clips.map(clip => (
                <Row key={clip.id} clip={clip} playing={playing === clip.id} play={() => void play(clip.id)} silence={silence} change={change} />
              ))}
            </ul>
            {listing.total > listing.clips.length && (
              <button onClick={() => setLimit(limit + PAGE)}>Show older clips</button>
            )}
          </>
        )}
      </div>
    </div>,
    document.body,
  )
}

type RowProps = {
  clip: Clip
  playing: boolean
  play: () => void
  silence: () => void
  change: (command: Record<string, unknown>) => Promise<boolean>
}

function outcome(clip: Clip) {
  if (clip.ignored === true) return `Ignored: ${clip.reason}`
  if (clip.ignored === false) return 'Shown in the chat'
  return Date.now() / 1000 - clip.received > UNDECIDED_SECONDS ? 'No result was recorded' : 'Waiting for a result'
}

function Row({ clip, playing, play, silence, change }: RowProps) {
  const [draft, setDraft] = useState<string | null>(null) // the correction being typed
  const filtered = clip.heard !== null && clip.heard !== clip.raw
  return (
    <li className={clip.ignored ? 'clip ignored' : 'clip'} data-clip={clip.id}>
      <div className="clip-top">
        <time dateTime={new Date(clip.began * 1000).toISOString()}>
          {new Date(clip.began * 1000).toLocaleDateString()} {clock(clip.began)}
        </time>
        <span className="outcome">{outcome(clip)}</span>
        <small>
          {clip.seconds.toFixed(1)} s
          {clip.shown !== null && ` · text appeared ${after(clip.shown, clip.ended)} after recording ended`}
        </small>
      </div>
      {clip.final !== null && (
        <p>
          <b>Final text</b> {clip.final}
          {clip.shared > 1 && <small> (one message made of {clip.shared} clips)</small>}
        </p>
      )}
      <p>
        <b>Whisper wrote</b> {clip.raw === null ? <i>no result yet</i> : clip.raw || <i>nothing</i>}
      </p>
      {filtered && (
        <p>
          <b>After the speech filter</b> {clip.heard || <i>nothing</i>}
        </p>
      )}
      {clip.corrected !== null && (
        <p className="corrected">
          <b>Your correction</b> {clip.corrected}
        </p>
      )}
      <details>
        <summary>Times and scores</summary>
        <dl>
          <dt>Recording started</dt>
          <dd>{clock(clip.began)}</dd>
          <dt>Recording ended</dt>
          <dd>{clock(clip.ended)}, after {clip.quiet.toFixed(1)} s of quiet</dd>
          <dt>Whisper got it</dt>
          <dd>{clock(clip.received)} (waited {after(clip.received, clip.ended)})</dd>
          <dt>Whisper finished</dt>
          <dd>{clip.finished === null ? 'not recorded' : `${clock(clip.finished)} (took ${after(clip.finished, clip.received)})`}</dd>
          <dt>Text appeared</dt>
          <dd>
            {clip.shown === null
              ? clip.ignored ? 'never, it was ignored' : 'not recorded'
              : `${clock(clip.shown)} (${after(clip.shown, clip.ended)} after recording ended)`}
          </dd>
          <dt>Loudness</dt>
          <dd>{clip.level} dB</dd>
          <dt>Speaker match</dt>
          <dd>{clip.match === null ? 'no score' : `${clip.match.toFixed(2)} (a test score; nothing acts on it)`}</dd>
        </dl>
        {clip.segments?.length ? (
          <table>
            <thead>
              <tr>
                <th>Seconds</th>
                <th>Text</th>
                <th title="How likely this part holds no speech">No speech</th>
                <th title="Average log probability: nearer 0 means Whisper was surer">Log prob.</th>
                <th title="High numbers mean the text repeats itself">Repetition</th>
                <th>Kept</th>
              </tr>
            </thead>
            <tbody>
              {clip.segments.map((s, i) => (
                <tr key={i}>
                  <td>{s.start.toFixed(1)}–{s.end.toFixed(1)}</td>
                  <td>{s.text}</td>
                  <td>{s.no_speech.toFixed(2)}</td>
                  <td>{s.logprob.toFixed(2)}</td>
                  <td>{s.repetition.toFixed(2)}</td>
                  <td>{s.kept ? 'yes' : 'no'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="note">{clip.segments ? 'Whisper found no part with words.' : 'No Whisper scores for this clip.'}</p>
        )}
      </details>
      {draft !== null ? (
        <form
          onSubmit={event => {
            event.preventDefault()
            void change({ type: 'clips_fix', id: clip.id, text: draft }).then(saved => saved && setDraft(null))
          }}
        >
          <textarea
            autoFocus
            aria-label="What was really said"
            rows={2}
            maxLength={4000}
            value={draft}
            onChange={e => setDraft(e.target.value)}
            onKeyDown={e => {
              if (e.key !== 'Escape') return
              e.stopPropagation() // it gives up the correction, not the whole window
              setDraft(null)
            }}
          />
          <button type="submit" disabled={!draft.trim()}>Save correction</button>
          <button type="button" onClick={() => setDraft(null)}>Cancel</button>
          <small>This changes the log only, not the chat or your words.</small>
        </form>
      ) : (
        <div className="clip-tools">
          <button onClick={play}>{playing ? '■ Stop' : '▶ Play'}</button>
          <button onClick={() => setDraft(clip.corrected ?? (clip.final || clip.heard || clip.raw || ''))}>Fix text</button>
          {clip.corrected !== null && (
            <button onClick={() => void change({ type: 'clips_fix', id: clip.id, text: null })}>Remove correction</button>
          )}
          <span role="group" aria-label="This sound is">
            {LABELS.map(([label, name]) => (
              <button
                key={label}
                aria-pressed={clip.label === label}
                className={clip.label === label ? 'on' : ''}
                onClick={() => void change({ type: 'clips_label', id: clip.id, label: clip.label === label ? '' : label })}
              >
                {name}
              </button>
            ))}
          </span>
          <button
            className="clip-delete"
            onClick={() => {
              if (!confirm('Delete this clip and its sound?')) return
              if (playing) silence()
              void change({ type: 'clips_delete', id: clip.id })
            }}
          >
            Delete
          </button>
        </div>
      )}
    </li>
  )
}
