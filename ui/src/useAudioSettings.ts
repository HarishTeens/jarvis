import { useCallback, useEffect, useState } from 'react'

/** The operator's choices of devices and sound, kept in this browser. An empty device id
 *  means the system's default. */
export type AudioSettings = {
  mic: string
  speaker: string
  volume: number // 0 to 1
  echoCancellation: boolean
  noiseSuppression: boolean
  autoGainControl: boolean
}

export type Device = { id: string; name: string }

const KEY = 'jarvis.audio'
const DEFAULTS: AudioSettings = {
  mic: '',
  speaker: '',
  volume: 1,
  echoCancellation: true,
  noiseSuppression: true,
  autoGainControl: true,
}

/** Only Chromium and recent Firefox let a page choose where sound plays. */
export const canChooseSpeaker = 'setSinkId' in HTMLMediaElement.prototype

function saved(): AudioSettings {
  try {
    // the second key holds the choices made before the rename to Jarvis
    const kept = localStorage.getItem(KEY) ?? localStorage.getItem(['voice', 'workspace.audio'].join('-'))
    return { ...DEFAULTS, ...JSON.parse(kept ?? '{}') }
  } catch {
    return DEFAULTS
  }
}

/** Opens the chosen microphone, or the default one when the chosen one is gone. */
export async function openMic(settings: AudioSettings): Promise<MediaStream> {
  const { echoCancellation, noiseSuppression, autoGainControl } = settings
  const processing = { echoCancellation, noiseSuppression, autoGainControl }
  if (settings.mic) {
    try {
      return await navigator.mediaDevices.getUserMedia({ audio: { ...processing, deviceId: { exact: settings.mic } } })
    } catch (error) {
      const name = error instanceof DOMException ? error.name : ''
      if (name !== 'OverconstrainedError' && name !== 'NotFoundError') throw error
    }
  }
  return navigator.mediaDevices.getUserMedia({ audio: processing })
}

export async function playOn(player: HTMLAudioElement, settings: AudioSettings): Promise<void> {
  player.volume = settings.volume
  if (!canChooseSpeaker) return
  // a chosen speaker that is gone leaves the sound on the default one
  await player.setSinkId(settings.speaker).catch(() => player.setSinkId(''))
}

export function useAudioSettings() {
  const [settings, setSettings] = useState(saved)
  const [mics, setMics] = useState<Device[]>([])
  const [speakers, setSpeakers] = useState<Device[]>([])

  const change = useCallback((edit: Partial<AudioSettings>) => {
    setSettings(now => {
      const next = { ...now, ...edit }
      localStorage.setItem(KEY, JSON.stringify(next))
      return next
    })
  }, [])

  // the browser names the devices only after the operator allowed the microphone
  const refresh = useCallback(async () => {
    const all = (await navigator.mediaDevices?.enumerateDevices()) ?? []
    const of = (kind: MediaDeviceKind) =>
      all
        .filter(d => d.kind === kind && d.deviceId && d.deviceId !== 'default')
        .map(d => ({ id: d.deviceId, name: d.label || 'Unnamed device' }))
    setMics(of('audioinput'))
    setSpeakers(of('audiooutput'))
  }, [])

  useEffect(() => {
    void refresh()
    navigator.mediaDevices?.addEventListener('devicechange', refresh)
    return () => navigator.mediaDevices?.removeEventListener('devicechange', refresh)
  }, [refresh])

  return { settings, change, mics, speakers, refresh }
}

export type AudioControls = ReturnType<typeof useAudioSettings>
