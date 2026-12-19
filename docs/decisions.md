# Decisions

Every choice the project makes, and why it was made.

| decision | why |
| --- | --- |
| Read the screen instead of the game state | the client exposes no API for the bunker prompt, so the pixels are the only surface available |
| Capture through the KWin ScreenShot2 D-Bus API | the Roblox client is a native Wayland window that X11 grabs never see; the API takes about 6 ms per region while the XDG portal took 250 ms |
| A C helper that pipes the raw pixels | the frames never touch the disk, they go straight into memory, and the D-Bus call is one message |
| Rebuild the helper when the source is newer | the repo stays free of binaries and the helper always matches `capture_helper.c` |
| Register the helper with a desktop entry | KWin only allows screenshots from callers whose desktop entry declares `X-KDE-DBUS-Restricted-Interfaces=org.kde.KWin.ScreenShot2` |
| Send the keys through uinput | the game is native Wayland, so X11 key injection does not reach it; uinput is injected by the kernel and lands on whatever has the focus |
| Sample the button every `ping / 4` ms | the green window has to be caught and a capture already costs time, a quarter round trip reacts under one tick |
| Press `q` on every capture | building a bunker must always be armed, and pressing it while inside is harmless |
| Press `f` only on green, and only after two green frames | a single frame can be stale or mid transition, two consecutive green frames removes the false trigger |
| Wait `ping / 2` ms after green before the first `f` | the server needs a round trip to register the bunker, otherwise the entry request arrives too early |
| Never send a second `f` until the button turns red | a second `f` would walk the player out of the bunker again |
| Cap that wait at `2 * ping` ms | the button may never turn red and the player still has to be able to enter |
| Read the ping every 2 s on its own thread | the ping changes slowly, the OCR costs milliseconds, and it must not delay the button loop |
| Drop ping outliers by range and median | a wrong ping moves every timing in the loop, so a bad read is ignored instead of trusted |
| Check the X11 focus before sending keys | the game is native Wayland and never appears in the X11 focus, so a foreign X11 window holding the focus means the user is typing elsewhere |
| HUD override redirect and always on top | a normal window would steal the focus and break the game |
| One instance at a time | two watchers would fight over the same keys, so the second one exits |
| Keep only the last frame and the last numbers | memory stays flat at about 185 MB with the OCR models included |
| Commit `uv.lock` | the exact dependency versions matter for the OCR model to behave the same |
| Keep the user facing strings in Spanish | they are the ones the player reads in the panel and in the terminal |
| No LICENSE file, the repo stays private | the project is not published, so no reuse rights are granted |
| The loop stays untouched while it works | there is no test suite, so the timing rules are verified by playing, not by a check |
| Keep the system specific pieces in one short list | `docs/portability.md` says what to change on another system, so a port starts with the capture and the keys and leaves the loop alone |
| Keep the detection, the OCR and the loop plain | they are ordinary Python and OpenCV, so a port to another system does not have to touch the parts that already work |
