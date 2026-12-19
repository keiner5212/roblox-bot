# AGENTS.md

## What this is

A watcher for the Roblox bunker prompt. It reads the button color and the
network ping from the screen and presses `q` and `f` on a ping driven
schedule.

## Commands

```bash
uv venv --python 3.14 --system-site-packages .venv   # tkinter only exists in the system python
uv sync
.venv/bin/python bunker_watch.py
```

`ctrl+c` stops it. `--hud-x`, `--hud-y` and `--no-focus-check` are the only
flags.

## Layout

| path | role |
| --- | --- |
| `bunker_watch.py` | everything: capture, detection, ping, keys, HUD, loop |
| `capture_helper.c` | the KWin helper, compiled on first run into `bin/rob-capture` |
| `docs/setup.md` | install, permissions, troubleshooting |
| `docs/how-it-works.md` | the loop, the regions, the timing rules |
| `docs/decisions.md` | every decision and its reason |
| `.k-agent/NOTES.md` | durable notes for the agent |

## Rules

- Do not change the loop while it works. The timing rules are what make it
  work and there is no test suite, so a change is only safe if the user asked
  for it and it is explained in `docs/decisions.md`.
- Keep the rules in `docs/decisions.md` in sync. A new decision goes there
  with the reason next to it, that file is the memory of the project.
- A comment only when the reason is not visible in the code. One short ASCII
  sentence.
- ASCII only, in code, docs and commits.
- The user facing strings stay in Spanish, the rest of the repo is in English.
- Generated paths stay out of git: `bin/`, `.venv/`, `.cache/`, `.tmp/`,
  `__pycache__/`. `uv.lock` stays in.
- No LICENSE file, the repo stays private.
- The commit identity comes from `gitm`. `gitm use personal` needs a remote, so
  run it once the GitHub repo exists. Until then the repo-local identity is
  already set to the same account.

## Checks

```bash
.venv/bin/python -m py_compile bunker_watch.py
```

There is no test suite. When a change touches the loop, say so and let the
user run it.
