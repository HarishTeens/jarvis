import { useCallback, useEffect, useRef, useState } from 'react'

export type Link = 'off' | 'connecting' | 'on'

const PING_MS = 1000
const GATHER_MS = 3000
const CONNECT_MS = 60_000 // the first connection loads the speech models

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
export function useVoice() {
  const [link, setLink] = useState<Link>('off')
  const [muted, setMuted] = useState(false)
  const [problem, setProblem] = useState('')
  const call = useRef<{ close: () => void; mic?: MediaStream } | null>(null)

  const stop = useCallback(() => {
    call.current?.close()
    call.current = null
    setLink('off')
    setMuted(false)
  }, [])

  const start = useCallback(async () => {
    if (call.current) return
    setProblem('')
    setLink('connecting')
    const pc = new RTCPeerConnection({ iceServers: [] })
    const speaker = new Audio()
    let ping: number | undefined
    let limit: number | undefined
    const session: { close: () => void; mic?: MediaStream } = {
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
      const mic = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      })
      if (call.current !== session) return mic.getTracks().forEach(track => track.stop())
      session.mic = mic
      // the server expects audio first, then video
      pc.addTransceiver(mic.getAudioTracks()[0]!, { direction: 'sendrecv' })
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
  }, [stop])

  const toggleMute = useCallback(() => {
    setMuted(now => {
      call.current?.mic?.getAudioTracks().forEach(track => (track.enabled = now))
      return !now
    })
  }, [])

  useEffect(() => stop, [stop])

  return { link, muted, problem, start, stop, toggleMute }
}
