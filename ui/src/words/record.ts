// One take from the microphone, through the same processing as the live voice.

import { type AudioSettings, openMic } from '../useAudioSettings'

const RATE = 16_000
const LONGEST_MS = 5000

export type Recording = { stop: () => void; sound: Promise<Float32Array> }

/** Records until stop() or the time limit, and gives mono sound at 16 kHz. */
export async function record(settings: AudioSettings): Promise<Recording> {
  const stream = await openMic(settings)
  const release = () => stream.getTracks().forEach(track => track.stop())
  let recorder: MediaRecorder
  try {
    recorder = new MediaRecorder(stream)
  } catch (error) {
    release()
    throw error
  }
  const pieces: Blob[] = []
  recorder.ondataavailable = event => pieces.push(event.data)
  const stopped = new Promise<void>((resolve, reject) => {
    recorder.onstop = () => resolve()
    recorder.onerror = () => reject(new Error('The recording failed.'))
  })
  const stop = () => {
    if (recorder.state !== 'inactive') recorder.stop()
  }
  const timer = setTimeout(stop, LONGEST_MS)
  recorder.start()
  const sound = (async () => {
    try {
      await stopped
    } finally {
      clearTimeout(timer)
      release()
    }
    const context = new AudioContext()
    try {
      const decoded = await context.decodeAudioData(await new Blob(pieces).arrayBuffer())
      const out = new OfflineAudioContext(1, Math.max(1, Math.ceil(decoded.duration * RATE)), RATE)
      const source = out.createBufferSource()
      source.buffer = decoded
      source.connect(out.destination)
      source.start()
      return (await out.startRendering()).getChannelData(0)
    } finally {
      void context.close()
    }
  })()
  return { stop, sound }
}
