"""A page to try noise filters on the live microphone: unmute, and see for each filter
whether Jarvis's speech detector (Silero, the one the voice uses) says it hears speech.

    uv run --no-sync python scripts/noise_lab.py

Stand where the fan is and stay quiet: a filter that shows "listening" then is one that
would make Jarvis start a turn on the fan. Then speak: it should light up. The same sound goes
through every filter at once. The sliders are the detector's own settings, and "Use in Jarvis"
saves the filter and the sliders for the voice, which reads them when it starts.

The microphone's own noise suppression, echo cancellation and gain control are switches too.
They start on, as Jarvis has them unless you changed its Audio panel: keep them the same as
there, or what you see here is not what Jarvis hears. Try the gain control off in both: it
lifts a steady fan when you are quiet.

Under each filter are its transcripts: what Whisper makes of each stretch the detector calls
speech, cut as the voice cuts it, with the word hint. It leaves out the end-of-turn model and
the language check. This loads Whisper a second time beside a running Jarvis (--no-transcripts
turns it off).

Nothing is stored except what you save. The room recording stays in memory until you save it."""

# ruff: noqa: E501  (the page below has long lines)

from __future__ import annotations

import argparse
import asyncio
import json
import queue
import secrets
import threading
import time
import webbrowser
from collections import deque
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams, VADState

from jarvis import settings
from jarvis.workspace import noise, stt
from jarvis.workspace.vocabulary import Vocabulary
from jarvis.workspace.voice import PAUSE_SECONDS

PORT = 7863
LONGEST_BYTES = noise.RATE * 2 * 4  # one post: four seconds
MOST_ROOM = noise.RATE * 30  # of the fan alone
RECENT = 8  # posts, about a second
SPEAKING = (VADState.SPEAKING, VADState.STARTING)
PRE_ROLL = noise.RATE * 2  # bytes kept from before speech is found: a second, as pipecat does
PADDING = bytes(noise.RATE)  # half a second of silence at the end of each clip, as pipecat does
LONGEST_CLIP = noise.RATE * 2 * 30
MOST_WAITING = 25  # clips to transcribe: more, and the lab is too far behind to be of use
LINES = 6  # transcripts kept for each filter


class Transcriber:
    """Turns clips into text, one at a time, beside the listening."""

    def __init__(self, words: Callable[[np.ndarray], str]) -> None:
        self.words = words
        self.wanted: queue.Queue[tuple[bytes, dict[str, str]]] = queue.Queue()
        threading.Thread(target=self._work, daemon=True).start()

    def add(self, pcm: bytes, line: dict[str, str]) -> None:
        if self.wanted.qsize() >= MOST_WAITING:
            line.update(text="", note="skipped: transcription is behind")
        else:
            self.wanted.put((pcm, line))

    def _work(self) -> None:
        while True:
            pcm, line = self.wanted.get()
            try:
                sound = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
                heard = self.words(sound)
                note = ""
                if not heard:
                    note = "no words"
                elif stt.lone_thanks(heard) or stt.from_the_list(heard):
                    note = "Jarvis would ignore this"
                line.update(text=heard, note=note)
            except Exception as error:
                line.update(text="", note=f"failed: {type(error).__name__}")
            finally:
                self.wanted.task_done()


class Lane:
    """One filter, with its own speech detector."""

    def __init__(self, key: str, profile: np.ndarray | None, params: VADParams) -> None:
        self.key = key
        self.stream = noise.make(key, profile)
        self.vad = SileroVADAnalyzer(params=params)
        self.vad.set_sample_rate(noise.RATE)
        self.listening = False
        self.heard = 0  # times it began to listen
        self.seconds = 0.0  # time spent listening
        # the last second: dBFS of what it hears after the filter, and what the detector measured
        self.levels: deque[float] = deque(maxlen=RECENT)
        self.speech: deque[float] = deque(maxlen=RECENT)
        self.volumes: deque[float] = deque(maxlen=RECENT)
        self.now_speech: list[float] = []
        self.now_volume: list[float] = []
        self._watch()
        self.before = b""  # the latest second, for the start of a clip
        self.clip: bytearray | None = None  # while it hears speech
        self.lines: deque[dict[str, str]] = deque(maxlen=LINES)

    def collect(self, data: bytes, state: VADState) -> bytes:
        """Gather the sound of one stretch of speech. Returns the whole of it when it ends."""
        if self.clip is None:
            self.before = (self.before + data)[-PRE_ROLL:]
            if state == VADState.SPEAKING:
                self.clip = bytearray(self.before)
            return b""
        self.clip += data
        if state != VADState.QUIET and len(self.clip) < LONGEST_CLIP:
            return b""
        done, self.clip, self.before = bytes(self.clip) + PADDING, None, b""
        return done

    def _watch(self) -> None:
        """Note the two numbers the detector compares with the sliders."""
        confidence, volume = self.vad.voice_confidence, self.vad._get_smoothed_volume

        def watched_confidence(buffer: bytes) -> float:
            value = confidence(buffer)
            self.now_speech.append(float(np.squeeze(value)))
            return value

        def watched_volume(buffer: bytes) -> float:
            value = volume(buffer)
            self.now_volume.append(float(value))
            return value

        self.vad.voice_confidence = watched_confidence
        self.vad._get_smoothed_volume = watched_volume


class Lab:
    def __init__(self, folder: Path, words: Callable[[np.ndarray], str] | None = None) -> None:
        self.folder = folder
        self.transcriber = Transcriber(words) if words else None
        self.transcribing = words is not None
        self.lock = threading.Lock()
        self.loop = asyncio.new_event_loop()
        self.saved = noise.Settings.load(folder)
        self.params = VADParams(
            confidence=self.saved.confidence,
            min_volume=self.saved.min_volume,
            stop_secs=PAUSE_SECONDS,
        )
        self.profile = noise.saved_profile(folder)
        self.room: list[np.ndarray] | None = None
        self.received = 0  # pieces of sound
        self.silent = 0  # of them, the latest ones that were nothing but zeros
        self.lanes: dict[str, Lane] = {}
        self.errors: dict[str, str] = {}
        self.rebuild()

    def rebuild(self) -> None:
        with self.lock:
            self.lanes.clear()
            self.errors.clear()
            for key in noise.KINDS:
                try:
                    self.lanes[key] = Lane(key, self.profile, self.params)
                except ValueError as error:
                    self.errors[key] = str(error).partition(": ")[2] or str(error)

    def feed(self, pcm: bytes) -> None:
        sound = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
        seconds = len(sound) / noise.RATE
        with self.lock:
            self.received += 1
            self.silent = 0 if np.any(sound) else self.silent + 1
            if self.room is not None:
                self.room.append(sound)
            for lane in self.lanes.values():
                made = lane.stream.process(sound)
                lane.levels.append(20 * float(np.log10(np.sqrt(np.mean(made**2)) + 1e-9)))
                lane.now_speech.clear()
                lane.now_volume.clear()
                data = (np.clip(made, -1, 1) * 32767).astype(np.int16).tobytes()
                state = self.loop.run_until_complete(lane.vad.analyze_audio(data))
                if lane.now_speech:
                    lane.speech.append(max(lane.now_speech))
                    lane.volumes.append(max(lane.now_volume, default=0.0))
                clip = lane.collect(data, state)
                if clip and self.transcriber and self.transcribing:
                    line = {"at": time.strftime("%H:%M:%S"), "text": "", "note": "transcribing..."}
                    lane.lines.append(line)
                    self.transcriber.add(clip, line)
                now = state in SPEAKING
                if now and not lane.listening:
                    lane.heard += 1
                lane.listening = now
                lane.seconds += seconds if now else 0.0

    def set_vad(self, confidence: float, min_volume: float) -> None:
        self.params = VADParams(
            confidence=min(0.95, max(0.3, confidence)),
            min_volume=min(0.9, max(0.0, min_volume)),
            stop_secs=PAUSE_SECONDS,
        )
        with self.lock:
            for lane in self.lanes.values():
                lane.vad.set_params(self.params)

    def record_room(self, start: bool) -> str:
        """Start recording the fan alone, or stop and make the profile from it."""
        with self.lock:
            if start:
                self.room = []
                return ""
            sound = np.concatenate(self.room) if self.room else np.zeros(0)
            self.room = None
        try:
            self.profile = noise.profile_of(sound[:MOST_ROOM])
        except ValueError as error:
            return str(error)
        self.folder.mkdir(parents=True, exist_ok=True)
        np.save(self.folder / noise.PROFILE, self.profile)
        self.rebuild()
        return ""

    def reset(self) -> None:
        with self.lock:
            for lane in self.lanes.values():
                lane.heard, lane.seconds, lane.listening = 0, 0.0, False
                lane.before, lane.clip = b"", None
                lane.lines.clear()
                lane.stream.reset()

    def use(self, key: str) -> str:
        if key not in self.lanes:
            return "That filter is not running here."
        noise.Settings(key, self.params.confidence, self.params.min_volume).save(self.folder)
        self.saved = noise.Settings.load(self.folder)
        return ""

    def state(self) -> dict[str, object]:
        with self.lock:
            return {
                "filters": [
                    {
                        "key": key,
                        "label": kind.label,
                        "about": kind.about,
                        "error": self.errors.get(key, ""),
                        "lines": [dict(line) for line in lane.lines]
                        if (lane := self.lanes.get(key))
                        else [],
                        "listening": lane.listening if (lane := self.lanes.get(key)) else False,
                        "heard": lane.heard if lane else 0,
                        "seconds": round(lane.seconds, 1) if lane else 0,
                        "level": round(max(lane.levels, default=-120)) if lane else -120,
                        "speech": round(max(lane.speech, default=0.0), 2) if lane else 0,
                        "volume": round(max(lane.volumes, default=0.0), 2) if lane else 0,
                    }
                    for key, kind in noise.KINDS.items()
                ],
                "vad": {"confidence": self.params.confidence, "min_volume": self.params.min_volume},
                "saved": self.saved.filter,
                "profile": self.profile is not None,
                "recording": self.room is not None,
                "transcripts": self.transcribing if self.transcriber else None,
                "received": self.received,
                "silent": self.silent >= RECENT,
            }


PAGE = """<!doctype html><meta charset=utf-8><title>Noise lab</title>
<style>
body{font:15px system-ui;max-width:760px;margin:24px auto;padding:0 16px;background:#14161a;color:#e6e6e6}
h1{font-size:20px}small,.about{color:#9aa}
.row{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin:10px 0}
.line{margin-top:4px}.line small{margin-right:6px}.card{display:flex;gap:14px;align-items:center;border:1px solid #333;border-radius:10px;padding:10px 14px;margin:8px 0}
.card.on{border-color:#e5484d;background:#2a1517}.card.off{opacity:.5}
.dot{width:14px;height:14px;border-radius:50%;background:#3a3f47;flex:none}.on .dot{background:#e5484d}
.grow{flex:1}.num{font-variant-numeric:tabular-nums;text-align:right;min-width:92px}
#status{border:1px solid #333;border-radius:10px;padding:10px 14px;margin:10px 0}
meter{width:220px;height:12px;vertical-align:middle}select{background:#3a3f47;color:#e6e6e6;border:0;border-radius:6px;padding:6px}
button{background:#2b6cb0;color:#fff;border:0;border-radius:6px;padding:7px 12px;font:inherit;cursor:pointer}
button.alt{background:#3a3f47}button.on{background:#e5484d}
input[type=range]{width:200px}.err{color:#e5a14d}
</style>
<h1>Noise lab</h1>
<p class=about>Unmute, stay quiet where the fan is, and watch: a red filter hears speech in the noise, so Jarvis would start listening. Then speak, and it should turn red. The same sound goes through every filter.</p>
<div class=row>
 <button id=mic>Unmute</button>
 <label><input type=checkbox id=ns> browser noise suppression</label>
 <label><input type=checkbox id=agc> auto gain</label>
 <label><input type=checkbox id=ec> echo cancellation</label>
 <label><input type=checkbox id=tr> transcripts</label>
 <button class=alt id=clear>Reset</button>
</div>
<small>Keep these three as in Jarvis's Audio panel, or the lab does not hear what Jarvis hears. Record the fan again after changing them.</small>
<div class=row><label>Microphone <select id=device><option value="">default</option></select></label></div>
<div id=status><meter id=meter min=-80 max=0 value=-80></meter> <span id=mine>muted</span><br><small id=sent></small></div>
<div id=filters></div>
<div class=row>
 <label>Sensitivity: confidence <input type=range id=conf min=0.3 max=0.95 step=0.01> <span id=confv></span></label>
 <label>minimum volume <input type=range id=vol min=0 max=0.9 step=0.01> <span id=volv></span></label>
</div>
<small>Higher confidence and volume: the fan is less likely to count, and so is quiet speech.</small>
<div class=row>
 <button class=alt id=room>Record the fan alone</button><span id=roomv class=about></span>
</div>
<small>Stay quiet for 5 to 10 seconds with the fan on. It gives "Gate with a room profile" something to learn.</small>
<p id=msg class=err></p>
<script>
const token=new URLSearchParams(location.search).get('token')||'';
const post=(p,b)=>fetch(p,{method:'POST',headers:{'x-token':token},body:b,signal:AbortSignal.timeout(3000)}).then(r=>r.ok?r.json().catch(()=>({})):r.text().then(t=>{throw new Error(t)}));
const get=p=>fetch(p,{headers:{'x-token':token},signal:AbortSignal.timeout(3000)}).then(r=>{if(!r.ok)throw new Error('refused');return r.json()});
const $=i=>document.getElementById(i);
let ctx=null,stream=null,node=null,chain=Promise.resolve(),state=null,sent=0,sendError='',level=-120,chunks=0,waiting=0;
$('ns').checked=true;$('agc').checked=true;$('ec').checked=true; // as Jarvis opens it, unless changed in its Audio panel
async function devices(){
 const list=(await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind==='audioinput'&&d.label),now=$('device').value;
 $('device').innerHTML='<option value="">default</option>'+list.map(d=>`<option value="${d.deviceId}">${d.label.replace(/</g,'')}</option>`).join('');
 $('device').value=now;
}
async function start(){
 // made inside the click, or some browsers keep it suspended and no sound ever comes
 ctx=new AudioContext({sampleRate:16000});ctx.resume();
 $('mic').textContent='Mute';$('mic').className='on';$('msg').textContent='';chunks=0;
 const wanted={noiseSuppression:$('ns').checked,autoGainControl:$('agc').checked,echoCancellation:$('ec').checked,channelCount:1};
 if($('device').value)wanted.deviceId={exact:$('device').value};
 stream=await navigator.mediaDevices.getUserMedia({audio:wanted});
 await devices();
 const src=ctx.createMediaStreamSource(stream);
 node=ctx.createScriptProcessor(2048,1,1);
 node.onaudioprocess=e=>{const f=e.inputBuffer.getChannelData(0),p=new Int16Array(f.length);let sum=0;
  for(let i=0;i<f.length;i++){p[i]=Math.max(-1,Math.min(1,f[i]))*32767;sum+=f[i]*f[i]}
  level=Math.max(-120,10*Math.log10(sum/f.length+1e-12));chunks++;
  if(waiting>16)return; // two seconds behind: drop, so the page shows what is heard now
  waiting++;chain=chain.then(()=>post('/audio',p.buffer)).then(()=>{sent++;sendError=''}).catch(e=>{sendError=e.message}).finally(()=>waiting--);};
 src.connect(node);node.connect(ctx.destination);
}
function stop(){node&&node.disconnect();stream&&stream.getTracks().forEach(t=>t.stop());ctx&&ctx.close();ctx=node=stream=null;level=-120;$('mic').textContent='Unmute';$('mic').className='';}
const failed=e=>{stop();$('msg').textContent='The microphone: '+e.name+': '+e.message};
$('mic').onclick=()=>ctx?stop():start().catch(failed);
for(const i of ['ns','agc','ec','device'])$(i).onchange=()=>{if(ctx){stop();start().catch(failed)}};
setInterval(()=>{
 $('meter').value=Math.max(-80,level);
 const track=stream&&stream.getAudioTracks()[0];
 let text='muted';
 if(ctx&&!track)text='waiting for the browser to allow the microphone (look for its prompt by the address bar)';
 else if(ctx&&ctx.state!=='running')text='the browser has the audio paused ('+ctx.state+'): click anywhere on the page';
 else if(ctx&&!chunks)text='the microphone is open but gives no sound yet';
 else if(ctx&&state&&state.silent)text='the microphone gives pure silence: check it is not muted, and macOS Settings > Privacy & Security > Microphone allows this browser';
 else if(ctx)text='hearing '+(track.label||'the microphone')+', '+Math.round(level)+' dB';
 $('mine').textContent=text;
 $('sent').textContent=sendError?'sending to the lab fails: '+sendError:(ctx?'pieces sent '+sent+', the lab has '+(state?state.received:0):'');
},150);
document.addEventListener('click',()=>ctx&&ctx.resume());
$('tr').onchange=()=>post('/transcripts?on='+($('tr').checked?1:0),'');
$('clear').onclick=()=>post('/reset','');
let sliding=false;
function vad(){sliding=false;post('/vad',JSON.stringify({confidence:+$('conf').value,min_volume:+$('vol').value}))}
for(const i of ['conf','vol'])$(i).oninput=()=>{sliding=true;$(i+'v').textContent=$(i).value;vad()};
$('room').onclick=async()=>{
 try{if(state&&state.recording){const r=await post('/room?start=0','');$('msg').textContent=r.error||''}else{if(!ctx)await start();await post('/room?start=1','')}}
 catch(e){$('msg').textContent=e.message}};
function card(f){
 const e=document.createElement('div');e.dataset.key=f.key;
 e.innerHTML=`<div class=dot></div><div class=grow><b>${f.label}</b> <span class=about>${f.about}</span><br><small data-why></small><div data-lines></div></div><div class=num><span data-now></span><br><small data-count></small></div><button class=alt>Use in Jarvis</button>`;
 e.querySelector('button').onclick=async()=>{try{await post('/use?filter='+f.key,'');$('msg').textContent='Saved. Restart Jarvis voice for it to apply.'}catch(x){$('msg').textContent=x.message}};
 $('filters').appendChild(e);return e;
}
function draw(){
 const s=state;if(!s)return;
 for(const f of s.filters){
  const e=document.querySelector(`[data-key="${f.key}"]`)||card(f),q=x=>e.querySelector(x),button=q('button');
  e.className='card'+(f.listening?' on':'')+(f.error?' off':'');
  q('[data-why]').textContent=f.error?f.error:`speech ${f.speech.toFixed(2)} (needs ${s.vad.confidence.toFixed(2)}), volume ${f.volume.toFixed(2)} (needs ${s.vad.min_volume.toFixed(2)}), ${f.level} dB`;
  q('[data-now]').textContent=f.error?'':(f.listening?'listening':'quiet');
  q('[data-count]').textContent=f.error?'':f.heard+' times, '+f.seconds+' s';
  const box=q('[data-lines]'),sig=JSON.stringify(f.lines);
  if(box.dataset.sig!==sig){box.dataset.sig=sig;box.replaceChildren(...f.lines.slice().reverse().map(l=>{
   const row=document.createElement('div'),at=document.createElement('small'),text=document.createElement('span'),note=document.createElement('small');
   row.className='line';at.textContent=l.at;text.textContent=l.text+' ';note.textContent=l.note;row.append(at,text,note);return row}))}
  button.hidden=!!f.error;button.textContent=s.saved===f.key?'In use':'Use in Jarvis';
 }
 $('tr').disabled=s.transcripts===null;$('tr').checked=!!s.transcripts;
 if(!sliding){$('conf').value=s.vad.confidence;$('vol').value=s.vad.min_volume;$('confv').textContent=s.vad.confidence;$('volv').textContent=s.vad.min_volume}
 $('room').textContent=s.recording?'Stop recording':'Record the fan alone';$('room').className=s.recording?'on':'alt';
 $('roomv').textContent=s.recording?'recording the fan...':(s.profile?'a room profile is saved':'no room profile yet');
}
setInterval(async()=>{try{state=await get('/state');draw()}catch(e){$('msg').textContent='Lost the lab. Run the script again and open the new address it prints.'}},300);
</script>"""


def serve(port: int, token: str, lab: Lab) -> ThreadingHTTPServer:
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class Server(ThreadingHTTPServer):
        request_queue_size = 64  # many small requests: none should wait for a free place

    class Handler(BaseHTTPRequestHandler):
        timeout = 10

        def log_message(self, *args: object) -> None:
            pass

        def answer(self, status: int, body: bytes, kind: str = "application/json") -> None:
            self.send_response(status)
            self.send_header("content-type", f"{kind}; charset=utf-8")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def allowed(self) -> bool:
            given = self.headers.get("x-token", "")
            ok = self.headers.get("host") in hosts and secrets.compare_digest(
                given.encode(), token.encode()
            )
            if not ok:
                self.answer(403, b"Open the address the script printed.", "text/plain")
            return ok

        def do_GET(self) -> None:
            if self.headers.get("host") not in hosts:
                return self.answer(403, b"", "text/plain")
            if self.path.split("?")[0] == "/":
                return self.answer(200, PAGE.encode(), "text/html")
            if self.path == "/state" and self.allowed():
                self.answer(200, json.dumps(lab.state()).encode())

        def do_POST(self) -> None:
            if not self.allowed():
                return
            size = int(self.headers.get("content-length") or 0)
            if size > LONGEST_BYTES:
                return self.answer(413, b"Too much sound at once.", "text/plain")
            body = self.rfile.read(size)
            path, _, query = self.path.partition("?")
            if path == "/audio":
                if not size or size % 2:
                    return self.answer(400, b"Not 16-bit sound.", "text/plain")
                lab.feed(body)
                return self.answer(200, b"{}")
            if path == "/reset":
                lab.reset()
                return self.answer(200, b"{}")
            if path == "/transcripts":
                lab.transcribing = lab.transcriber is not None and query == "on=1"
                return self.answer(200, b"{}")
            if path == "/vad":
                try:
                    given = json.loads(body)
                    lab.set_vad(float(given["confidence"]), float(given["min_volume"]))
                except (ValueError, KeyError, TypeError):
                    return self.answer(400, b"Not a setting.", "text/plain")
                return self.answer(200, b"{}")
            if path == "/room":
                error = lab.record_room(query == "start=1")
                return self.answer(200, json.dumps({"error": error}).encode())
            if path == "/use":
                error = lab.use(query.removeprefix("filter="))
                if error:
                    return self.answer(400, error.encode(), "text/plain")
                return self.answer(200, b"{}")
            self.answer(404, b"", "text/plain")

    return Server(("127.0.0.1", port), Handler)


def main() -> None:
    parser = argparse.ArgumentParser(description="Try noise filters on the live microphone.")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--no-transcripts", action="store_true", help="do not load Whisper")
    options = parser.parse_args()
    words = None
    if not options.no_transcripts:
        if stt.use_mlx(settings.environment()):
            hint = Vocabulary(settings.CONFIG_DIR / "workspace-vocabulary.json").hint
            words = lambda sound: stt.transcribe(sound, False, hint())  # noqa: E731
        else:
            print("No transcripts: Whisper on the Mac GPU is not available here.")
    lab = Lab(settings.CONFIG_DIR, words)
    token = secrets.token_urlsafe(16)
    server = serve(options.port, token, lab)
    address = f"http://127.0.0.1:{options.port}/?token={token}"
    print(f"Open {address}\nPress Control+C when you are done.")
    webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
