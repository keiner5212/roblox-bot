# Setup

## 1. System packages

The capture helper is a C program that talks to KWin over D-Bus, so the
compiler and the GIO headers are needed.

Debian and Ubuntu:

```bash
sudo apt install gcc pkg-config libglib2.0-dev
```

Plasma also ships `kbuildsycoca6`, used once to refresh the desktop entry
cache. On Debian it comes from `kcoreaddons`.

## 2. Permission for the virtual keyboard

Keys are injected through `/dev/uinput`, which is owned by root.

```bash
sudo modprobe uinput
sudo usermod -aG input "$USER"
```

Log out and back in for the group to apply. Check it with:

```bash
ls -l /dev/uinput
```

## 3. Python environment

```bash
uv venv --python 3.14 --system-site-packages .venv
uv sync
```

`--system-site-packages` is required because the HUD uses tkinter, which only
exists in the system python, not in the wheels that `uv` installs. If `uv sync`
ever recreates the virtualenv, run the `uv venv` line again.

## 4. First run

The first start does two things by itself:

- compiles `capture_helper.c` into `bin/rob-capture` with `gcc`, and rebuilds it
  whenever the source is newer, so the binary never has to be committed;
- writes `~/.local/share/applications/rob-auto-capture.desktop` and runs
  `kbuildsycoca6`, because KWin only lets a registered caller take screenshots.

## 5. Run

```bash
.venv/bin/python bunker_watch.py
```

The game has to be open and the bunker prompt has to be on screen. The panel
shows the button state, the ping, the counters and the capture rate.

## Troubleshooting

| symptom | cause | fix |
| --- | --- | --- |
| `captura fallida: ...` | the helper died or KWin refused | run it again and check that Plasma is the running desktop |
| `helper parado: ...` | the pipe to `bin/rob-capture` broke | delete `bin/` so the helper is compiled again |
| permission denied on `/dev/uinput` | the `input` group is missing | follow step 2 and log back in |
| black or empty regions | the game runs in another session | the helper only sees the Plasma session it belongs to |
| the panel shows a window name after `foco` | another X11 window has the focus | close it, or start with `--no-focus-check` |
| no `f` presses | the button never read green for two frames | check the `coords` line, the region may not match the game layout |
