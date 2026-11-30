# Security

## Report a vulnerability

Do not open a public issue for a security problem. Report it privately: on the [Security tab](https://github.com/HarishTeens/jarvis/security), press **Report a vulnerability**. Add the steps to reproduce it and the effect.

We answer within 5 working days.

## Scope

In scope:
- The voice server: its routes, the `Origin` and `Host` guard, the token checks.
- The mod in Claude Code and what it submits as a prompt.
- How keys and settings are stored in `~/.config/jarvis/`.
- The Jarvis workspace: its page token and WebSocket, what lets the agent start, stop or delete work, and the closed frame of the scratchpad.

Out of scope:
- Problems in Claude Code, pipecat or a provider's service. Report those to their owners.
- An attack that needs local access as the same user, which already reads the keys.

## What the workspace keeps

In `~/.config/jarvis/`: the agent's chat, the scratchpad, canvas boards and the icon library, deleted sessions (`trash/`) and your calibration recordings. They can hold private work. Delete what you no longer need.

## Supported versions

The latest release gets fixes.
