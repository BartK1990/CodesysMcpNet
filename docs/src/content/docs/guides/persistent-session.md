---
title: Persistent session
description: How the server keeps CODESYS running between calls.
---

Starting CODESYS and opening a project takes 30–60 seconds. By default
(`KeepSessionAlive: true`) the server pays that only once: it runs
`CODESYS.exe --noUI --runscript=session_host.py`, keeps the project open, and hands each
request to that instance. Warm calls take a second or two.

- With `StartSessionOnStartup` (default), CODESYS is started as soon as the server starts and
  a project is configured. Otherwise the first call starts it.
- Calls for one project run one at a time. If a client sends several at once, the later ones wait
  for their turn; the settings page and `GET /session` (`queuedRequests`) show how many are waiting.
- No call is handed to CODESYS until it has started and reported ready. If that takes longer than
  `SessionStartTimeoutSeconds` (default 300), CODESYS is terminated and the call fails; the next
  call starts it again.
- If CODESYS exits while starting, it is started once more. Several CODESYS processes (other
  projects, the IDE) share option files, and one that finds such a file in use quits. If it exits
  again, the call fails with the reason CODESYS reported.
- A session that is running but does not pick up a call within a minute is replaced
  automatically, and the call is sent to the new one. It had not run yet, so nothing is executed
  twice.
- If the `.project` file changes on disk, the project is reloaded. If a different project is
  saved on the settings page, the session switches to it. If the executable or profile
  changes, CODESYS is restarted.
- A request that fails leaves no unsaved changes behind: the project is closed without saving,
  just as a failed one-shot run would.
- A request that times out (`TimeoutSeconds`) kills the session; the next call starts a new one.
- `SessionIdleMinutes` > 0 stops CODESYS after that many minutes without calls.
- With [Max projects](/CodesysMcpNet/guides/multiple-projects/) above 1, every configured
  project gets its own session (its own CODESYS instance), started, stopped and shown
  separately.

:::caution[The project is locked while the session runs]
While the session runs, CODESYS holds the project open, so opening it in the CODESYS IDE at the
same time is not supported. Click **Stop** on the settings page (or `POST /session/stop`) to
release the file; the next call starts the session again.
:::

**Stop** waits for the running script to finish. If a script is stuck, use **Force stop** (or
`POST /session/stop?force=true`): it kills CODESYS at once. Unsaved changes are lost, a save or a
PLC download in progress can be left incomplete, and the running call and all waiting ones fail.

Set `KeepSessionAlive` to `false` to start a separate CODESYS for every call instead. That's
slower, but never keeps the project open.
