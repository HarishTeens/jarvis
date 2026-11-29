import { useCallback, useEffect, useRef, useState } from 'react'
import { type AudioControls, openMic, playOn } from './useAudioSettings'

export type Link = 'off' | 'connecting' | 'on'

const PING_MS = 1000
const GATHER_MS = 3000
const CONNECT_MS = 60_000 // the first connection loads the speech models

type Call = { close: () => void; speaker: HTMLAudioElement; mic?: MediaStream; sender?: RTCRtpSender }

/** Waits for the local ICE candidates, so one request carries the whole offer. */
function gathered(pc: RTCPeerConnection): Promise<void> {
  return new Promise(resolve => {
    if (pc.iceGatheringState === 'complete') return resolve()
    const timer = window.setTimeout(resolve, GATHER_MS)
    pc.addEventListener('icegatheringstatechange', () => {
      if (pc.iceGatheringState !== 'complete') return
      window.clearTimeout(timer)
      resolve()
    })
  })
}

/** The microphone and the agent's voice over WebRTC to this computer. It uses only the
 *  browser's own WebRTC: no outside script, ICE server or telemetry. */
export function useVoice({ settings, refresh }: AudioControls) {
  const [link, setLink] = useState<Link>('off')
  const [muted, setMuted] = useState(false)
  const [problem, setProblem] = useState('')
  const [mic, setMic] = useState<MediaStream | null>(null)
  const call = useRef<Call | null>(null)
  const chosen = useRef(settings)
  chosen.current = settings
  const silenced = useRef(false)
  silenced.current = muted
  const [lost, setLost] = useState(0) // counts microphones that went away during a call

  const stop = useCallback(() => {
    call.current?.close()
    call.current = null
    setLink('off')
    setMuted(false)
    setMic(null)
  }, [])

  // a new microphone takes the old one's place in the call, with no reconnect
  const use = useCallback(
    (session: Call, stream: MediaStream) => {
      const track = stream.getAudioTracks()[0]!
      track.enabled = !silenced.current
      track.onended = () => setLost(count => count + 1)
      session.mic = stream
      setMic(stream)
      void refresh()
    },
    [refresh],
  )

  const start = useCallback(async () => {
    if (call.current) return
    setProblem('')
    setLink('connecting')
    const pc = new RTCPeerConnection({ iceServers: [] })
    const speaker = new Audio()
    let ping: number | undefined
    let limit: number | undefined
    const session: Call = {
      speaker,
      close: () => {
        window.clearInterval(ping)
        window.clearTimeout(limit)
        session.mic?.getTracks().forEach(track => track.stop())
        speaker.srcObject = null
        pc.close()
      },
    }
    call.current = session
    const fail = (why: string) => {
      if (call.current !== session) return
      stop()
      setProblem(why)
    }
    try {
      // echo cancellation keeps the agent's voice out of the microphone
      const opened = await openMic(chosen.current)
      if (call.current !== session) return opened.getTracks().forEach(track => track.stop())
      use(session, opened)
      await playOn(speaker, chosen.current)
      // the server expects audio first, then video
      session.sender = pc.addTransceiver(opened.getAudioTracks()[0]!, { direction: 'sendrecv' }).sender
      pc.addTransceiver('video', { direction: 'sendrecv' })
      pc.ontrack = event => {
        if (event.track.kind !== 'audio') return
        speaker.srcObject = new MediaStream([event.track])
        speaker.play().catch(() => setProblem('The browser blocked sound. Turn voice off and on.'))
      }
      const channel = pc.createDataChannel('signalling')
      channel.onopen = () => {
        window.clearTimeout(limit)
        // the server counts the connection as live while pings arrive
        ping = window.setInterval(() => channel.send(`ping: ${Date.now()}`), PING_MS)
        setLink('on')
      }
      channel.onclose = () => fail('Voice disconnected.')
      pc.onconnectionstatechange = () => {
        if (pc.connectionState === 'failed') fail('Voice disconnected.')
      }
      await pc.setLocalDescription(await pc.createOffer())
      await gathered(pc)
      limit = window.setTimeout(() => fail('Voice could not connect.'), CONNECT_MS)
      const reply = await fetch('/api/offer', {
        method: 'POST',
        headers: {
          'content-type': 'application/json',
          'x-voice-workspace': document.querySelector<HTMLMetaElement>('meta[name=token]')?.content ?? '',
        },
        body: JSON.stringify({ sdp: pc.localDescription!.sdp, type: pc.localDescription!.type }),
      })
      if (!reply.ok) throw new Error((await reply.json().catch(() => ({}))).detail ?? `HTTP ${reply.status}`)
      const answer = await reply.json()
      if (call.current === session) await pc.setRemoteDescription({ sdp: answer.sdp, type: answer.type })
    } catch (error) {
      fail(
        /permission|denied|notallowed/i.test(String(error))
          ? 'Allow the microphone for this page, then try again.'
          : `Voice could not connect: ${error instanceof Error ? error.message : error}`,
      )
    }
  }, [stop, use])

  const { mic: device, echoCancellation, noiseSuppression, autoGainControl, speaker, volume } = settings
  const wanted = JSON.stringify([device, echoCancellation, noiseSuppression, autoGainControl, lost])
  const applied = useRef(wanted)
  useEffect(() => {
    const session = call.current
    // a call that still starts reads the newest choice itself, or is switched once it can be
    if (!session?.sender || link === 'off') {
      if (!session) applied.current = wanted
      return
    }
    if (applied.current === wanted) return
    applied.current = wanted
    openMic(chosen.current)
      .then(async next => {
        // a later choice or the end of the call makes this one stale
        if (call.current !== session || applied.current !== wanted) {
          return next.getTracks().forEach(track => track.stop())
        }
        await session.sender!.replaceTrack(next.getAudioTracks()[0]!)
        session.mic?.getTracks().forEach(track => track.stop())
        use(session, next)
        setProblem('')
      })
      .catch(error => setProblem(`The microphone did not change: ${error.message}`))
  }, [wanted, link, use])

  useEffect(() => {
    if (call.current) void playOn(call.current.speaker, chosen.current)
  }, [speaker, volume])

  const toggleMute = useCallback(() => {
    setMuted(now => {
      call.current?.mic?.getAudioTracks().forEach(track => (track.enabled = now))
      return !now
    })
  }, [])

  useEffect(() => stop, [stop])

  return { link, muted, problem, mic, start, stop, toggleMute }
}
