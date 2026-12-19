# rob-auto

Watches the Roblox bunker prompt on screen, reads the network ping, and presses
`q` and `f` on a ping driven schedule.

## Requirements

- KDE Plasma (KWin), with the game in a native Wayland window
- Python 3.12 or newer, and `uv`
- `gcc` and `pkg-config` with the `gio-2.0` headers
- read and write access to `/dev/uinput`

## Install

```bash
uv venv --python 3.14 --system-site-packages .venv
uv sync
```

`--system-site-packages` is needed because the HUD uses tkinter, which only
exists in the system python.

## Run

```bash
.venv/bin/python bunker_watch.py
```

`ctrl+c` stops it and prints the stats.

| flag | meaning |
| --- | --- |
| `--hud-x N` | horizontal position of the panel, default 16 |
| `--hud-y N` | vertical position of the panel, default 120 |
| `--no-focus-check` | send keys even when another X11 window owns the focus |

## Docs

- [docs/setup.md](docs/setup.md): full install, permissions, troubleshooting
- [docs/how-it-works.md](docs/how-it-works.md): the loop, the regions, the timing
- [docs/decisions.md](docs/decisions.md): every decision and the reason for it
- [docs/portability.md](docs/portability.md): what to change to run it on another system
- [AGENTS.md](AGENTS.md): rules for anyone changing this repo
