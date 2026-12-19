#!/usr/bin/env python3
"""Bunker watcher for the Roblox game.

Reads the bunker button color and the network ping from the screen, then
presses q and f on a ping driven schedule.
"""

from __future__ import annotations

import argparse
import dataclasses
import os
import pathlib
import re
import signal
import statistics
import struct
import subprocess
import sys
import threading
import time
from enum import Enum

import cv2
import numpy as np
import tkinter as tk
from evdev import UInput, ecodes

PROJECT_DIR = pathlib.Path(__file__).resolve().parent
HELPER_SOURCE = PROJECT_DIR / "capture_helper.c"
HELPER_PATH = PROJECT_DIR / "bin" / "rob-capture"
DESKTOP_ENTRY = pathlib.Path.home() / ".local/share/applications/rob-auto-capture.desktop"
LOCK_PATH = PROJECT_DIR / ".tmp" / "bunker_watch.lock"
RESTRICTED_INTERFACE = "org.kde.KWin.ScreenShot2"
CAPTURE_DIVISOR = 4


class ButtonState(Enum):
    NONE = "sin boton"
    RED = "ROJO (dentro)"
    GREEN = "VERDE (fuera)"


@dataclasses.dataclass(frozen=True)
class Settings:
    button_box: tuple[float, float, float, float] = (0.30, 0.66, 0.70, 0.86)
    ping_value_box: tuple[float, float, float, float] = (0.834, 0.1185, 0.857, 0.1330)
    min_button_area: int = 2500
    min_button_width: int = 120
    min_button_height: int = 20
    min_fill_ratio: float = 0.55
    max_center_offset: float = 0.03
    fallback_ping_ms: int = 100
    settle_factor: float = 0.5
    green_frames: int = 2
    ping_interval: float = 2.0
    hud_pos: tuple[int, int] = (16, 120)
    focus_check: bool = True


@dataclasses.dataclass
class Stats:
    captures: int = 0
    q_presses: int = 0
    f_presses: int = 0
    red_ticks: int = 0
    green_ticks: int = 0
    none_ticks: int = 0
    pings: list[int] = dataclasses.field(default_factory=list)
    started: float = dataclasses.field(default_factory=time.monotonic)

    def add_ping(self, value: int) -> None:
        self.pings.append(value)
        if len(self.pings) > 120:
            del self.pings[:-120]


class GrabError(RuntimeError):
    pass


def logical_screen_size() -> tuple[int, int]:
    try:
        import gi

        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk

        display = Gdk.Display.get_default()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        geometry = monitor.get_geometry()
        return geometry.width, geometry.height
    except Exception:
        return 1920, 1080


def ensure_helper() -> bool:
    """Compiles the capture helper and lets KWin authorize it."""
    if not HELPER_SOURCE.exists():
        print(f"falta {HELPER_SOURCE}")
        return False
    rebuild = not HELPER_PATH.exists() or (
        HELPER_PATH.stat().st_mtime < HELPER_SOURCE.stat().st_mtime
    )
    if rebuild:
        HELPER_PATH.parent.mkdir(parents=True, exist_ok=True)
        flags = subprocess.run(
            ["pkg-config", "--cflags", "--libs", "gio-2.0"], capture_output=True, text=True
        ).stdout.split()
        build = subprocess.run(
            ["gcc", "-O2", "-o", str(HELPER_PATH), str(HELPER_SOURCE), *flags],
            capture_output=True,
            text=True,
        )
        if build.returncode != 0:
            print(f"no se pudo compilar el helper:\n{build.stderr.strip()[:400]}")
            return False
        print(f"helper compilado en {HELPER_PATH}")

    entry = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Rob Auto Capture\n"
        f"Exec={HELPER_PATH}\n"
        "NoDisplay=true\n"
        f"X-KDE-DBUS-Restricted-Interfaces={RESTRICTED_INTERFACE}\n"
    )
    if not DESKTOP_ENTRY.exists() or DESKTOP_ENTRY.read_text() != entry:
        DESKTOP_ENTRY.parent.mkdir(parents=True, exist_ok=True)
        DESKTOP_ENTRY.write_text(entry)
        subprocess.run(["kbuildsycoca6"], capture_output=True)
        print(f"registrado {DESKTOP_ENTRY}")
    return True


class KWinCapture:
    """Screen regions straight from KWin into memory, no files involved."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._process: subprocess.Popen | None = None

    def _start(self) -> subprocess.Popen:
        if self._process is None or self._process.poll() is not None:
            self._process = subprocess.Popen(
                [str(HELPER_PATH)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
            )
        return self._process

    def grab(self, x: int, y: int, width: int, height: int) -> np.ndarray:
        with self._lock:
            process = self._start()
            try:
                process.stdin.write(f"{x} {y} {width} {height}\n".encode())
                process.stdin.flush()
                header = process.stdout.read(24)
                if len(header) != 24:
                    raise GrabError("respuesta incompleta del helper")
                if header[:4] != b"RBS1":
                    raise GrabError("el helper no pudo capturar la region")
                image_width, image_height, stride, image_format, size = struct.unpack(
                    "<5I", header[4:]
                )
                payload = process.stdout.read(size)
                if len(payload) != size:
                    raise GrabError("pixeles incompletos del helper")
            except (BrokenPipeError, OSError, ValueError) as exc:
                raise GrabError(f"helper parado: {exc}") from exc
        frame = np.frombuffer(payload, np.uint8).reshape(image_height, stride // 4, 4)
        if image_format == 6:
            return frame[:, :, :3].copy()
        return frame[:, :, [2, 1, 0]].copy()

    def close(self) -> None:
        if self._process is not None and self._process.poll() is None:
            self._process.kill()
            self._process.wait()


class ButtonDetector:
    """Finds the big red or green rectangle in the middle band of the screen."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def detect(
        self,
        region: np.ndarray,
        origin: tuple[int, int],
        screen_width: int,
        region_width: int,
    ) -> tuple[ButtonState, tuple[int, int, int, int] | None]:
        hsv = cv2.cvtColor(region, cv2.COLOR_BGR2HSV)
        hue, saturation, value = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
        red = ((hue <= 8) | (hue >= 172)) & (saturation >= 120) & (value >= 80)
        green = (hue >= 40) & (hue <= 85) & (saturation >= 80) & (value >= 70)

        red_blob = self._best_blob(red, origin, screen_width, region_width)
        green_blob = self._best_blob(green, origin, screen_width, region_width)
        if red_blob is None and green_blob is None:
            return ButtonState.NONE, None
        if red_blob is not None and green_blob is not None:
            red_area, red_box = red_blob
            green_area, green_box = green_blob
            if abs(red_area - green_area) < 0.25 * max(red_area, green_area):
                return ButtonState.NONE, red_box
            if red_area > green_area:
                return ButtonState.RED, red_box
            return ButtonState.GREEN, green_box
        if red_blob is not None:
            return ButtonState.RED, red_blob[1]
        return ButtonState.GREEN, green_blob[1]

    def _best_blob(
        self,
        mask: np.ndarray,
        origin: tuple[int, int],
        screen_width: int,
        region_width: int,
    ) -> tuple[int, tuple[int, int, int, int]] | None:
        binary = mask.astype(np.uint8)
        count, _, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
        scale = mask.shape[1] / max(1, region_width)
        best = None
        for index in range(1, count):
            area = int(stats[index, cv2.CC_STAT_AREA])
            width = int(stats[index, cv2.CC_STAT_WIDTH])
            height = int(stats[index, cv2.CC_STAT_HEIGHT])
            if area < self._settings.min_button_area:
                continue
            if width < self._settings.min_button_width * scale:
                continue
            if height < self._settings.min_button_height * scale:
                continue
            if area < self._settings.min_fill_ratio * width * height:
                continue
            left = int(stats[index, cv2.CC_STAT_LEFT])
            center = origin[0] + (left + width / 2) / scale
            if abs(center - screen_width / 2) > self._settings.max_center_offset * screen_width:
                continue
            if best is None or area > best[0]:
                top = int(stats[index, cv2.CC_STAT_TOP])
                best = (
                    area,
                    (
                        origin[0] + int(left / scale),
                        origin[1] + int(top / scale),
                        int(width / scale),
                        int(height / scale),
                    ),
                )
        return best


class PingReader:
    """Reads the millisecond value printed under the NetworkPing label."""

    def __init__(self, settings: Settings, capture: KWinCapture, size: tuple[int, int]) -> None:
        self._settings = settings
        self._capture = capture
        self._size = size
        self._value: int | None = None
        self._history: list[int] = []
        self._engine = None

    def read(self) -> int | None:
        if self._engine is None:
            from rapidocr_onnxruntime import RapidOCR

            self._engine = RapidOCR()
        box = self._settings.ping_value_box
        width, height = self._size
        x0, y0 = int(width * box[0]), int(height * box[1])
        x1, y1 = int(width * box[2]), int(height * box[3])
        region = self._capture.grab(x0, y0, x1 - x0, y1 - y0)
        enlarged = cv2.resize(region, None, fx=6, fy=6, interpolation=cv2.INTER_CUBIC)
        result, _ = self._engine(enlarged, use_det=False, use_cls=False)
        value = self._parse(result)
        if value is not None and self._is_plausible(value):
            self._value = value
            self._history.append(value)
            del self._history[:-5]
        return self._value

    def _parse(self, result) -> int | None:
        if not result:
            return None
        for entry in result:
            text = str(entry[0])
            match = re.search(r"(\d{1,4})\s*ms", text, re.IGNORECASE)
            if match:
                return int(match.group(1))
        return None

    def _is_plausible(self, value: int) -> bool:
        if not 5 <= value <= 999:
            return False
        if len(self._history) >= 3:
            median = statistics.median(self._history)
            if abs(value - median) > max(60, median * 0.6):
                return False
        return True


class KeySender:
    """Injects key presses with a virtual keyboard on /dev/uinput."""

    CODES = {"q": ecodes.KEY_Q, "f": ecodes.KEY_F}

    def __init__(self) -> None:
        self._device = UInput(
            name="bunker-watch",
            events={ecodes.EV_KEY: list(self.CODES.values())},
        )

    def tap(self, name: str, hold: float = 0.02) -> None:
        code = self.CODES[name]
        self._device.write(ecodes.EV_KEY, code, 1)
        self._device.syn()
        time.sleep(hold)
        self._device.write(ecodes.EV_KEY, code, 0)
        self._device.syn()

    def close(self) -> None:
        self._device.close()


class FocusWatcher:
    """Reports the focused X11 window.

    The Roblox client is a native Wayland window, so an X11 focus means the
    focus is somewhere else and keys must not be sent.
    """

    def __init__(self) -> None:
        self._display = None
        self._any_property = None
        try:
            from Xlib import X, display as xdisplay

            self._display = xdisplay.Display()
            self._any_property = X.AnyPropertyType
        except Exception:
            self._display = None

    def focused_x11_window(self) -> str | None:
        if self._display is None:
            return None
        try:
            root = self._display.screen().root
            atom = self._display.intern_atom("_NET_ACTIVE_WINDOW")
            prop = root.get_full_property(atom, self._any_property)
            if prop is None or not prop.value:
                return ""
            window = self._display.create_resource_object("window", prop.value[0])
            return window.get_wm_name() or ""
        except Exception:
            return None

    def close(self) -> None:
        if self._display is not None:
            self._display.close()


class Hud:
    """Small always on top panel that never takes the focus away from the game."""

    LINES = 7

    def __init__(self, settings: Settings) -> None:
        self._labels: list[tk.Label] = []
        self._values: list[str] = [""] * self.LINES

        self._root = tk.Tk()
        self._root.title("bunker-watch")
        self._root.overrideredirect(True)
        self._root.attributes("-topmost", True)
        self._root.configure(bg="#0d1117")
        x, y = settings.hud_pos
        self._root.geometry(f"330x{self.LINES * 20 + 12}+{x}+{y}")

        for _ in range(self.LINES):
            label = tk.Label(
                self._root,
                text="",
                anchor="w",
                justify="left",
                bg="#0d1117",
                fg="#c9d1d9",
                font=("Sans", 9),
            )
            label.pack(anchor="w")
            self._labels.append(label)

    def update(self, values: list[str]) -> None:
        self._values = values

    def run(self) -> None:
        self._root.after(100, self._refresh)
        self._root.mainloop()

    def _refresh(self) -> None:
        for label, value in zip(self._labels, self._values):
            label.configure(text=value)
        self._root.after(100, self._refresh)


class Watcher:
    """The loop: capture, read the button, then press q and f."""

    def __init__(
        self,
        settings: Settings,
        capture: KWinCapture,
        detector: ButtonDetector,
        ping_reader: PingReader,
        sender: KeySender,
        focus: FocusWatcher,
        hud: Hud,
        size: tuple[int, int],
    ) -> None:
        self._settings = settings
        self._capture = capture
        self._detector = detector
        self._ping_reader = ping_reader
        self._sender = sender
        self._focus = focus
        self._hud = hud
        self._size = size
        self._stats = Stats()
        self._stop = threading.Event()
        self._ping_ms = settings.fallback_ping_ms
        self._state = ButtonState.NONE
        self._box: tuple[int, int, int, int] | None = None
        self._awaiting_red = False
        self._awaiting_since = 0.0
        self._green_streak = 0
        self._green_since: float | None = None
        self._last_f = 0.0
        self._focus_checked = 0.0
        self._focus_name = "juego"

    @property
    def stats(self) -> Stats:
        return self._stats

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        threading.Thread(target=self._read_ping, daemon=True).start()
        while not self._stop.is_set():
            self._tick()
        self._sender.close()
        self._capture.close()

    def _read_ping(self) -> None:
        while not self._stop.is_set():
            try:
                ping = self._ping_reader.read()
                if ping is not None:
                    self._ping_ms = ping
                    self._stats.add_ping(ping)
            except GrabError:
                pass
            self._stop.wait(self._settings.ping_interval)

    def _tick(self) -> None:
        started = time.monotonic()
        box = self._settings.button_box
        width, height = self._size
        x0, y0 = int(width * box[0]), int(height * box[1])
        x1, y1 = int(width * box[2]), int(height * box[3])
        try:
            region = self._capture.grab(x0, y0, x1 - x0, y1 - y0)
        except GrabError as exc:
            print(f"captura fallida: {exc}", file=sys.stderr)
            time.sleep(0.2)
            return

        self._stats.captures += 1
        self._state, self._box = self._detector.detect(region, (x0, y0), width, x1 - x0)

        now = time.monotonic()
        if self._state is ButtonState.GREEN:
            self._stats.green_ticks += 1
            self._green_streak += 1
            if self._green_since is None:
                self._green_since = now
        elif self._state is ButtonState.RED:
            self._stats.red_ticks += 1
            self._awaiting_red = False
            self._green_streak = 0
            self._green_since = None
        else:
            self._stats.none_ticks += 1
            self._green_streak = 0
            self._green_since = None

        self._press_q()
        self._press_f(now)

        self._hud.update(self._hud_lines())
        target = self._ping_ms / (1000 * CAPTURE_DIVISOR)
        elapsed = time.monotonic() - started
        if elapsed < target:
            time.sleep(target - elapsed)

    def _press_q(self) -> None:
        """q builds a bunker, it goes out on every capture."""
        if self._settings.focus_check and not self._has_focus():
            return
        self._sender.tap("q")
        self._stats.q_presses += 1

    def _press_f(self, now: float) -> None:
        """f enters the bunker, only while the button offers it."""
        if self._state is not ButtonState.GREEN:
            return
        if self._awaiting_red:
            if now - self._awaiting_since < self._entry_timeout():
                return
            self._awaiting_red = False
        if self._green_streak < self._settings.green_frames:
            return
        if self._green_since is not None:
            settle = self._ping_ms * self._settings.settle_factor / 1000
            if now - self._green_since < settle:
                return
        if now - self._last_f < self._ping_ms / (1000 * CAPTURE_DIVISOR):
            return
        self._sender.tap("f")
        self._stats.f_presses += 1
        self._last_f = now
        self._awaiting_red = True
        self._awaiting_since = now

    def _entry_timeout(self) -> float:
        """How long to wait for the button to turn red before trying again."""
        return max(0.5, 2 * self._ping_ms / 1000)

    def _has_focus(self) -> bool:
        now = time.monotonic()
        if now - self._focus_checked > 0.2:
            self._focus_checked = now
            focused = self._focus.focused_x11_window()
            self._focus_name = focused or "juego"
        return self._focus_name == "juego"

    def _hud_lines(self) -> list[str]:
        stats = self._stats
        elapsed = time.monotonic() - stats.started
        rate = stats.captures / elapsed if elapsed > 0 else 0.0
        pings = stats.pings
        ping_text = (
            f"{pings[-1]} ms (min {min(pings)} max {max(pings)})" if pings else "sin dato"
        )
        box_text = "x={} y={} {}x{}".format(*self._box) if self._box else "sin detectar"
        note = ""
        if self._awaiting_red:
            note = "  [esperando rojo]"
        elif self._state is ButtonState.GREEN and self._green_streak < self._settings.green_frames:
            note = "  [asentando]"
        return [
            "BUNKER WATCH",
            f"boton  : {self._state.value}{note}",
            f"coords : {box_text}",
            f"ping   : {ping_text}",
            f"capturas: {stats.captures}  q: {stats.q_presses}  f: {stats.f_presses}",
            f"rojo: {stats.red_ticks}  verde: {stats.green_ticks}  sin: {stats.none_ticks}",
            f"foco   : {self._focus_name}   fps: {rate:.1f}",
        ]


def print_stats(stats: Stats) -> None:
    elapsed = time.monotonic() - stats.started
    print(
        f"capturas {stats.captures} en {elapsed:.0f}s, q {stats.q_presses}, "
        f"f {stats.f_presses}, rojo {stats.red_ticks}, verde {stats.green_ticks}, "
        f"sin boton {stats.none_ticks}"
    )
    if stats.pings:
        print(
            f"ping min {min(stats.pings)} max {max(stats.pings)} "
            f"media {int(statistics.mean(stats.pings))} ms"
        )


def raise_keyboard_interrupt(*_args) -> None:
    raise KeyboardInterrupt


def acquire_lock():
    """Only one watcher may run, two of them would fight over the keys."""
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    handle = open(LOCK_PATH, "w")
    try:
        import fcntl

        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    handle.write(str(os.getpid()))
    handle.flush()
    return handle


def main() -> int:
    parser = argparse.ArgumentParser(description="Roblox bunker watcher")
    parser.add_argument("--hud-x", type=int, default=16, help="horizontal HUD position")
    parser.add_argument("--hud-y", type=int, default=120, help="vertical HUD position")
    parser.add_argument(
        "--no-focus-check",
        action="store_true",
        help="send keys even when another X11 window owns the focus",
    )
    args = parser.parse_args()

    lock = acquire_lock()
    if lock is None:
        print("ya hay un bunker watch corriendo")
        return 1

    if not ensure_helper():
        return 1

    settings = Settings(hud_pos=(args.hud_x, args.hud_y), focus_check=not args.no_focus_check)
    size = logical_screen_size()
    capture = KWinCapture()
    hud = Hud(settings)
    watcher = Watcher(
        settings,
        capture,
        ButtonDetector(settings),
        PingReader(settings, capture, size),
        KeySender(),
        FocusWatcher(),
        hud,
        size,
    )

    print(f"bunker watch en marcha sobre {size[0]}x{size[1]}, ctrl+c para salir")
    signal.signal(signal.SIGTERM, lambda *_: raise_keyboard_interrupt())
    try:
        threading.Thread(target=watcher.run, daemon=True).start()
        hud.run()
    except KeyboardInterrupt:
        pass
    finally:
        watcher.stop()
        print_stats(watcher.stats)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
