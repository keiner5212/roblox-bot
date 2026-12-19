# How it works

## The loop

Every tick does the same four things:

1. grab the button region of the screen,
2. decide if the button is red, green or not there,
3. press `q`, and press `f` if the rules below allow it,
4. sleep until the next tick.

One tick lasts `ping / 4` ms. The ping is the round trip to the game server,
so a quarter of it is the shortest interval that still reacts fast enough to
catch the green window without spending the whole loop on captures.

## The regions

Both regions are given as fractions of the screen, so they follow the display
size.

| region | x | y | what it holds |
| --- | --- | --- | --- |
| button | 0.30 to 0.70 | 0.66 to 0.86 | the bunker prompt, in the middle band |
| ping | 0.834 to 0.857 | 0.1185 to 0.1330 | the number under the `NetworkPing` label |

## The color rule

The region is converted to HSV and two masks are built:

- red: hue up to 8 or from 172 on, saturation from 120, value from 80,
- green: hue 40 to 85, saturation from 80, value from 70.

Connected components of each mask are filtered: area from 2500 px, width from
120 px, height from 20 px, at least 55 percent of the box filled, and the
center within 3 percent of the screen center. The biggest survivor wins.

Red means the player is inside the bunker, green means the player is outside
and can enter. If a red and a green blob show up with a similar size, the
frame is ambiguous and the state is reported as none, because a wrong guess
would send `f` at the wrong moment.

## The timing rules around f

| rule | reason |
| --- | --- |
| `f` only while the button reads green | a red button means the player is already inside |
| two green frames in a row | one frame can be stale or mid transition |
| wait `ping / 2` ms after the first green | the server needs a round trip to register the bunker |
| no second `f` until the button turns red | a second `f` would walk the player out again |
| give up on that wait after `2 * ping` ms | the button may never turn red, and the player must be able to enter again |

`q` is different. It builds the bunker, so it goes out on every capture,
whatever the button says.

## The ping

The ping number is read with OCR: the small region is enlarged six times and
only the recognizer runs, no text detection, because the region holds one
number. It is read every two seconds on its own thread, so a slow OCR never
delays the button loop.

A read is dropped when it is outside 5 to 999, or when it is far from the
median of the last readings. A wrong ping would move every timing in the
loop, so a bad read is ignored instead of trusted.

## The focus check

The game is a native Wayland window, so it never shows up as the focused X11
window. If some other X11 window owns the focus, the user is typing
somewhere else and the keys are held back. `--no-focus-check` turns that off.

## The panel

The HUD is a tkinter window with no decorations, always on top, refreshed
every 100 ms. Override redirect keeps it from ever taking the focus away from
the game.
