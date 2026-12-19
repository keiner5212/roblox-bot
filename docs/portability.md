# Portability

The project is built for one setup: Linux with KDE Plasma, the game in a native
Wayland window, and keys sent through uinput. Everything that depends on that
setup is listed here, with the place to change.

## The parts that are tied to the system

| piece | where | what changes on another system |
| --- | --- | --- |
| screen capture | `capture_helper.c`, `KWinCapture` in `bunker_watch.py:136` | the KWin ScreenShot2 D-Bus call exists only on KDE. On GNOME the XDG portal does the same job but took 250 ms, on X11 the X server can be grabbed directly, on macOS the capture API of the system |
| screenshot permission | `ensure_helper` in `bunker_watch.py:97` | under Wayland the compositor only lets registered callers take screenshots, that is the desktop entry with `X-KDE-DBUS-Restricted-Interfaces` plus `kbuildsycoca6`. Other compositors use their own rule, GNOME the portal, X11 nothing |
| compiling the helper | `ensure_helper` in `bunker_watch.py:107` | `gcc` with the `gio-2.0` flags is a Linux and GLib thing |
| key injection | `KeySender` in `bunker_watch.py:307` | uinput is Linux only. macOS needs CGEvent, Windows needs SendInput |
| focus check | `FocusWatcher` in `bunker_watch.py:330` | python-xlib reads `_NET_ACTIVE_WINDOW`, so it only works under X11. It is optional, `--no-focus-check` turns it off |
| screen size | `logical_screen_size` in `bunker_watch.py:82` | the Gdk call is GTK, so it works on GNOME and on KDE, not on macOS or Windows |
| HUD | `Hud` in `bunker_watch.py:367` | tkinter is on macOS and Windows too, but staying on top without taking the focus behaves differently under Wayland |
| single instance lock | `acquire_lock` in `bunker_watch.py:595` | `fcntl.flock` is POSIX, Windows needs `msvcrt.locking` |
| dependencies | `pyproject.toml:6` | `evdev` and `python-xlib` only install on Linux, they have to be dropped on other systems |

## The parts that travel

- the button detection with HSV and connected components,
- the OCR of the ping with rapidocr,
- the loop and every timing rule, they are plain Python and OpenCV.

## The regions and the screen layout

The regions in `Settings` (`bunker_watch.py:46`) are fractions of the screen,
so they survive a resize, but they assume the same window layout and the same
UI scale of the game. After a resolution change, a different monitor or a
different scale, check the `coords` line in the panel and move the two
regions.

The ping region is the fragile one, it is a small slice of the screen where
the number under the `NetworkPing` label has to be.

## Porting order

1. the capture, it is the piece with the most work,
2. the keys,
3. the focus check, or drop it with `--no-focus-check`,
4. the HUD and the screen size,
5. the dependencies in `pyproject.toml`.

The loop itself does not change, and neither do the timing rules in
`docs/decisions.md`.
