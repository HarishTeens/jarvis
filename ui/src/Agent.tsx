import { Fragment, useEffect, useRef, useState } from 'react'
import { AudioPanel } from './AudioPanel'
import { clock, dayName, full, newDay } from './chatTimes'
import { Clips } from './clips/Clips'
import type { State } from './state'
import type { Activity } from './types'
import { useAudioSettings } from './useAudioSettings'
import { useVoice } from './useVoice'
import { Words } from './words/Words'
import type { Send } from './useServer'

const VOICE: Record<Exclude<Activity, 'off'>, string> = {
  listening: 'Listening',
  hearing: 'Hearing you…',
  speaking: 'Speaking. Talk over it to interrupt.',
}

type Props = { agent: State['agent']; activity: Activity; caption: string; send: Send; online: boolean; clips: State['clips'] }

/** The top half of the left pane: the voice agent, typed to until voice exists. */
export function Agent(props: Props) {
  const { agent, send, online } = props
  const [text, setText] = useState('')
  const log = useRef<HTMLDivElement>(null)
  const talked = agent.log.length > 0 || props.caption !== ''
  const audio = useAudioSettings()
  const voice = useVoice(audio)
  const [settingAudio, setSettingAudio] = useState(false)
  const [dialog, setDialog] = useState<'words' | 'clips' | null>(null)
  const unmute = useRef(false) // the voice was muted for it, and gets its sound back
  const openDialog = (which: 'words' | 'clips') => {
    // what is said to teach a word, or played from the log, must not reach Jarvis as a request
    unmute.current = voice.link !== 'off' && !voice.muted
    if (unmute.current) voice.toggleMute()
    setDialog(which)
  }
  const closeDialog = () => {
    setDialog(null)
    if (unmute.current && voice.muted) voice.toggleMute()
    unmute.current = false
  }
  const on = voice.link !== 'off'
  const ready = voice.link === 'on' && props.activity !== 'off'
  const activity = ready && !voice.muted && props.activity !== 'off' ? props.activity : null
  const status = voice.problem
    ? voice.problem
    : agent.muted
      ? 'Mic muted for Jarvis. Say “Jarvis, unmute yourself”.'
    : on && !ready
      ? 'Loading speech models…'
      : activity === 'hearing' || activity === 'speaking'
        ? VOICE[activity]
        : agent.busy
          ? 'Thinking…'
          : voice.muted
            ? 'Muted'
            : activity
              ? VOICE[activity]
              : 'Type to it, or turn voice on.'

  // also when the Audio panel closes: the chat is made anew then, and would start at its top
  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight
  }, [agent, settingAudio, props.caption])

  return (
    <div className={talked || settingAudio ? 'agent talked' : 'agent'}>
      <div className="face">
        <svg viewBox="0 0 100 120" aria-hidden="true" className={activity === 'hearing' ? 'hearing' : activity === 'speaking' || agent.busy ? 'busy' : ''}>
          <circle cx="52" cy="24" r="20" />
          <path d="M10 112 C14 70 28 46 52 46 C76 46 98 80 96 108 Q94 112 88 112 Z" />
        </svg>
        <strong>Jarvis</strong>
        <small role="status">{status}</small>
        <div className="controls">
          <button
            role="switch"
            aria-checked={on}
            aria-label="Voice"
            className="switch"
            onClick={() => void (on ? voice.stop() : voice.start())}
          >
            <i /> {on ? 'On' : 'Off'}
          </button>
          {agent.muted && (
            <button className="on" onClick={() => send({ type: 'agent_unmute' })}>
              Unmute Jarvis
            </button>
          )}
          {on && (
            <button className={voice.muted ? 'on' : ''} aria-pressed={voice.muted} onClick={voice.toggleMute}>
              {voice.muted ? 'Unmute' : 'Mute'}
            </button>
          )}
          <button className={settingAudio ? 'on' : ''} aria-expanded={settingAudio} onClick={() => setSettingAudio(!settingAudio)}>
            Audio
          </button>
          {agent.bunch === null && (
            <button title="Jarvis hears all you say before it answers or acts" onClick={() => send({ type: 'agent_bunch_start' })}>
              Bunch of things
            </button>
          )}
          <button aria-haspopup="dialog" onClick={() => openDialog('words')}>
            Words
          </button>
          {props.clips && (
            <button aria-haspopup="dialog" onClick={() => openDialog('clips')}>
              Clips
            </button>
          )}
        </div>
        {props.clips?.on && (
          <button className="clips-on" aria-haspopup="dialog" onClick={() => openDialog('clips')}>
            ● Audio log is on
          </button>
        )}
      </div>
      {dialog === 'words' && <Words settings={audio.settings} online={online} onClose={closeDialog} />}
      {dialog === 'clips' && <Clips online={online} speaker={audio.settings.speaker} onClose={closeDialog} />}
      {settingAudio && <AudioPanel audio={audio} live={voice.mic} voiceOn={on} muted={voice.muted} />}
      {talked && !settingAudio && (
        <div className="said" ref={log} aria-live="polite">
          {agent.log.map((line, i) => (
            <Fragment key={line.id}>
              {newDay(line.at, agent.log[i - 1]?.at) && <h4 className="day">{dayName(line.at!)}</h4>}
              <p className={line.who}>
                {line.text}
                {line.at !== undefined && (
                  <time dateTime={new Date(line.at * 1000).toISOString()} title={full(line.at)}>
                    {clock(line.at)}
                  </time>
                )}
              </p>
            </Fragment>
          ))}
          {props.caption && (
            <p className="operator caption" aria-hidden="true">
              {props.caption}…
            </p>
          )}
        </div>
      )}
      {agent.relays?.map(r => (
        <div key={r.id} className="relay" role="status">
          <span>
            Waiting for <b>{r.from}</b>, then its result goes to <b>{r.to}</b>.
          </span>
          <button onClick={() => send({ type: 'agent_relay_cancel', id: r.id })}>Cancel</button>
        </div>
      ))}
      {typeof agent.bunch === 'number' && (
        <div className="bunch" role="status">
          <span>
            Collecting: {agent.bunch === 1 ? '1 thing' : `${agent.bunch} things`}. Say “Jarvis, that’s all”.
          </span>
          <button onClick={() => send({ type: 'agent_bunch_finish' })}>That’s all</button>
          <button onClick={() => send({ type: 'agent_bunch_discard' })}>Discard</button>
        </div>
      )}
      {agent.asks?.map(ask => (
        <div key={ask.request_id} className="agent-ask" role="alert">
          <strong>Jarvis asks to use {ask.tool}</strong>
          <pre>{ask.input}</pre>
          <button onClick={() => send({ type: 'agent_decide', request_id: ask.request_id, allow: true })}>Allow</button>
          <button onClick={() => send({ type: 'agent_decide', request_id: ask.request_id, allow: false })}>Deny</button>
        </div>
      ))}
      <form
        onSubmit={event => {
          event.preventDefault()
          if (!text.trim() || !online) return
          send({ type: 'agent', text })
          setText('')
        }}
      >
        <textarea
          rows={1}
          value={text}
          onChange={e => setText(e.target.value)}
          onKeyDown={e => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault()
              e.currentTarget.form?.requestSubmit()
            }
          }}
          placeholder="What was I working on yesterday?"
        />
      </form>
    </div>
  )
}
