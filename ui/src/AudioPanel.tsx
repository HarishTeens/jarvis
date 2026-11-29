import { useEffect, useRef, useState } from 'react'
import { type AudioControls, canChooseSpeaker, type Device, openMic, playOn } from './useAudioSettings'

const SILENT_MS = 1500 // a live microphone always has some noise
const BEEP_SECONDS = 0.5

/** The level of a microphone, and whether it sends nothing at all. It stays in the page. */
function useLevel(stream: MediaStream | null) {
  const [level, setLevel] = useState(0)
  const [silent, setSilent] = useState(false)
  useEffect(() => {
    setLevel(0)
    setSilent(false)
    if (!stream) return
    const context = new AudioContext()
    const analyser = context.createAnalyser()
    context.createMediaStreamSource(stream).connect(analyser)
    const samples = new Float32Array(analyser.fftSize)
    let heard = performance.now()
    const timer = window.setInterval(() => {
      if (context.state !== 'running') return void context.resume()
      analyser.getFloatTimeDomainData(samples)
      const power = samples.reduce((sum, x) => sum + x * x, 0) / samples.length
      // -60 dB to 0 dB across the bar
      setLevel(Math.max(0, Math.min(1, 1 + (10 * Math.log10(power || 1e-12)) / 60)))
      if (power > 0) heard = performance.now()
      setSilent(performance.now() - heard > SILENT_MS)
    }, 80)
    return () => {
      window.clearInterval(timer)
      void context.close()
    }
  }, [stream])
  return { level, silent }
}

function Choice(props: { label: string; value: string; devices: Device[]; disabled?: boolean; onChange: (id: string) => void }) {
  const missing = props.value !== '' && !props.devices.some(d => d.id === props.value)
  return (
    <label className="choice">
      <span>{props.label}</span>
      <select value={props.value} disabled={props.disabled} onChange={e => props.onChange(e.target.value)}>
        <option value="">System default</option>
        {props.devices.map(device => (
          <option key={device.id} value={device.id}>{device.name}</option>
        ))}
        {missing && <option value={props.value}>Not connected (using default)</option>}
      </select>
    </label>
  )
}

const PROCESSING = [
  ['echoCancellation', 'Echo cancellation', 'Keeps the agent’s voice out of the microphone. Leave it on with speakers.'],
  ['noiseSuppression', 'Noise suppression', 'Removes background noise.'],
  ['autoGainControl', 'Automatic volume', 'Adjusts how loud your microphone is.'],
] as const

type Props = { audio: AudioControls; live: MediaStream | null; voiceOn: boolean; muted: boolean }

export function AudioPanel({ audio, live, voiceOn, muted }: Props) {
  const { settings, change, mics, speakers, refresh } = audio
  const [testing, setTesting] = useState(false)
  const [test, setTest] = useState<MediaStream | null>(null)
  const [problem, setProblem] = useState('')
  const player = useRef<{ stop: () => void } | null>(null)
  const { level, silent } = useLevel(muted ? null : (live ?? test))
  const { mic, echoCancellation, noiseSuppression, autoGainControl } = settings

  useEffect(() => {
    if (voiceOn) setTesting(false)
  }, [voiceOn])

  // the test has its own stream, which follows the choices and closes with the panel
  useEffect(() => {
    if (!testing) return
    let stream: MediaStream | null = null
    let over = false
    setProblem('')
    openMic({ ...settings, mic, echoCancellation, noiseSuppression, autoGainControl })
      .then(opened => {
        if (over) return opened.getTracks().forEach(track => track.stop())
        stream = opened
        setTest(opened)
        void refresh()
      })
      .catch(error => {
        setTesting(false)
        setProblem(`The microphone did not open: ${error.message}`)
      })
    return () => {
      over = true
      stream?.getTracks().forEach(track => track.stop())
      setTest(null)
    }
  }, [testing, mic, echoCancellation, noiseSuppression, autoGainControl, refresh])

  useEffect(() => () => player.current?.stop(), [])

  const beep = async () => {
    player.current?.stop()
    setProblem('')
    const context = new AudioContext()
    const out = context.createMediaStreamDestination()
    const tone = context.createOscillator()
    const gain = context.createGain()
    tone.frequency.value = 523
    gain.gain.value = 0.2
    tone.connect(gain).connect(out)
    // a stream, since the page's security policy allows no generated audio files
    const speaker = new Audio()
    speaker.srcObject = out.stream
    const stop = () => {
      speaker.srcObject = null
      if (context.state !== 'closed') void context.close()
    }
    player.current = { stop }
    try {
      await playOn(speaker, settings)
      await speaker.play()
      tone.start()
      window.setTimeout(stop, BEEP_SECONDS * 1000)
    } catch (error) {
      stop()
      setProblem(`No test sound: ${error instanceof Error ? error.message : error}`)
    }
  }

  const open = live ?? test
  const using = open?.getAudioTracks()[0]?.label

  return (
    <div className="audio" role="group" aria-label="Audio settings">
      <Choice label="Microphone" value={settings.mic} devices={mics} onChange={mic => change({ mic })} />
      <div className="meter" role="meter" aria-label="Microphone level" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(level * 100)}>
        <i style={{ width: `${level * 100}%` }} />
      </div>
      {muted ? (
        <p className="note">Muted.</p>
      ) : silent ? (
        <p className="warning">This microphone is sending complete silence. Check it, or choose another.</p>
      ) : (
        using && <p className="note">Using {using}</p>
      )}
      {!voiceOn && (
        <button onClick={() => setTesting(!testing)}>{testing ? 'Stop mic test' : 'Test microphone'}</button>
      )}
      <Choice
        label="Speaker"
        value={settings.speaker}
        devices={speakers}
        disabled={!canChooseSpeaker}
        onChange={speaker => change({ speaker })}
      />
      {!canChooseSpeaker && <p className="note">This browser plays on the system’s speaker.</p>}
      <label className="choice">
        <span>Volume {Math.round(settings.volume * 100)}%</span>
        <input type="range" min={0} max={1} step={0.05} value={settings.volume} onChange={e => change({ volume: Number(e.target.value) })} />
      </label>
      <button onClick={() => void beep()}>Test speaker</button>
      {PROCESSING.map(([key, label, help]) => (
        <label key={key} className="toggle" title={help}>
          <input type="checkbox" checked={settings[key]} onChange={e => change({ [key]: e.target.checked })} />
          {label}
        </label>
      ))}
      {mics.length === 0 && <p className="note">Test the microphone once to list your devices.</p>}
      {problem && <p className="warning">{problem}</p>}
    </div>
  )
}
