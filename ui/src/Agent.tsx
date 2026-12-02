import { useEffect, useRef, useState } from 'react'
import { AudioPanel } from './AudioPanel'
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

type Props = { agent: State['agent']; activity: Activity; send: Send; online: boolean }

/** The top half of the left pane: the voice agent, typed to until voice exists. */
export function Agent(props: Props) {
  const { agent, send, online } = props
  const [text, setText] = useState('')
  const log = useRef<HTMLDivElement>(null)
  const talked = agent.log.length > 0
  const audio = useAudioSettings()
  const voice = useVoice(audio)
  const [settingAudio, setSettingAudio] = useState(false)
  const [teaching, setTeaching] = useState(false) // the dialog of the operator's words
  const unmute = useRef(false) // the voice was muted for it, and gets its sound back
  const openWords = () => {
    // what is said to teach a word must not reach Jarvis as a request
    unmute.current = voice.link !== 'off' && !voice.muted
    if (unmute.current) voice.toggleMute()
    setTeaching(true)
  }
  const closeWords = () => {
    setTeaching(false)
    if (unmute.current && voice.muted) voice.toggleMute()
    unmute.current = false
  }
  const on = voice.link !== 'off'
  const ready = voice.link === 'on' && props.activity !== 'off'
  const activity = ready && !voice.muted && props.activity !== 'off' ? props.activity : null
  const status = voice.problem
    ? voice.problem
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
  }, [agent, settingAudio])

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
          {on && (
            <button className={voice.muted ? 'on' : ''} aria-pressed={voice.muted} onClick={voice.toggleMute}>
              {voice.muted ? 'Unmute' : 'Mute'}
            </button>
          )}
          <button className={settingAudio ? 'on' : ''} aria-expanded={settingAudio} onClick={() => setSettingAudio(!settingAudio)}>
            Audio
          </button>
          <button aria-haspopup="dialog" onClick={openWords}>
            Words
          </button>
        </div>
      </div>
      {teaching && <Words settings={audio.settings} online={online} onClose={closeWords} />}
      {settingAudio && <AudioPanel audio={audio} live={voice.mic} voiceOn={on} muted={voice.muted} />}
      {talked && !settingAudio && (
        <div className="said" ref={log} aria-live="polite">
          {agent.log.map(line => (
            <p key={line.id} className={line.who}>{line.text}</p>
          ))}
        </div>
      )}
      <form
        onSubmit={event => {
          event.preventDefault()
          if (!text.trim() || !online) return
          send({ type: 'agent', text })
          setText('')
        }}
      >
        <input value={text} onChange={e => setText(e.target.value)} placeholder="What was I working on yesterday?" />
      </form>
    </div>
  )
}
