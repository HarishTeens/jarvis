"""A reading test of the workspace's speech recognition: you read words, phrases, sentences
and paragraphs aloud, and it reports what Whisper made of each.

    uv run --no-sync python scripts/whisper_test.py            record in the browser
    uv run --no-sync python scripts/whisper_test.py --report   score the saved takes again

It changes nothing in Jarvis. Each take is transcribed three ways:

  live     cut into clips by the voice's own speech detector and settings, with the word hint
  whole    the take in one piece, with the word hint
  no hint  cut as live, without the word hint

It differs from the live voice in two ways: the sound does not pass through WebRTC, and the
end-of-turn model and the text filters after Whisper are left out.

Everything stays on this computer. The takes and the report are in the folder below, which
only your user account can open, until you delete it."""

# ruff: noqa: E501  (the page below has long lines)

from __future__ import annotations

import argparse
import asyncio
import json
import os
import queue
import secrets
import statistics
import threading
import time
import wave
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams, VADState

from jarvis import settings
from jarvis.calibration import RATE, errors, words
from jarvis.workspace import stt
from jarvis.workspace.vocabulary import Vocabulary
from jarvis.workspace.voice import PAUSE_SECONDS

FOLDER = settings.CONFIG_DIR / "whisper-test"
PORT = 7862
PRE_ROLL = int(RATE * 1.0)  # what pipecat keeps from before speech is detected
PADDING = int(RATE * 0.5)  # the silence pipecat appends to each clip
LONGEST_BYTES = RATE * 2 * 150
RUNS = ("live", "whole", "no hint")

# no digits: "twenty" heard as "20" would count as a mistake
ITEMS: dict[str, tuple[str, ...]] = {
    "word": (
        "Stop.",
        "Yes.",
        "No.",
        "Cancel.",
        "Commit.",
        "Push.",
        "Merge.",
        "Branch.",
        "Session.",
        "Canvas.",
        "Jarvis.",
        "Claude.",
        "Whisper.",
        "Kokoro.",
        "Orchestrator.",
        "Staging.",
        "Remote.",
        "Rebase.",
        "GitHub.",
        "AirPods.",
    ),
    "phrase": (
        "Commit and push.",
        "Do not push.",
        "Push to main.",
        "Open a new tab.",
        "Close that tab.",
        "Check the logs.",
        "Ask the other session.",
        "Add a reminder.",
        "Read my notes.",
        "Switch the model.",
        "Run the tests again.",
        "Not that branch.",
    ),
    "sentence": (
        "What was I working on yesterday?",
        "Ask the Jarvis session to run the tests, but do not fix anything yet.",
        "Rename this tab to release notes and move it to the front.",
        "The reply started before I had finished the second half of my request.",
        "Open a pull request against staging once the review is done.",
        "Report what you find first, and wait for me before changing any code.",
        "My AirPods were not connected, so the laptop microphone picked me up.",
        "Which session is waiting for my approval right now?",
        "Remind me tomorrow morning to review the error report from the orchestrator.",
        "No, not that one. I meant the older copy of the spreadsheet.",
    ),
    "paragraph": (
        "I want to look at how the voice pipeline behaves today. First, check whether any "
        "lines appeared in the chat that I never said. Then compare the time each one was "
        "recorded with the time its text showed up. Do not change any code yet. Just tell "
        "me what you find.",
        "The last release went out with two problems. The tabs lost their order after a "
        "restart, and the notes pane did not open for older sessions. Ask the session to "
        "fix both, write a test for each, and then commit the changes without pushing "
        "them to the remote.",
        "When I think out loud, I sometimes pause in the middle of a sentence, and then "
        "carry on a moment later. I would like Jarvis to wait until I am really done. If "
        "it starts to answer too early, it should drop that answer and listen to the rest "
        "of what I have to say.",
    ),
}
ALL = [(kind, text) for kind, texts in ITEMS.items() for text in texts]


async def cuts(sound: np.ndarray) -> list[np.ndarray]:
    """The clips the live voice would send to Whisper for this take, as 16-bit sound."""
    analyzer = SileroVADAnalyzer(sample_rate=RATE, params=VADParams(stop_secs=PAUSE_SECONDS))
    analyzer.set_sample_rate(RATE)
    step = 320  # 20 ms, as the sound arrives
    # the quiet after the take, so that speech that ran to the end also gets cut
    # and before it: the live detector has long been listening when you start to speak, and
    # a new one can miss a short word that comes at once
    before = np.zeros(int(RATE * 1.5), np.int16)
    heard = np.concatenate([before, sound, np.zeros(int(RATE * (PAUSE_SECONDS + 0.7)), np.int16)])
    found, start, speaking = [], 0, False
    for at in range(0, len(heard) - step + 1, step):
        state = await analyzer.analyze_audio(heard[at : at + step].tobytes())
        end = at + step
        if state == VADState.SPEAKING and not speaking:
            speaking = True
        elif state == VADState.QUIET and speaking:
            speaking = False
            found.append(np.concatenate([heard[start:end], np.zeros(PADDING, np.int16)]))
            start = end
        if not speaking:  # pipecat keeps only the pre-roll until speech is confirmed
            start = max(start, end - PRE_ROLL)
    await analyzer.cleanup()
    return found


def recognise(clips: list[np.ndarray], hint: str) -> dict:
    texts, segments, raws, took = [], [], [], 0.0
    for clip in clips:
        detail: dict = {}
        began = time.monotonic()
        text = stt.transcribe(clip.astype(np.float32) / 32768, False, hint, detail)
        took += time.monotonic() - began
        texts.append(text)
        raws.append(detail["raw"])
        segments += detail["segments"]
    return {
        "heard": " ".join(t for t in texts if t),
        "raw": " ".join(t for t in raws if t),
        "seconds": round(took, 2),
        "segments": segments,
    }


def score(number: int) -> dict:
    kind, said = ALL[number]
    with wave.open(str(FOLDER / f"{number + 1:02}.wav")) as file:
        sound = np.frombuffer(file.readframes(file.getnframes()), np.int16)
    hint = Vocabulary(settings.CONFIG_DIR / "workspace-vocabulary.json").hint()
    pieces = asyncio.run(cuts(sound))
    loud = float(np.sqrt(np.mean((sound.astype(np.float64) / 32768) ** 2)))
    result = {
        "number": number,
        "kind": kind,
        "said": said,
        "seconds": round(len(sound) / RATE, 1),
        "level": round(20 * float(np.log10(max(loud, 1e-6))), 1),
        "clips": len(pieces),
        "live": recognise(pieces, hint),
        "whole": recognise([sound], hint),
        "no hint": recognise(pieces, ""),
    }
    for run in RUNS:
        got = words(result[run]["heard"])
        result[run]["wrong"] = errors(words(said), got)
    return result


def report(results: list[dict]) -> str:
    lines = [
        "Whisper reading test",
        "",
        "Share of wrong words (errors can exceed 100% when words are added), and how many",
        "takes were exactly right. Case and punctuation do not count.",
        "",
        f"{'':10} {'takes':>5}  " + "  ".join(f"{run:>16}" for run in RUNS),
    ]
    groups = [(kind, [r for r in results if r["kind"] == kind]) for kind in ITEMS]
    for kind, group in [*groups, ("all", results)]:
        if not group:
            continue
        total = sum(len(words(r["said"])) for r in group)
        cells = []
        for run in RUNS:
            wrong = sum(r[run]["wrong"] for r in group) / total
            exact = sum(r[run]["wrong"] == 0 for r in group)
            cells.append(f"{wrong:>7.1%} {exact:>3}/{len(group):<3}")
        lines.append(f"{kind:10} {len(group):>5}  " + "  ".join(f"{c:>16}" for c in cells))
    unheard = [r for r in results if not r["clips"]]
    split = [r for r in results if r["clips"] > 1]
    lines += [
        "",
        f"The speech detector found nothing in {len(unheard)} takes"
        + (f": {', '.join(r['said'] for r in unheard)}" if unheard else "."),
        f"It cut {len(split)} takes into more than one clip.",
    ]
    heard = [r for r in results if r["clips"]]
    if heard:
        each = [r["live"]["seconds"] / r["clips"] for r in heard]
        lines.append(
            f"Whisper took {statistics.median(each):.1f}s for a clip (median), "
            f"{max(each):.1f}s at most. Other programs and full memory slow it."
        )
    lines += ["", "Do the scores tell right from wrong? Lowest average log probability in the"]
    lines.append("live run, median over takes:")
    for name, right in (("right", True), ("wrong", False)):
        low = [
            min(s["logprob"] for s in r["live"]["segments"])
            for r in results
            if r["live"]["segments"] and (r["live"]["wrong"] == 0) is right
        ]
        if low:
            lines.append(f"  {name:5} takes: {statistics.median(low):.2f} ({len(low)} takes)")
    lines += ["", "Mistakes:"]
    for r in results:
        if any(r[run]["wrong"] for run in RUNS):
            lines.append(f"\n[{r['kind']}] read: {r['said']}")
            lines.append(f"  clips {r['clips']}, level {r['level']} dB")
            for run in RUNS:
                mark = "ok" if not r[run]["wrong"] else f"{r[run]['wrong']} wrong"
                lines.append(f"  {run:8} ({mark}): {r[run]['heard'] or '(nothing)'}")
    return "\n".join(lines) + "\n"


def write(path: Path, data: bytes) -> None:
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(handle, "wb") as file:
        file.write(data)


class Scorer:
    """Scores takes one at a time, beside the reading."""

    def __init__(self) -> None:
        self.results: dict[int, dict] = {}
        self.failed = ""
        self._wanted: queue.Queue[int] = queue.Queue()
        threading.Thread(target=self._work, daemon=True).start()

    def add(self, number: int) -> None:
        self.results.pop(number, None)
        self._wanted.put(number)

    def _work(self) -> None:
        while True:
            number = self._wanted.get()
            try:
                self.results[number] = score(number)
            except Exception as error:
                self.failed = f"take {number + 1}: {type(error).__name__}: {error}"
            finally:
                self._wanted.task_done()

    def finish(self) -> str:
        self._wanted.join()
        results = [self.results[n] for n in sorted(self.results)]
        write(FOLDER / "results.json", json.dumps(results, indent=1).encode())
        text = report(results)
        if self.failed:
            text += f"\nA take was not scored: {self.failed}\n"
        write(FOLDER / "report.txt", text.encode())
        return text


PAGE = """<!doctype html><meta charset="utf-8"><title>Whisper reading test</title>
<style>
body{font:16px system-ui;max-width:720px;margin:40px auto;padding:0 20px}
#line{font-size:28px;line-height:1.45;min-height:200px}
button{font:inherit;padding:8px 16px;margin-right:8px}
.rec{background:#c62828;color:#fff;border:0;border-radius:6px}
fieldset{border:1px solid #ccc;border-radius:6px;margin:16px 0;font-size:14px}
pre{white-space:pre-wrap;font-size:13px}
</style>
<h2>Whisper reading test</h2>
<p><b>Turn Jarvis's voice off first</b>, or it will take your reading as requests.
Speak as you normally talk to Jarvis, from your usual place. Press Space to start and to stop.
Redo a take only if you misread it, not to get a better result.</p>
<fieldset><legend>Microphone (match Jarvis's Audio panel)</legend>
<select id="mic"><option value="">Default microphone</option></select>
<label><input type="checkbox" id="echoCancellation" checked> Echo cancellation</label>
<label><input type="checkbox" id="noiseSuppression" checked> Noise suppression</label>
<label><input type="checkbox" id="autoGainControl" checked> Automatic volume</label>
</fieldset>
<p id="where"></p><p id="line"></p>
<button id="go">Record</button><button id="back">Back</button><button id="skip">Next</button>
<button id="done">Finish and show the report</button>
<p id="status" role="status"></p><pre id="report"></pre>
<script>
const TOKEN = new URLSearchParams(location.search).get('token'), RATE = 16000
const el = id => document.getElementById(id)
let items = [], taken = new Set(), at = 0, recorder = null, busy = false
const call = async (path, options = {}) => {
  const answer = await fetch(path, { ...options, headers: { 'x-token': TOKEN } })
  if (!answer.ok) throw new Error(await answer.text())
  return answer.json()
}
const show = () => {
  const [kind, text] = items[at]
  el('where').textContent = `${at + 1} of ${items.length} · ${kind}` + (taken.has(at) ? ' · recorded' : '') + ` · ${taken.size} saved`
  el('line').textContent = text
  el('go').textContent = recorder ? '■ Stop' : taken.has(at) ? 'Record again' : '● Record'
  el('go').className = recorder ? 'rec' : ''
  for (const id of ['back', 'skip', 'done']) el(id).disabled = !!recorder || busy
  el('go').disabled = busy
}
async function toggle() {
  if (busy) return
  if (recorder) return recorder.stop()
  busy = true
  try {
    const audio = {}
    for (const id of ['echoCancellation', 'noiseSuppression', 'autoGainControl']) audio[id] = el(id).checked
    if (el('mic').value) audio.deviceId = { exact: el('mic').value }
    const stream = await navigator.mediaDevices.getUserMedia({ audio })
    if (el('mic').options.length === 1)
      for (const d of await navigator.mediaDevices.enumerateDevices())
        if (d.kind === 'audioinput') el('mic').add(new Option(d.label, d.deviceId))
    const pieces = [], live = new MediaRecorder(stream), number = at
    live.ondataavailable = e => pieces.push(e.data)
    live.onstop = async () => {
      recorder = null; busy = true; show()
      stream.getTracks().forEach(t => t.stop())
      try {
        const context = new AudioContext()
        const decoded = await context.decodeAudioData(await new Blob(pieces).arrayBuffer())
        void context.close()
        const out = new OfflineAudioContext(1, Math.ceil(decoded.duration * RATE), RATE)
        const source = out.createBufferSource()
        source.buffer = decoded; source.connect(out.destination); source.start()
        const floats = (await out.startRendering()).getChannelData(0)
        const whole = Int16Array.from(floats, s => Math.round(Math.max(-1, Math.min(1, s)) * 32767))
        await call(`/take?number=${number}`, { method: 'POST', body: whole.buffer })
        taken.add(number); el('status').textContent = 'Saved.'
        if (at < items.length - 1) at++
      } catch (error) { el('status').textContent = error.message }
      busy = false; show()
    }
    // the microphone needs a moment before the first word
    await new Promise(r => setTimeout(r, 300))
    live.start(); recorder = live; el('status').textContent = 'Recording. Read the text, then stop.'
  } catch (error) { el('status').textContent = error.message }
  busy = false; show()
}
el('go').onclick = e => { e.target.blur(); toggle() }
el('back').onclick = () => { at = Math.max(0, at - 1); show() }
el('skip').onclick = () => { at = Math.min(items.length - 1, at + 1); show() }
el('done').onclick = async () => {
  el('status').textContent = 'Waiting for Whisper to finish…'; busy = true; show()
  try { el('report').textContent = (await call('/report', { method: 'POST' })).report; el('status').textContent = 'Report saved.' }
  catch (error) { el('status').textContent = error.message }
  busy = false; show()
}
document.onkeydown = e => { if (e.code === 'Space' && !e.repeat && e.target.tagName !== 'SELECT') { e.preventDefault(); toggle() } }
call('/items').then(a => {
  items = a.items; taken = new Set(a.taken)
  at = Math.max(0, items.findIndex((_, i) => !taken.has(i))); show()
})
</script>"""


def taken() -> list[int]:
    return [n for n in range(len(ALL)) if (FOLDER / f"{n + 1:02}.wav").exists()]


def serve(port: int, token: str, scorer: Scorer) -> ThreadingHTTPServer:
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class Handler(BaseHTTPRequestHandler):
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
            if self.path == "/items" and self.allowed():
                self.answer(200, json.dumps({"items": ALL, "taken": taken()}).encode())

        def do_POST(self) -> None:
            if not self.allowed():
                return
            if self.path == "/report":
                return self.answer(200, json.dumps({"report": scorer.finish()}).encode())
            name, _, value = self.path.partition("?number=")
            size = int(self.headers.get("content-length") or 0)
            if name != "/take" or not value.isdigit() or int(value) >= len(ALL):
                return self.answer(404, b"", "text/plain")
            if not 0 < size <= LONGEST_BYTES or size % 2:
                return self.answer(400, b"The take was empty or too long.", "text/plain")
            sound = self.rfile.read(size)
            if np.abs(np.frombuffer(sound, np.int16).astype(np.int32)).max() < 300:
                return self.answer(400, b"Nothing was heard. Check the microphone.", "text/plain")
            path = FOLDER / f"{int(value) + 1:02}.wav"
            write(path, b"")
            with wave.open(str(path), "wb") as file:
                file.setnchannels(1)
                file.setsampwidth(2)
                file.setframerate(RATE)
                file.writeframes(sound)
            scorer.add(int(value))
            self.answer(200, b"{}")

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main() -> None:
    parser = argparse.ArgumentParser(description="A reading test of Whisper.")
    parser.add_argument("--report", action="store_true", help="score the saved takes again")
    parser.add_argument("--port", type=int, default=PORT)
    options = parser.parse_args()
    if not stt.use_mlx(settings.environment()):
        raise SystemExit("This tests Whisper on the Mac GPU, which is not available here.")
    FOLDER.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(FOLDER, 0o700)
    scorer = Scorer()
    for number in taken():
        scorer.add(number)
    if options.report:
        print(scorer.finish())
        return
    token = secrets.token_urlsafe(16)
    server = serve(options.port, token, scorer)
    address = f"http://127.0.0.1:{options.port}/?token={token}"
    print(f"Open {address}\nPress Control+C when you are done. Takes are kept in {FOLDER}")
    webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print(f"\n{len(taken())} takes saved. The report is made by the page, or with --report.")


if __name__ == "__main__":
    main()
