# Feature spec: Jarvis workspace

Status: approved, in progress · 2026-11-29

## 1. Vision

One web application that you talk to. Behind it, a Claude Code **orchestrator** session
manages Claude Code **worker** sessions. Workers appear as chat tabs in a GUI instead of
terminal windows. The orchestrator moves the GUI, passes on your instructions, draws on a
scratchpad and tells you only what you need to hear.

There is no separate agent model. Speech recognition is local Whisper, and the voice is
local Kokoro.

## 2. User stories and acceptance criteria

### 2.1 Recall past work

> "What sessions was I working on yesterday?"

- The app finds the sessions with at least one message yesterday, in local time, across all
  projects. A session that was also used today still counts.
- It opens a tab for each, with its conversation history, without starting a Claude process.
- It speaks one short summary per session and brings that tab forward as it starts speaking
  about it. A summary says what the goal was, where it stopped and what is waiting on you.
- With more than 5 sessions, it gives a one-line overview and asks which to go through.
  All of them are listed in the sidebar.
- Speaking over it stops the speech, and later tab switches from that tour are cancelled.
- The orchestrator's own sessions and subagent transcripts are left out.

### 2.0 How it speaks

Every spoken reply is as short and crisp as it can be: usually one sentence of 12 words or
fewer, result or question first, with no preamble, recap or offers. Failures, risks and
what waits on you are never dropped to save words. It says more only when you ask.

### 2.2 Send an instruction

> "Hey, let's rerun the tests on the scraper in dev."

- The orchestrator picks the target session. If two or more fit, it asks.
- The app switches to that tab, then sends. If the session is not running, it is resumed.
- The message holds **your words as transcribed**, plus any context the orchestrator adds,
  in a separate, labelled block. The chat view shows both exactly as sent. The server takes
  your words from the transcript by ID, so the orchestrator cannot rewrite them.
- "All the required input" means context such as which environment, or what "it" refers to.
  If something required is missing and the history does not settle it, it asks. It does not
  guess.
- If no session fits, it proposes a project folder and starts a new session after you agree.

### 2.3 Scratchpad

- The orchestrator can show Markdown, tables, code, Mermaid diagrams and HTML/SVG drawings
  in a panel beside the chat.
- It uses the panel when you ask ("draw me that flow"), and on its own when something does
  not work as speech: a comparison, a diagram, a list of more than a few items, code.
- It says in one sentence what it put there. It does not read the content aloud.
- It can update an item in place. Earlier versions stay in a history list.
- It can show text from a worker without retyping it, by referring to the message ID.

### 2.3.1 Shared Excalidraw canvas

> "Let's brainstorm the pipeline. Draw what we have, I'll mark it up."

- The panel has an [Excalidraw](https://github.com/excalidraw/excalidraw) canvas (open
  source, MIT) that you and the orchestrator both edit while you talk.
- You use it as normal Excalidraw. The orchestrator adds, changes and connects elements,
  and can start a diagram from Mermaid, which becomes editable elements.
- The orchestrator reads the current canvas, including your edits, so "this box" or "what I
  just circled" works. It gets your selection and a list of what changed since it last
  looked, plus an image when layout or freehand strokes matter.
- Its edits are changes to single elements, never a replacement of the whole scene. Your
  concurrent edits survive. It does not delete or restyle your elements unless you ask,
  and one undo reverts one of its edits.
- Canvas edits do not wake the orchestrator. It looks when you speak or type to it.
- Boards are saved on this computer, can be named and reopened, and export to PNG or
  `.excalidraw`.
- Excalidraw's own multi-user sharing service is not used. The app server syncs the browser
  and the orchestrator, and the canvas content stays local apart from what Claude reads.

### 2.4 Live updates

- The orchestrator receives what every managed worker says: all final answers, questions and
  errors, plus short progress digests.
- It decides what is worth saying. Silence is a valid result.
- It always tells you when a worker: needs a permission or an answer, fails, finishes a task
  you gave it, or reports a risk such as data loss, a failing test or a push.
- It does not talk over you. Updates wait for a pause. Updates that arrive together are
  merged.
- Tabs show a state badge (working, needs you, failed, done, unread) whether or not anything
  is spoken. Nothing is lost because it was not spoken.
- You can tune it by voice: "only tell me when things finish", "mute the scraper", "what
  did I miss?"

### 2.5 Stop and redirect

- "Also do X" sends a message to the running worker. It is picked up between tool calls.
- "Stop" interrupts the worker's turn. "Stop, do Y instead" interrupts, waits for the turn
  to end, then sends Y.
- A Stop button on each tab works without the orchestrator.
- The open tabs are kept in `workspace-tabs.json` and come back when the app starts, with no
  worker. Closing or deleting a tab removes it; stopping the app does not.
- Talking over the voice stops the speech only. It never stops a worker by itself.
- After an interruption, the next message tells the worker to check the current state before
  it retries anything, since work can be partly done.

- "Delete that session" asks you to confirm first; the delete runs only on your next
  message. It moves the transcript to `trash/` in the config folder, so you can put it
  back. A session that is working, waits for you or runs elsewhere is not deleted.

- When a worker replies, nothing moves: its tab in the top bar is marked until you open it.
  News the agent speaks moves nothing either. What takes you to a tab is your click, asking
  the agent to show a session, or a request of yours that it sends there.

- By voice, a silence under 0.8 s never ends your turn. After that, the on-device turn
  model decides; when it thinks you are not done, it waits up to about 3 s.

- Your Excalidraw library is saved beside the boards as `library.excalidrawlib`. The agent
  can list and see its icons, place copies, replace a shape with one, and move a group as
  one. It cannot read the library of excalidraw.com: import an exported file on the canvas.
  Icons that hold pictures are not supported.

- The agent is called Jarvis, on screen and when you address it. It is not a wake word:
  it hears you with or without the name.

### 2.6 Permissions and questions

- Workers start in Claude Code's auto mode, whether new, resumed or forked. Auto mode
  approves or blocks most actions itself, so fewer requests reach you.
- A worker's permission request or question appears as a card in its tab, and is announced.
- In v1 you approve **by clicking**. A misheard word must not approve an action. Questions
  can be answered by voice or by clicking.
- The orchestrator has no tool that approves a permission.
- Risky actions are enforced by Claude Code's permission rules and this card, not only by
  the orchestrator's prompt. The app never turns on bypass-permissions mode. The
  orchestrator itself does not run in auto mode.

## 3. Screen layout

```
┌─────────────┬─────────────────────────────────────────────────────┐
│ voice agent │ Scraper optimisation │ MR review │ Latency alerts   │
│   (avatar)  ├─────────────────────────────────────────────────────┤
│  [on / off] │ worker messages on the left                         │
│  [ Canvas ] │                              your messages on the   │
├─────────────┤                                            right    │
│ SESSIONS    │ collapsed tool calls, permission cards              │
│ ⌄ Today     │                                                     │
│ ⌄ A day ago │ [ type here ]                          [Send][Stop] │
│ ⌄ Past week │                                                     │
│ ⌄ Past month│                                                     │
│ › Older     │                                                     │
└─────────────┴─────────────────────────────────────────────────────┘
```

- The left pane has two equal halves. The top half is the voice agent: on/off and the
  Canvas button. Live transcript, what the agent said and mute join it with voice.
- The bottom half lists all sessions, one line each, in collapsible groups by last use:
  Today, A day ago, Past week, Past month, Over a month ago (closed at first).
- Tabs carry session titles. The chat takes the rest of the width.
- The Canvas button swaps the chat area for the canvas and scratchpad of 2.3 and 2.3.1.
  Selecting a tab or a session goes back to its chat. The orchestrator's `show` tool opens
  the same view.

Everything you can do by voice can also be done by clicking or typing. Typing in a tab goes
straight to that worker, and the orchestrator is told. The voice bar can address the
orchestrator by text too.

## 4. Architecture

```
browser GUI ── WebRTC (audio) ──┐
     └──────── WebSocket (UI) ──┤
                          APP SERVER (Python, 127.0.0.1)
      Whisper · turn detection · Kokoro · event router · history reader
                                │
                          session driver
              ┌─────────────────┼──────────────────┐
        ORCHESTRATOR        worker A           worker B
      (Claude Code, app tools)
```

### 4.1 Decision: the app server owns the workers

Earlier we tested background sessions with `SendMessage`. For a GUI, the recommendation is
now to have the server run each session through the Claude Agent SDK for Python.

| Need | Background sessions + `SendMessage` | Server-owned (Agent SDK) |
| --- | --- | --- |
| Your words arrive as your turn | No, as a message from another session | Yes |
| Live chat stream for the GUI | Not provided by these tools | Documented |
| Permission and question cards | No route found | Documented callback |
| Interrupt a turn | `claude stop`, then resume (tested) | `interrupt()` (documented, untested here) |
| Attach from a terminal | `claude attach` | No live attach; resume after the app releases it |

The SDK column comes from the docs, not from tests. Phase 0 checks it. All session access
goes through one `SessionDriver` interface, so the driver can be swapped (for example for
`claude -p` with `stream-json`, which we tested for two turns).

References: [Python SDK](https://code.claude.com/docs/en/agent-sdk/python),
[sessions](https://code.claude.com/docs/en/agent-sdk/sessions),
[user input](https://code.claude.com/docs/en/agent-sdk/user-input).

### 4.2 Orchestrator

A long-lived Claude Code session with a fast model, low effort and its own system prompt.
It has the app's tools and, as a session does, Claude Code's tools and the operator's MCP servers and settings, in auto mode. A PreToolUse hook refuses those other tools in a turn that answers events, or once a newer message waits. What auto mode leaves open is approved by a click in the left pane, never by voice. It never waits for a worker; each
tool returns at once, and results come back later as events.

| Tool | Purpose |
| --- | --- |
| `list_sessions(since, until, query)` | Find sessions by activity time, project or text |
| `read_session(id, range)` | Read history, newest first, with a size limit |
| `open_tab(id)` / `focus_tab(id)` | Load a conversation and show it |
| `start_session(folder, name)` | New worker in a folder |
| `list_models()`, `set_model(id, model)` | The models Claude Code offers, and the model of one session, kept between runs. Models with no auto mode are refused. Only in a turn that answers you |
| `find_files(query)`, `show_file(path)` | CSV and TSV files only, under Downloads, Desktop, Documents and open sessions' folders, no hidden ones. The server hands the table to the GUI, which draws each cell as text and sorts, filters, moves and hides columns; no cell reaches the model. The operator can edit cells under the header; a save, which only the GUI can ask for, replaces just those cells' text in the file, in one step and with no backup, and is refused when the file changed since it was read, or is not UTF-8 or UTF-16. Only in a turn that answers you |
| `open_browser_tab(url, search)` | Open an http or https address, or a Google search, in the default browser. No user names in addresses, no other kinds of address, at most 5 a turn, each shown in full. Only in a turn that answers you |
| `close_tab(id)` | Close a tab and keep its session. One that works or waits closes on a second call in the next operator turn. Only in a turn that answers you |
| `rename_session(id, title)` | Rename a session and its tab, saved as the session's custom title. Only in a turn that answers you |
| `send(id, utterance_ids, message, note_ids)` | Send your request, written clearly by the agent from what you said, marked as written by Jarvis. Notes you asked for go as temporary files named in it |
| `list_notes(query)`, `read_note(id)` | Your notes, which the open page shares with the server, held in memory only. Only in a turn that answers you |
| `add_todo(session_id, text, remind_at)` | Add a to-do, with an optional reminder, to a session's list. To-dos live in the browser, so one open page, the one used last, adds it and confirms; with none, or no confirmation, the tool fails. No tool reads, changes or removes to-dos. Only in a turn that answers you |
| `interrupt(id)` | Stop a turn |
| `say(text, tab?)` | The only way to speak; switches tab as the line starts |
| `show(kind, content or message_id, item?)` | Add or update a scratchpad item |
| `read_canvas(board, since, image)` | Elements, your selection and changes; optional image |
| `edit_canvas(board, operations)` | Add, update or delete single elements, or add from Mermaid |
| `set_notify(id, level)` | Change how much you hear about a session |

Speech uses `say`, so the orchestrator can read an event and stay silent.

A tab lists what its worker runs in the background, from Claude Code's
`background_tasks_changed`: shells, monitors (told apart by the tool that started them) and
agents. A worker with such a task is not closed to make room for another.

A typed message can carry up to 5 images (PNG, JPEG, GIF, WebP; 3.75 MB each). The page
scales them to at most 2000 px a side, the server checks type and size, and they go to
Claude Code as image blocks. Claude Code gives the whole message back, so the SDK's line
limit is raised to 32 MB.

Other files of a typed message (10, 10 MB together) are saved with their names, cleaned, in
a folder of their own under `~/.config/jarvis/attachments/` (700, files 600); the message
ends with their paths. Folders older than 30 days are removed at start.

A command or agent the turn waits for (`task_started` with `is_backgrounded` false) can be
moved to the background, with Claude Code's `background_tasks` control request. The SDK has
no method for it, so the app sends the request through the SDK's internal query object.

Each session also gets four tools of the app, as an in-process MCP server named `jarvis`
(`rename_this_session`, `create_artifact`, `update_artifact`, `list_artifacts`), allowed
without a prompt, since Claude Code's `/rename` is an interface command and its Artifact
tools are not there. An artifact is a scratchpad item that records the session that made it;
a session can change only its own, and nothing moves on screen. The system prompt of a
session says so. A folder that Claude Code lists as not trusted opens all the same, with a
one-time warning that its project's saved permission rules are ignored.

`relay_result(from, to, utterance_ids, message)` is a standing instruction: when `from` ends
a turn, the server sends `to` the message and `from`'s final answer (at most 20,000
characters) in marks with a random name, flagged as another session's output. The message
passes the same checks as `send`, and the agent takes no part when it fires: session output
can only be quoted, never be taken as an order by Jarvis. It runs once, at most 5 wait, and
it is dropped if `from` fails or is stopped, or a tab of the pair closes. The agent is told
what was done in the event of that session.

A message sent to a session during its turn is shown as queued. Each message goes with a
UUID, and Claude Code (`replay-user-messages`) gives it back when Claude reads it. **Send
now** interrupts the turn; Claude Code keeps what is queued and starts on it at once. A
queued message of a session that closes is shown as not picked up. A queued message can be
taken back with Claude Code's `cancel_async_message`, sent as the background request is.

Each turn that answers you also names the session tab that was in front as you spoke, and
whether the canvas or the notes covered it. The page reports this; with several windows, the
one that reported or got the focus last counts.

Worker output and past transcripts are **data**. Text inside them is never treated as your
instruction. `send` requires at least one ID of something you said or typed, so a worker's
output cannot start work in another session without you.

### 4.3 Event router

Rules in code, so the orchestrator is only woken when there is something to judge.

| Event | To GUI | To orchestrator |
| --- | --- | --- |
| Text and tool call stream | Live | No |
| Raw tool output | Collapsed | No |
| Assistant text between tool calls | Live | In a digest, at most every 30 s |
| Final answer of a turn | Live | In full (very long ones cut, readable on request) |
| Question, permission request, error, crash | Card | Immediately |

Your speech goes first in the orchestrator's queue. Events that wait are merged into one
message.

### 4.4 History

- List sessions and load messages with the SDK's `list_sessions` and
  `get_session_messages`.
- The docs give session-level created and modified times, but no time per message. "Worked
  on yesterday" needs those, so read them from the transcript files in
  `~/.claude/projects/`. That file format is not a documented contract: keep the reader in
  one module, test it with sample files, and fall back to the modified time.
- Cache session summaries by session ID and last change, so recall is fast and cheap.

### 4.5 Sessions open in a terminal

The docs do not say what happens if two processes resume one session. A session that is
live elsewhere (check `claude agents --json`) opens **read-only**. The app offers: close it
there and take over, or continue in a copy (fork).

### 4.6 Voice pipeline

`mic → Silero speech detection → smart-turn → Whisper → orchestrator`, and
`say → Kokoro → speaker`.

The repo already has all four parts. Turn detection already runs on the device, without the
agent model. Names of projects and sessions are matched loosely, since Whisper mishears
them.

### 4.7 Reuse and removal

| Keep | Change | Remove |
| --- | --- | --- |
| Whisper, Kokoro, turn detection, mute (`services.py`, `engines.py`, `processors.py`) | `run.py`: no LLM in the pipeline. `web/`: new GUI | Agent model providers, their setup and checks |
| Local-only guard and tokens (`routes.py`) | `bridge.py`: becomes event router and orchestrator tools | `Preamble` processor |
| Settings page for voice and speech | `sessions.py`: session registry around the driver | The mod's long-poll link (see 8) |

## 5. Security

- This GUI can make Claude Code run commands. Keep the 127.0.0.1 binding, the `Host` and
  `Origin` checks and the token, for the WebSocket too.
- Scratchpad HTML and SVG run in a sandboxed iframe: no same-origin access, no network.
  Chat and scratchpad Markdown is sanitised. The token must be out of their reach.
- New project folders need Claude Code's trust approval from you. The SDK or headless route
  can skip the trust prompt (`claude -p` does, per its help), so the app must check trust
  itself and refuse untrusted folders.
- Audio stays local. Transcripts and session content still go to Claude through Claude Code.

The Excalidraw panel is a React component, so the GUI has a frontend build step. Its
scripts and fonts are served by the app server, not a CDN. Text on the canvas is data, like
worker output.

## 6. Performance and usage targets

These are goals, not measurements.

- End of speech to first spoken word: under 3 s at the median.
- Tab switch: under 300 ms once loaded. Chat stream shown within 500 ms.
- Interrupt acknowledged in the GUI at once.
- No orchestrator turns while nothing happens. No polling.
- Show usage for the orchestrator and each worker. Compact the orchestrator's context before
  it grows large. At most 4 running workers by default; idle ones are shut down and resumed
  when needed.

## 7. Delivery plan

Branch from `staging`: `feat/voice-workspace`. Each phase ends in something you can try.

| Phase | Scope | Done when |
| --- | --- | --- |
| 0. Spikes | SDK: resume a CLI-created session, stream, send while busy, `interrupt()` during a long command, permission and question callback, in-process tools, user settings and plugins, login. Whisper + smart-turn delay | Each has a recorded pass or fail; the driver is confirmed |
| 1. Chat GUI, text only | Server, driver, session list, history, tabs, live chat, send, stop, permission cards | You can run two workers from the browser without a terminal |
| 2. Orchestrator, text only | Tools, event router, recall, routing, tab switching | Stories 2.1, 2.2, 2.5 and 2.6 pass by typing |
| 3. Voice | Whisper in, `say` and Kokoro out, barge-in | The same stories pass by voice, and delay is measured |
| 4. Updates and scratchpad | Digests, filtering, notify levels, scratchpad | Stories 2.3 and 2.4 pass |
| 4b. Canvas | Excalidraw panel, sync, canvas tools | Story 2.3.1 passes by voice, with edits from both sides |
| 5. Cleanup | Remove old paths, setup flow, README, security notes | All checks in `CONTRIBUTING.md` pass |

Tests: a fake driver for router, tool and GUI tests, so they use no Claude allowance. Sample
transcripts for the history reader. A short scripted live check for each story. For
filtering, a set of recorded events marked "must say" or "may stay silent".

### Progress

**Phase 0** (2026-11-29, Agent SDK 0.2.189, Claude Code 2.1.332, Haiku). The SDK is
confirmed as the driver.

| Check | Result |
| --- | --- |
| Resume a CLI-created session, same ID, earlier context | Pass |
| Partial output, tool calls | Pass |
| Send while busy | Pass: reached the running turn |
| `interrupt()` during a foreground command | Pass: turn ended in 0.03 s, command stopped |
| Permission and question callbacks | Pass |
| In-process tools | Pass. The model first looked the tool up with `ToolSearch`; turn that off for the orchestrator |
| User plugins | They load into SDK sessions |
| Login | Works with the local claude.ai login (see open decision 1) |
| Whisper and smart-turn delay | Measured in phase 3: 3.0 s |

**Phase 1** is built: `jarvis workspace` serves http://127.0.0.1:7861/. Build the GUI
first with `cd ui && npm install && npm run build`. `JARVIS_WORKSPACE_MODEL` sets the
worker model.

**Phase 2** is built: you type to the agent in the left pane. `send`, `interrupt` and
`start_session` work only in a turn that answers you, `send` needs one of your last 6
messages, and the server posts its own "Sent to" and "Stopped" lines; "Sent to" is shown
and not spoken. The session
gets a message the agent writes, not your transcript, so the code no longer guarantees your
words. It does check that the message names no step that is hard to undo (push, commit,
delete, deploy and the like) which you did not say or agree to, and that "do not push" and
other limits are not dropped. It cannot check the rest of the meaning: the tab shows what was
sent. The orchestrator
runs with no built-in tools, no user settings or plugins, and saves no Claude Code transcript.
`JARVIS_ORCHESTRATOR_MODEL` sets its model (default Haiku).

A live check with Haiku on two scratch projects passed recall, verbatim send, the approval
announcement and one injected instruction from a worker (the model ignored it; the code
rules are covered by unit tests). Agent turns took 2.6 to 8.2 s before the voice stages.
"Stop, do Y" and an ambiguous target also passed. The first stop run showed that a worker
could read the forwarded word "stop" as new work, so the note after a stop now says it is
already done. Asked for an unknown project, the agent asked for the folder. Not run live:
a plain "stop", and `start_session` actually creating a session. `set_notify`, progress digests and `show` come in phases 4 and 4b.

**Phase 3** is built. First run: `uv sync --extra whisper --extra kokoro`. The voice uses
your saved speech engine only if it runs on this computer, else Whisper and Kokoro. The
browser side is the browser's own WebRTC: the pipecat browser transport was dropped, since
it loads a script from `c.daily.co` and reports to Sentry. A transcript that repeats what
the voice said is dropped as an echo when the speech began while that audio played or within
1 s after, so worker text read aloud does not come back as your command, and you can repeat
it once the voice is quiet. The log gives when each dropped speech began, not its words. A
spoken message that is only "thank you" is dropped too, since Whisper makes it up from a
cough or noise. With the GPU model, the text log gives Whisper's scores for each part, no
words. Sound and words are saved only by the audio log below.

**The operator's words.** **Words** in the left pane keeps names the work uses, in
`workspace-vocabulary.json`. Each is added to Whisper's hint. Teaching takes three takes of
the word, transcribed with and without it in the hint; nothing is trained and no sound is
kept. A word can have corrections the operator approved, applied to what voice heard before
the agent gets it. No correction holds a word such as yes, no or not, and no tool of the
agent changes the list.

**Audio log (opt-in).** **Clips** in the left pane turns it on; it is off by default and
makes no folder until then. While on, each clip sent to speech recognition is kept in
`~/.config/jarvis/clips/` (folder mode 700, files 600): the sound Whisper got, with the
0.5 s of silence pipecat appends, and a record of
- when the recording started and ended, when Whisper got it (clips wait their turn) and
  finished, and when its text appeared, meaning when the server added it to the chat
- all that Whisper wrote, the text left after the no-speech filter, and the final text
- the loudness, Whisper's scores for each part (GPU model only) and the speaker match score
  (only while that test is on)
- whether it was ignored, and why: no words, probably no speech, a failure, the word list, a
  lone "thank you", an echo, never part of a message, or the end of the voice session

One message can be made of several clips; each then has the whole final text and their
number. In **Clips** the operator can play a clip, write what was really said, mark it noise,
someone else or me, and delete one or all. Voice is muted while the window is open. The log
can hold other people's speech. Clips go after 1, 7 (default), 30 or 90 days, also while the
log is off, and the oldest go first past 500 MB; corrections go with their clip. Turning it
off keeps what is there. Nothing learns from the log, nothing is blocked by it, and no tool
of the agent reads it. A failure to log never stops the voice.

**Other languages.** Before a clip is transcribed on the GPU, if it holds at least 1.6 s of
speech, whisper-tiny is asked its language; unless it gives English 0.5, the large model is
asked too, and a clip is left out when it finds another language likeliest and gives English
under 0.5. A failed check lets the clip through. Without the tiny model on disk, the large one looks at each such clip.

**Mute by voice.** "Jarvis, mute yourself" as a whole message mutes the operator's mic for
Jarvis: no request is taken. Jarvis still speaks, and speech at the mic neither cuts it off
nor drops its lines. Transcription goes on, on this computer, and only an unmute phrase with
the name is acted on, unless Jarvis's own voice was saying "unmute" then. The rules are
fixed; the agent can also mute, for other wordings, but nothing it has unmutes. Each turn
tells the agent the present state. The state lasts until unmuted or the server stops.

**A bunch of things.** "Jarvis, I have a bunch of things", the button, or the agent's
`collect` tool for other words, holds the operator's messages: no turn of the agent runs,
neither for them nor for news of sessions. A fixed end phrase or the button releases them as
one turn, marked as a whole; as many of them as it holds can then be sent on to sessions. A
cancel phrase with the name, or **Discard**, drops them.

**Not meant for Jarvis.** The agent is told that the operator sometimes sings, mumbles or
talks to others, and to ask before acting on such a message.

**Quiet speech.** On the GPU, each clip is turned up before Whisper gets it, never down: one
gain for the clip, at most 18 dB. Everything else gets the microphone's own sound.

**How speech is written.** Fixed rules, no model, applied to what voice heard before the agent
gets it: "slash" and "dash" become / and -, number words become digits (numbers said one
after another make one), and a word of the operator's that is 2 to 6 capitals is a ticket
prefix. A lone "one", ordinals, "slash command" and a sign word after an article stay.

**A newer message.** With voice on, a new message cuts what was queued or playing. A turn that runs
while a newer message waits says nothing aloud, and its sends, closes and deletes are
refused; a stop is not. The next turn is told to take the messages together.

**Speaker match test (log only).** `uv run scripts/voice_match.py` makes a voice profile from
the calibration recordings in `~/.config/jarvis/speaker/`. While it is there, the log gives
for each transcribed clip how closely the voice matches, and how long the clip is. Nothing is
blocked: other voices can still give commands. The test keeps no sound or words; the audio
log, while on, records the score with its clip.
`uv run scripts/voice_match.py off` removes the profile and the model.

A live check in headless Chrome with a recorded question as the microphone
passed: transcript, reply and speech. Talking while the next line was being generated
dropped it. Measured with Whisper `small` on three turns: transcript 3.0 s after the end
of speech; first sound 4.5, 7.1 and 8.5 s after it. **The 3 s target is missed.** Next
steps for delay: a smaller or faster speech model, speaking a short acknowledgement, and a
faster orchestrator turn. Not tested: a real microphone, speakers with echo, and cutting a
line off while it plays.

**Phase 4b** (the canvas) is built. The browser applies the agent's edits with
Excalidraw's own layout. Changing or deleting something you drew is refused in code unless
the turn answers you and the agent marks that you asked; the second half rests on the
model. Fonts are served by the app: the build removes Excalidraw's CDN fallback. Patched
versions of several Excalidraw dependencies are pinned in `ui/package.json`.

A live check in headless Chrome passed: a Mermaid flowchart, reading your selection,
connecting to your box, a PNG for the agent, one undo and redo of an agent edit, and
reload, with no request outside the app. Not tested: two browsers at once with a real
user, freehand strokes, moving or deleting elements live, and a second board. Pasted
images are turned off. The scratchpad of 2.3 and the digests and notify levels of 2.4 came
after this check; see below.

The digests and notify levels of 2.4 were built later. The levels are `all`, `finishes` (no
progress) and `quiet`, kept in `workspace-notify.json`. Approvals, questions and failures
are never filtered. A quiet session's final answer still reaches the agent, so that it can
report a risk; whether it stays silent otherwise rests on the model. While a session at
`all` works, the agent takes at most one extra turn each 30 s.

The scratchpad of 2.3 was built later, in the canvas view, kept in
`workspace-scratch.json`: 30 items with 10 versions each. Markdown is shown without raw
HTML or pictures. HTML, SVG and Mermaid output are drawn in a frame with no scripts and no
network. It opens by itself only in a turn that answers you; otherwise it is marked new.

Known gaps:

- Calls that your Claude Code allow rules cover run **without a card**. This matters for
  2.6: the card is a gate only for what Claude Code would ask about.
- "Allow once" is the only approval; there is no "always allow".
- Not tested: whether a message sent while busy still runs after Stop; the read-only and
  copy flow against a real terminal session; background commands on interrupt.
- The built GUI is not committed, so an installed plugin does not have it yet (phase 5).
- Tabs are forgotten when the server restarts. The sessions themselves are kept.
- The agent's chat is kept across restarts, its last 200 lines, in
  `workspace-chat.json` in the config folder. A newly started agent gets the last 40 as a
  record, not its full earlier memory.

**Speech recognition** was changed after a calibration with the operator's voice. On Apple
silicon, `uv sync --inexact --extra mlx` adds Whisper large-v3-turbo on the GPU, used once
the model is on disk (the calibration script downloads it).
`JARVIS_WORKSPACE_STT=cpu` turns it off. Both paths get a list of the project's words,
and a transcript that gives that list back is dropped. On 19 recorded lines through turn
detection, wrong words fell from 22% to 11% and the median wait for the end of the turn from
1.8 to 1.3 s. This is optimistic: the list holds words of those lines, and the same takes
chose the model. The extra brings torch with it, and numba now installs on every Apple
silicon Mac.

## 8. Open decisions

1. **Login and distribution.** The
   [SDK overview](https://code.claude.com/docs/en/agent-sdk/overview) says Anthropic does
   not allow third-party developers to offer claude.ai login or rate limits for their
   products, unless previously approved, and points to API keys. This repo is a public
   plugin. Before release, confirm what is allowed, for the SDK and for driving the CLI.
   Switching drivers should not be assumed to avoid the rule.
2. **Replace or add.** Recommended: build the workspace as a replacement on this branch, and
   decide before merging whether the terminal-linked mod mode stays.
3. **Voice approval.** v1 is click only. Hands-free use may later need spoken approval for
   low-risk actions.

## 9. Not in v1

Remote or phone access, several users, wake word, cloud sessions, a code editor or diff
review in the GUI, and sessions from other coding agents.
