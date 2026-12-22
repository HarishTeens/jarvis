# Jarvis

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-8b87ff" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/Claude%20Code-plugin-8b87ff" alt="A Claude Code plugin">
  <img src="https://img.shields.io/badge/python-3.12%2B-8b87ff" alt="Python 3.12 or later">
  <img src="https://img.shields.io/badge/macOS%20%C2%B7%20Linux%20%C2%B7%20Windows-8b87ff" alt="macOS, Linux and Windows">
</p>

<p align="center">
  <b>Claude Code works for minutes at a time. You do not have to sit there and watch.</b><br>
  Give tasks, hear the progress, stop and redirect the work, by voice, across several sessions at once.
</p>

## What it does

Jarvis is a voice agent that sits next to Claude Code. It hears you, sends your words to the right Claude Code session, and tells you what comes back. Claude Code does the work. The agent keeps you informed while your hands and eyes are busy.

<table>
<tr>
<td width="50%">🎙️ <b>Several sessions, one voice.</b> Name the project and the task goes there: "in api, run the tests".</td>
<td width="50%">↩️ <b>Open or resume by voice.</b> "Pull up my research session from yesterday" opens it with its last conversation.</td>
</tr>
<tr>
<td width="50%">✋ <b>Stop and redirect.</b> "Stop that, add a weekly summary, then carry on" is one step.</td>
<td width="50%">🔊 <b>Progress as it works.</b> Short spoken updates, never over you, and the result in a sentence or two.</td>
</tr>
<tr>
<td width="50%">🔒 <b>A yes before risky steps.</b> Commits, pushes and deletes are read back first.</td>
<td width="50%">☁️ <b>Runs where you choose.</b> Each part runs on an API, on this computer, or on your own server.</td>
</tr>
</table>

## The Jarvis workspace

The workspace is a web app on your computer: you talk or type to Jarvis, and your Claude Code sessions are chat tabs. It is new, and it runs from a checkout of this repository, not yet from the installed plugin. It needs Node.js for the one build step.

```
uv sync --extra whisper --extra kokoro
uv sync --inexact --extra mlx      # Apple silicon only: faster, better speech recognition
(cd ui && npm install && npm run build)
uv run jarvis workspace            # then open http://127.0.0.1:7861/
```

On Apple silicon, the GPU speech model is used once it is on disk; `uv run scripts/calibrate_voice.py` downloads it.

| You can | How |
| --- | --- |
| Recall, open and start sessions | "What was I working on yesterday?" |
| Send work, stop it, redirect it | Jarvis picks the session and writes your request clearly, with speech recognition mistakes fixed. The session gets that message, not your transcript; its tab shows exactly what was sent. It does not announce the send. It cannot add a step such as a push or a delete that you did not say, or drop a "do not push". |
| Keep notes | **Notes**, top right, lists every note at once. A note has a title, headings, lists, code and text; start a line with `#`, `-`, `1.` or three backticks. |
| Ask Jarvis about your notes | "What's in my deploy note?", "send my deploy note to the scraper". Jarvis reads them while the Jarvis page is open. A note that is sent goes whole, in a temporary file the session is told to read; the file is removed when Jarvis stops. |
| Keep to-dos with reminders | Beside a chat, **‹ To-dos** opens that session's list. Web addresses in them open with a click. Tick items off and give any of them a reminder time. A reminder shows on the page, and as a system notification if you allow it. **Reminders ring only while the Jarvis page is open**; one that fell due meanwhile shows when you open it. Notes and to-dos are saved in your browser's local storage, only in that browser. |
| Come back to your tabs | The tabs that are open come back when the app starts again, with the one that was in front. No worker starts until you send something. |
| Add a to-do by voice | "Add a to-do to check the logs", or "remind me at five to call the vendor". It goes on the list of the session you name, else the one in front. Jarvis can add to-dos; it cannot read, change or tick them off. A Jarvis page must be open. |
| Say "this session" | Jarvis sees which session tab is in front as you speak, so "run the tests in this one" works. A name or topic that points to another session counts for more. |
| Add to a running turn | A message sent while a session works shows **Queued** until Claude reads it, then **Picked up**, where it was read. **Send now** stops what Claude is doing, including a running command, so it reads the message at once. **Discard** takes a queued message back before Claude reads it. |
| Move a command to the background | A command or agent that has run for a few seconds gets **Run in background** beside it, and **Ctrl+B** in the message box moves all of them, as in Claude Code. Claude goes on, and a queued message can be read. |
| See what runs in the background | Above a session's message box: its running shells, monitors and background agents, with their commands and for how long. It lists only what workers of this app run. Closing such a tab ends them, so the app asks first, and does not close that worker to make room for another. |
| Attach files | Paste into a session's message box, drop onto its chat, or use **+ File**. PNG, JPEG, GIF and WebP images (up to 5) go to Claude as pictures. Any other file (up to 10, 10 MB together) is saved on this computer in `~/.config/jarvis/attachments/`, and the message tells the session where, so it reads it with its tools; they are removed after 30 days. Typed messages only. |
| Mute your mic by voice | "Jarvis, mute yourself": it ignores what you say, as often as you like, until "Jarvis, unmute yourself" or **Unmute Jarvis**. It still speaks, and sound at the mic does not cut it off. Speech is still transcribed on this computer meanwhile, to hear the unmute; none of it is sent on. The **Mute** button is different: it cuts the microphone, so voice cannot unmute. |
| Speak another language | Speech that is clearly not English is left alone (GPU speech model only). Short bits, under about a second and a half of speech, are not judged, and mixed speech can go either way. |
| Sing or think aloud | Sing, and Jarvis makes a short joking remark, sometimes naming the song or singer it takes the words for. Other speech that seems not meant for it gets "Was that for me?". Either way it does nothing else. It reads the words only, not your voice, so it can miss. Set `JARVIS_OPERATOR_NAME` in `~/.config/jarvis/.env` to have it use your name. |
| Ask Jarvis to do things itself | Jarvis has the tools your sessions have: the shell, files, the web and your MCP servers, in auto mode with your Claude Code settings. **Auto mode runs most things without asking.** What it does not decide appears in the left pane with **Allow** and **Deny**; voice cannot approve, and saying something new refuses it. Jarvis can use these only when answering you, never in reaction to a session's output. It is told to ask you before sending, deleting or overwriting, but that is an instruction to the model, not a guarantee. **Anyone whose speech reaches Jarvis can ask for these things.** |
| Say a bunch of things first | "Jarvis, I have a bunch of things", or **Bunch of things**. Jarvis answers and does nothing, and holds news of sessions, until "Jarvis, that's all" (or just "that's all" on its own) or **That's all**. Then it takes everything together, later changes winning. "Jarvis, scrap that" or **Discard** drops it. It keeps waiting until you end it. |
| Select several lines of a note | Drag from one line to another, Shift+click, Shift+Up or Down from a line's start or end, or press Cmd+A twice for the whole note. Then delete, copy, cut, type over them, or use the toolbar to turn them all into a list, headings or code. Cmd+Z brings back the last such change, until you type. |
| See when it was said | Each line of Jarvis's chat in the left pane has its time, with a heading for each day. Rest the pointer on a time for the full date. |
| Sessions can rename themselves and make artifacts | Claude Code's `/rename` and Artifact tools do not work inside Jarvis, so each session gets `rename_this_session`, `create_artifact`, `update_artifact` and `list_artifacts`. Artifacts (html, svg, markdown or mermaid) appear on the **Scratchpad** with a mark, without moving your view. They run no scripts and load nothing; a session can change only its own. |
| Pass one session's result to another | "When the scraper is done, give its test results to the api session and have it fix the failures." Jarvis waits, shows **Waiting for A, then its result goes to B** (with **Cancel**), and when A finishes it sends B your instruction with A's final answer. Once; ask again for the next time. Nothing is passed if A fails or is stopped. The result is quoted as data for B, but B can still be misled by text inside it, so use it with sessions you trust. |
| Size the panes | Drag the line beside the left pane or the to-do panel, or focus it and use the arrow keys. A double click resets it. Your browser keeps the widths. |
| See a CSV file | "Show me the sales CSV." Jarvis finds it in Downloads, Desktop, Documents or an open session's folder and puts it on the scratchpad as a table. The app reads the file; Jarvis gets its name and size, not what is in it. It looks like a spreadsheet: sort and filter from a column's menu, search, move, hide and size columns, and select cells to copy them or see their sum. You can edit the cells under the header: **Save to file** overwrites the CSV file itself, **with no backup**. Only the edited cells change, and nothing is saved if the file changed since it was shown. |
| Dictate signs, numbers and tickets | "slash" and "dash" are written `/` and `-`, and numbers as digits: "twenty five twenty" is 2520. "WC dash 2520" is `WC-2520`; add `WC` under **Words** to get it without saying "dash". "the other one" and "slash command" stay words. |
| Teach it your words | **Words** in the left pane: type a name Jarvis gets wrong and say it three times. The word becomes a hint for speech recognition, and you can approve corrections, such as writing your word when a certain misspelling is heard. Takes are not saved. |
| Several sessions side by side | **Split** in the tab bar shows two sessions, each with its own chat; **+** adds a third. Click a pane to give it the focus, which is the session Jarvis takes as "this one". A tab you click goes into the pane in focus, and **Shift+click** on a tab opens it beside the others. **Drag** a tab from the bar onto a chat: the left or right third makes a new pane there, the middle puts it in place of that chat. Drag a pane's title bar onto another pane to move it or swap places. **×** closes a pane. The layout is kept in the browser. The to-dos panel is only in the single view. |
| Live captions and quick acknowledgments | While you speak, your words appear in grey italics in the chat and are replaced by the real transcript (Whisper on the Mac GPU, read again about every second; they are never sent to Jarvis). After each request, Jarvis says a few words at once, such as "Okay, checking." or "On it.", before the model has answered. Plain answers such as "yes", words sung over and over and muted speech get no acknowledgment. Turn them off with `JARVIS_WORKSPACE_CAPTIONS=off` and `JARVIS_WORKSPACE_ACK=off` in `~/.config/jarvis/.env`. |
| Check what it heard | **Clips** in the left pane is an audio log, **off until you turn it on**. While on, it saves each clip the voice detects, ignored ones too: the sound, when it was recorded, when Whisper got it and finished, when the text appeared, what Whisper wrote, the text shown, the scores and why it was ignored. Play a clip, fix its text, or mark it **Noise**, **Someone else** or **Me**. The microphone also picks up **other people and calls near you**. Clips stay in `~/.config/jarvis/clips/`, which only your user account can open, for 1, 7 (the default), 30 or 90 days, corrected ones too, and the oldest go first past 500 MB. Delete one or all at any time; turning the log off keeps them. Nothing learns from the log or blocks a voice, a correction does not change the chat, and Jarvis cannot read the log. |
| Say more before it answers | If you add to a message before Jarvis is done, it does not speak the older reply; it takes your messages together. It will not send, close or delete from the older one. |
| Arrange the tabs | Drag a tab, or focus it and press Alt+Shift+Left or Right. Your browser keeps the order. |
| Change a session's model | "Switch the scraper to Sonnet." The choice is kept for that session; "back to the default" ends it. |
| Open a web page | "Open GitHub", "open localhost 3000", "search for the pipecat docs". It opens in your default browser, and the screen shows the full address. Jarvis cannot see or close the page. |
| Close a tab | "Close the scraper tab", or "close the idle tabs". The session is kept. A tab that is working or waiting for you closes only after you say yes. |
| Rename a session tab | "Rename the scraper tab to price crawler." The name is saved with the session. |
| Ask for several things at once | Jarvis splits what you said: its own part, and a part for each session. |
| Delete a session | Jarvis asks you to confirm. The transcript goes to a trash folder. |
| Hear less or more | "Mute the scraper", "only tell me when things finish", "keep me posted". Approvals and failures always reach you. |
| Draw together | A shared Excalidraw canvas. Jarvis can use the icons of your library. |
| See what does not work as speech | A scratchpad for tables, code, diagrams and drawings. |
| Choose your microphone and speaker | **Audio** in the left panel, with a level meter and tests. |
| Check how well it hears you | `uv run scripts/calibrate_voice.py`: 8 lines to read aloud. |
| Try noise filters (a fan) | `uv run --no-sync python scripts/noise_lab.py`: unmute, see which filters make the speech detector listen and what Whisper makes of each, and save one for Jarvis. Until you save one, Jarvis uses the one in `src/jarvis/workspace/room/`, made for the author's room. |

Workers start in Claude Code's auto mode, which decides many actions without asking you. Requests it does not decide appear as cards that you approve by clicking. Calls that your allow rules cover run with no card. Speech recognition and the voice run on this computer; what you say reaches Claude as text. Jarvis and the sessions use your Claude Code allowance, progress updates included. What works and what is still missing is in the [spec](docs/specs/jarvis.md).

## Coming from voice-relay

The first start of `jarvis` copies `~/.config/voice-relay/` to `~/.config/jarvis/`: settings, keys, boards, chat and recordings. `VOICE_RELAY_*` names in the copied `.env` become `JARVIS_*`. The old folder is not changed. Settings you set in your shell need the new names. Stop voice-relay before you start Jarvis, since both use the same ports. Logs are not copied.

## Quick start: the voice plugin

The plugin links Claude Code sessions in your terminal to a voice window.

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) first: the plugin runs its voice server with it. Installing from GitHub takes the default branch; to run the code of another branch, use `claude --plugin-dir .` in its checkout. To install:

```
claude plugin marketplace add HarishTeens/jarvis && claude plugin install jarvis@harishteens
```

1. Run `/jarvis` in Claude Code. The first run installs the voice server in about half a minute. The status line of Claude Code shows `jarvis: connected as <folder>` when it is up.
2. A small voice window opens: an app window in Chrome or Edge, else a tab of your default browser. When the browser asks for the microphone, allow it.
3. The window shows the three parts of the agent. Paste two keys: [ElevenLabs](https://elevenlabs.io/app/settings/api-keys) for speech and [OpenRouter](https://openrouter.ai/keys) for the agent model. Or pick **This computer** for engines that need no key; the window names the download size and asks first.
4. Press **Test and start**. Each part gets real input and shows what it heard and how fast it answered.
5. The agent says it is ready. Give your first task: "Tell Claude Code to list the files in this project."

Next times, `/jarvis` opens the window, and it connects by itself.

### Tips for hands-free work

- Wear headphones. Without them, the agent can hear its own voice.
- Sessions opened by voice start in auto mode. In sessions you start yourself, turn on auto mode in Claude Code (Shift+Tab), or add allow rules for the commands you trust. The agent cannot approve a permission prompt; it only tells you that one waits.
- Start with the session name when two or more are linked: "In api, run the tests."
- Say a long task in one go. Short pauses are fine; the agent waits until you finish.
- To stop the agent's own speech, just talk. To stop Claude Code, say "stop".

## Things you can say

| You say | What happens |
| --- | --- |
| "Pull up my research session from yesterday." | A terminal opens with Claude Code and its last conversation in that folder. |
| "Open a new session in habit tracker." | A terminal opens with a new Claude Code session there. It links by itself. |
| "Ask research whether SQLite still works for phone sync." | The question goes to that session only. You hear the answer in a sentence or two. |
| "In api, run the tests, but don't fix anything." | Claude Code gets your words as you said them, limits included. |
| "Actually, stop that. Use only the standard library, then carry on." | The running turn stops, and the new instructions go in the same step. |
| "Read me the full answer." | The agent reads Claude Code's last answer in full. |
| "Commit it." | "I'll send: commit it, in habit-tracker. Go ahead?" It sends after your yes. |

## How it differs from `/voice`

| | Built-in `/voice` | Jarvis |
| --- | --- | --- |
| What it is | Dictation into the prompt box | A voice agent that talks back |
| Sessions | The one in front of you | Several at once, by project name |
| While Claude Code works | Silent | Short progress updates, questions answered |
| Stop a running turn | At the keyboard | By voice, with new instructions |
| Permission prompts | At the screen | At the screen; the agent tells you one waits |

## Requirements

- Claude Code 2.1.303+
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- A browser with a microphone. With Chrome or Edge, the voice window opens on its own, without tabs. Headphones recommended.
- For the defaults, two API keys: ElevenLabs and OpenRouter. Other providers, and engines on this computer with no key, are on the settings page. See [Where each part runs](#where-each-part-runs).

## Usage

```
/jarvis           link this session, start the voice server, open the voice window
/jarvis settings  open all settings: providers, voices, prompt
/jarvis off       unlink this session
/jarvis quit      stop the voice server for all sessions
```

Next times, the voice window connects by itself and shows the linked sessions, what each one does, and the conversation. Tap the microphone to mute. The gear opens the three parts again. If the window does not open by itself, open http://127.0.0.1:7860/voice.

### Several sessions

Run `/jarvis` in each session you want to talk to. Each session links under its folder name, for example `shop` and `api`. Name the session when you speak: "in api, run the tests". With one session linked, no name is needed. If the agent cannot tell which session you mean, it asks.

Say "open a new session in api" and the agent opens a terminal window with Claude Code in that folder. It asks first only when the folder is unclear. The new session links by itself, and a task you gave goes to it. Say "pull up the research session" to continue the last conversation in that folder instead.

- The agent looks for the folder in the projects folder from the settings page (`JARVIS_PROJECTS`), and next to the linked sessions.
- The terminal is Terminal (or your handler for `.command` files) on macOS, a console window on Windows, and `x-terminal-emulator`, GNOME Terminal, Konsole or xterm on Linux.
- On macOS and Linux, set `JARVIS_TERMINAL` to use another terminal: a command that runs its last argument with `sh -c`, for example `kitty` or `wezterm start --`.

The voice server runs on its own, so closing the session that started it does not stop it. It stops after 10 minutes with no linked session and no voice window, or on `/jarvis quit`.

### Tray

The server shows an icon in the system tray (the macOS menu bar). Its colour gives the state: grey with no voice window, green listening, blue Claude Code working, orange Claude Code waiting for your approval, red settings to fix. The menu lists the linked sessions and has Open voice window, Mute microphone, Settings and Quit. Set `JARVIS_TRAY=off` to run without it. On Linux, the icon needs a desktop with tray support.

### Troubleshooting

| Symptom | What to do |
| --- | --- |
| No window opens | Open http://127.0.0.1:7860/voice. If it does not load, read `~/.config/jarvis/start.log`. |
| `/jarvis` reports that `uv` is missing | Install uv, then restart Claude Code so it finds uv on the `PATH`. |
| The agent interrupts itself or answers its own words | Wear headphones. |
| "No Claude Code session is listening" | Run `/jarvis` in that session. The status line shows `connected as <folder>`. |
| A new session opened by voice does not link | Confirm the folder trust question in its terminal. |
| Claude Code stops and the agent says it waits for you | A permission prompt waits at the screen. Answer it there, or use accept-edits mode. |
| The agent mishears names | Pick an API for speech recognition; local engines know fewer names. Rename a folder to a word that is easy to say. |
| Answers are slow | **Test and start** shows the time of each part. The slowest part is the one to change. |
| Silence after `/reload-plugins` | Run `/jarvis` again. |
| Something else | Read `server.log` in `~/.config/jarvis/`, and open an issue with its last lines. |

### Uninstall

1. Run `/jarvis quit` to stop the voice server.
2. On the settings page, under **On this computer**, remove the local engines you installed. This deletes their models and packages.
3. Run `claude plugin uninstall jarvis@harishteens`, then `claude plugin marketplace remove harishteens`.
4. Delete `~/.config/jarvis/`: your settings, keys, rules and logs.

## Where each part runs

The agent has three parts: speech recognition, the agent model and the voice. Pick where each one runs in the voice window or on the settings page, http://127.0.0.1:7860/settings.

| | API | This computer | Your server |
| --- | --- | --- | --- |
| Speech recognition | ElevenLabs, Deepgram, AssemblyAI, Cartesia, OpenAI | Moonshine, Whisper | any `/v1/audio/transcriptions` server |
| Agent model | OpenRouter, OpenAI, Anthropic, Google, Groq | Ollama, LM Studio, llama.cpp | any OpenAI-compatible server |
| Voice | ElevenLabs, Cartesia, OpenAI, Deepgram | Kokoro, Piper, Pocket TTS | any `/v1/audio/speech` server |
| Cost | per use, on your provider account | none | your server |

The agent model only runs the conversation; Claude Code does the work. Pick a fast model with reliable tool calling. Claude Code itself is billed as usual.

The settings page lists the voices of the provider with samples and the OpenRouter models with prices. Changes apply when you save: the voice window reconnects with them, with no restart. The page uses [Web Awesome](https://webawesome.com) components from jsDelivr, so it needs internet access. It writes `~/.config/jarvis/.env` (mode 600). You can edit that file instead; a variable in the shell environment overrides it.

<details>
<summary><b>All settings</b></summary>

| | Variable | Values | Default |
| --- | --- | --- | --- |
| Speech-to-text | `JARVIS_STT` | `elevenlabs` `deepgram` `assemblyai` `cartesia` `openai` `moonshine` `whisper` `compatible` | `elevenlabs` |
| STT language | `JARVIS_STT_LANGUAGE` | provider language code, for example `uk`, `multi` | provider default |
| STT model | `JARVIS_STT_MODEL` | provider model name; for `whisper` the size: `tiny` `base` `small` `medium` `large-v3-turbo` `large-v3` | provider default, `small` for `whisper` |
| LLM | `JARVIS_LLM` | `openrouter` `openai` `anthropic` `google` `groq` `ollama` `lmstudio` `llamacpp` `compatible` | `openrouter` |
| LLM model | `JARVIS_LLM_MODEL` | provider model name | Claude Haiku 5.5 on OpenRouter and Anthropic, `gpt-6-luna` on OpenAI, `gemini-3.6-flash` on Google, `openai/gpt-oss-120b` on Groq |
| Text-to-speech | `JARVIS_TTS` | `elevenlabs` `cartesia` `openai` `deepgram` `kokoro` `piper` `pocket` `compatible` | `elevenlabs` |
| Voice | `JARVIS_TTS_VOICE` | provider voice id | provider default |
| Speech speed | `JARVIS_TTS_SPEED` | `0.7` to `1.2` | `1.0` |
| Progress interval | `JARVIS_NARRATION_SECONDS` | `10` to `300` | `30` |
| Projects folder | `JARVIS_PROJECTS` | a folder with your projects | none |
| Terminal | `JARVIS_TERMINAL` | a terminal command, macOS and Linux | the system terminal |

Keys: `ASSEMBLYAI_API_KEY`, `DEEPGRAM_API_KEY`, `CARTESIA_API_KEY`, `OPENAI_API_KEY`, `OPENROUTER_API_KEY`, `ANTHROPIC_API_KEY`, `GOOGLE_API_KEY`, `GROQ_API_KEY`, `ELEVENLABS_API_KEY`. Shell environment variables work too.

`JARVIS_LLM_BODY` is merged into each request, for example `{"chat_template_kwargs": {"enable_thinking": false}}`. For Claude models on OpenRouter, reasoning is off, since a spoken reply cannot wait for it; set `{"reasoning": {"enabled": true}}` to turn it on. Other models keep their own default.

</details>

<details>
<summary><b>Speech on this computer</b></summary>

These engines run on this computer, with no API key and no audio sent out:

| Engine | Part | Languages | Download |
| --- | --- | --- | --- |
| [Moonshine](https://github.com/moonshine-ai/moonshine) | speech-to-text | 10, one model each | 50 MB packages, 140 MB model |
| [Whisper](https://github.com/SYSTRAN/faster-whisper) | speech-to-text | 99 | 15 MB packages, 75 MB (`tiny`) to 3 GB (`large-v3`) model |
| [Kokoro](https://github.com/thewh1teagle/kokoro-onnx) | text-to-speech | English | 25 MB packages, 340 MB model |
| [Piper](https://github.com/OHF-Voice/piper1-gpl) | text-to-speech | 50, one model per voice | 50 MB packages, 20 to 110 MB voice |
| [Pocket TTS](https://github.com/kyutai-labs/pocket-tts) | text-to-speech | English | 600 MB packages with PyTorch, 450 MB model |

None of them is part of the install. When you pick one, as **This computer** in the voice window or in the settings, a dialog names the download size and asks first. The plugin then installs the engine's packages into its own environment and downloads the model. The settings page, under **On this computer**, shows the progress. It also removes an engine you no longer use: its models, and its packages that no other installed engine needs. It warns when this computer has less than 8 GB of memory or 4 cores.

Moonshine's models for languages other than English use the non-commercial [Moonshine Community License](https://www.moonshine.ai/license).

Local engines are slower than the API providers. Whisper `small` hears well in most languages; `base` and `tiny` answer faster and mishear more. On an NVIDIA GPU, Whisper uses it.

The language list of each speech-to-text provider comes from the provider itself: pipecat's map of verified languages, Deepgram's model list, Moonshine's catalog.

</details>

<a name="llm-apps-on-this-computer"></a>
<details>
<summary><b>LLM apps on this computer</b></summary>

The agent model can run in an app on this computer. The plugin does not install the app: install it, download a model, and keep it running.

| App | `JARVIS_LLM` | Address | Steps |
| --- | --- | --- | --- |
| [Ollama](https://ollama.com/download) | `ollama` | `localhost:11434` | Install Ollama. Run `ollama pull <model>`. Start Ollama with `OLLAMA_CONTEXT_LENGTH=32768`, since its default context is short. |
| [LM Studio](https://lmstudio.ai) | `lmstudio` | `localhost:1234` | Install LM Studio. Download a model. In the Developer tab, load the model and start the server. |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) | `llamacpp` | `localhost:8080` | Install llama.cpp. Run `llama-server -m <model.gguf> --jinja`. `--jinja` turns on tool calls. |

Then pick **This computer** for the agent model and the app. The voice window lists the models the app serves. Set `JARVIS_LLM_MODEL` when you edit the config file instead.

Pick a model that calls tools reliably; the **Test** button checks it. For an app on another computer or port, pick **Your server** and give its address.

</details>

<details>
<summary><b>Your own servers</b></summary>

Each part can run on a server you run: at home, in an office cluster, or on a rented GPU. The plugin needs its address, and a key if the server asks for one. Model size does not matter to the plugin; the server does the work. Each part uses the matching OpenAI API shape:

| Part | `compatible` needs | Server examples |
| --- | --- | --- |
| Speech-to-text | `JARVIS_STT_URL`, `JARVIS_STT_MODEL`, optional `JARVIS_STT_KEY` | Whisper servers on `/v1/audio/transcriptions`, for example speaches or vLLM |
| LLM | `JARVIS_LLM_URL`, `JARVIS_LLM_MODEL`, optional `JARVIS_LLM_KEY` | vLLM, SGLang, llama.cpp, LM Studio, TGI |
| Text-to-speech | `JARVIS_TTS_URL`, `JARVIS_TTS_MODEL`, `JARVIS_TTS_VOICE`, optional `JARVIS_TTS_KEY` | servers on `/v1/audio/speech` with `pcm` output, for example Kokoro-FastAPI |

```
JARVIS_LLM=compatible
JARVIS_LLM_URL=http://gpu-box:8000/v1
JARVIS_LLM_MODEL=qwen3.6-35b-a3b
```

What the LLM server needs:

- **Tool calling on.** The agent drives Claude Code through tools. In vLLM, start the server with `--enable-auto-tool-choice` and the `--tool-call-parser` of the model.
- **A context window of 16k tokens or more.** The plugin reads the window from the server's `/v1/models` and summarizes the older messages before they fill it.
- **A first token in about a second.** Slower than 2 s feels broken in a spoken conversation.

The **Test** button checks all three: it sends three typical commands to the model and reports which it got right, and it warns on a slow answer or a small window. The voice window and the settings page both have it.

</details>

## Your rules and prompt

Two Markdown files in `~/.config/jarvis/` change what the agent is told. Edit them in any editor or in the Behaviour section of the settings page.

- `rules.md`: your rules, appended to the prompt. For example: "Call me Alex. Never send a push without asking twice."
- `prompt.md`: your copy of the [built-in prompt](src/jarvis/prompts/system.md), used in its place. The built-in prompt is tuned for Claude Haiku; adjust your copy when you pick another model. When an update changes the built-in prompt, the settings page says your copy is older. Delete the file, or press Reset, to go back to the built-in prompt.

## How it works

```
                                                    ┌── long-poll ── mod in Claude Code (research)
voice window ── WebRTC ── voice server (pipecat) ───┤
(microphone)              127.0.0.1:7860            └── long-poll ── mod in Claude Code (habit-tracker)
```

- The plugin contains a Claude Code [mod](https://code.claude.com/docs/en/plugins/mods/overview) and a [pipecat](https://github.com/pipecat-ai/pipecat) voice server.
- The voice LLM has three tools: `send_task`, `abort` with optional new instructions, and `open_session`. The mod in each linked session long-polls the server and submits each task to Claude Code as your prompt.
- `/jarvis` runs `jarvis start`, which starts the server as a detached process and exits once it answers.
- The mod reports each tool-calling step and each final answer back. Progress is spoken at most every 30 s (`JARVIS_NARRATION_SECONDS`), only in a pause, and never over you.
- On connect, each mod sends the newest part of its visible session history, about 6k tokens, so the agent has context.
- Context is append-only, so LLM servers can reuse their prompt cache. Claude models on OpenRouter get explicit cache points.
- Past 40k tokens, the older messages are summarized and the newest 12 are kept.

Security:

- The server listens on 127.0.0.1 only.
- It refuses each request whose `Origin` or `Host` is not the server itself, so a website open in your browser cannot reach the voice agent, and DNS rebinding fails.
- The mod and tray routes require the token in `~/.config/jarvis/token` (mode 600). The page API requires the token the pages carry.

Logs: `server.log`, `start.log` and `tray.log` in `~/.config/jarvis/`.

### What leaves your computer

| Data | Goes to |
| --- | --- |
| Your voice | The speech recognition provider you pick. With a local engine, nowhere. |
| Your words, Claude Code's progress lines and answers, about 6k tokens of each session's visible history | The agent model provider you pick. With a local app or your server, nowhere else. |
| The agent's replies | The voice provider you pick. With a local engine, nowhere. |
| Your code and files | Nowhere through jarvis. Claude Code works as it always does. |

Keys stay in `~/.config/jarvis/.env` and go only to their own provider.

## FAQ

**How is this different from `/voice`?** `/voice` dictates into the prompt box. Jarvis is an agent that talks back, works with several sessions and does not wait for Claude Code to finish.

**What does it cost?** Jarvis is free. You pay your providers for the speech minutes, tokens and characters of the models you pick. With engines on this computer, the voice part costs nothing.

**Can the agent approve actions?** No. Permission prompts stay at the screen, for you.

**Does it work with other coding agents?** No. It is a Claude Code plugin: the mod lives in Claude Code's events.

**Which languages?** The agent speaks the language you speak, as far as the providers you pick support it. Set the speech recognition language on the settings page; the default is English.

## Limitations

- One voice window at a time. A new one replaces the old one.
- The agent cannot answer permission prompts. Use auto mode or allow rules for hands-free work.
- The voice agent is an LLM: now and then it asks an extra question or words a reply oddly. Hard-to-undo steps get a read-back first.
- Mods are an early-access Claude Code API and can change.
- Run `/jarvis` again after `/reload-plugins`.

## Development

```
uv sync
uv run pytest
uv run ruff check src tests scripts
uv run ruff format --check src tests scripts
(cd ui && npm run build)
claude plugin test .
claude plugin validate .
claude --plugin-dir .      # load the mod from this checkout
```

## Contributing

Bug reports, ideas and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md). Report a security issue as [SECURITY.md](SECURITY.md) says.

## License

[MIT](LICENSE)

---

Jarvis is maintained by [HarishTeens](https://github.com/HarishTeens). It is based on [voice-relay](https://github.com/softcery/claude-code-voice-relay) by [Softcery](https://softcery.com), used under the MIT license.
