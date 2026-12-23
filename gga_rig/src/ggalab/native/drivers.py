"""OS drivers for native games: launch, find the window, capture frames, inject input.

  X11Driver      Linux. Starts a private Xvfb per game when `Xvfb` is installed (headless,
                 isolated, recommended: `sudo apt install xvfb`), else uses $DISPLAY (a desktop,
                 or WSLg on Windows 11). Capture and input via python-xlib (XGetImage + XTEST).
  WindowsDriver  Windows. Uses the real desktop: the game window is brought to the front and
                 receives synthetic input (SendInput), so don't use the PC while it runs.
                 Capture via mss. Less tested than X11.

Coordinates are always game-window client pixels, like the official harness's viewport.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from PIL import Image


class Driver:
    def __init__(self, cmd: list[str], cwd: Path, viewport: tuple[int, int],
                 on_stdout: Callable[[str], None], log_path: Path):
        self.cmd, self.cwd, self.viewport = cmd, cwd, viewport
        self.on_stdout, self.log_path = on_stdout, log_path
        self.proc: Optional[subprocess.Popen] = None
        self.size = viewport
        self.io_lock = threading.RLock()   # capture and input share one connection

    # lifecycle ------------------------------------------------------------
    def _spawn(self, env: dict[str, str]) -> None:
        self._log = open(self.log_path, "ab")
        self.proc = subprocess.Popen(self.cmd, cwd=self.cwd, env=env, stdout=subprocess.PIPE,
                                     stderr=self._log, stdin=subprocess.DEVNULL)
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        for raw in iter(self.proc.stdout.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip()
            self._log.write(raw); self._log.flush()
            try:
                self.on_stdout(line)
            except Exception:
                pass

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def pids(self) -> set[int]:
        """The game process and its descendants (a launcher script's child is the game)."""
        if not self.proc:
            return set()
        out, todo = set(), [self.proc.pid]
        while todo:
            pid = todo.pop()
            out.add(pid)
            try:
                for task in Path(f"/proc/{pid}/task").iterdir():
                    kids = (task / "children").read_text().split()
                    todo += [int(k) for k in kids if int(k) not in out]
            except OSError:
                pass
        return out

    def start(self) -> None: ...
    def capture(self) -> Image.Image: ...
    def key(self, name: str, down: bool) -> None: ...
    def button(self, name: str, down: bool) -> None: ...
    def move(self, x: int, y: int) -> None: ...
    def wheel(self, dx: int, dy: int) -> None: ...

    def close(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def make_driver(*args, **kwargs) -> Driver:
    return (WindowsDriver if sys.platform == "win32" else X11Driver)(*args, **kwargs)


# =========================================================================== X11

X11_KEYS = {
    "ArrowUp": "Up", "ArrowDown": "Down", "ArrowLeft": "Left", "ArrowRight": "Right",
    "Space": "space", "Enter": "Return", "Escape": "Escape", "Tab": "Tab", "Backspace": "BackSpace",
    "Delete": "Delete", "Insert": "Insert", "Home": "Home", "End": "End", "PageUp": "Prior",
    "PageDown": "Next", "Shift": "Shift_L", "ShiftLeft": "Shift_L", "ShiftRight": "Shift_R",
    "Control": "Control_L", "ControlLeft": "Control_L", "ControlRight": "Control_R",
    "Alt": "Alt_L", "AltLeft": "Alt_L", "AltRight": "Alt_R", "Meta": "Super_L", "CapsLock": "Caps_Lock",
    "NumpadEnter": "KP_Enter", "NumpadAdd": "KP_Add", "NumpadSubtract": "KP_Subtract",
    "NumpadMultiply": "KP_Multiply", "NumpadDivide": "KP_Divide", "NumpadDecimal": "KP_Decimal",
    **{f"F{i}": f"F{i}" for i in range(1, 25)}, **{f"Numpad{i}": f"KP_{i}" for i in range(10)},
    "Minus": "minus", "Equal": "equal", "BracketLeft": "bracketleft", "BracketRight": "bracketright",
    "Backslash": "backslash", "Semicolon": "semicolon", "Quote": "apostrophe", "Comma": "comma",
    "Period": "period", "Slash": "slash", "Backquote": "grave",
}
PUNCT = {"-": "minus", "=": "equal", "[": "bracketleft", "]": "bracketright", "\\": "backslash",
         ";": "semicolon", "'": "apostrophe", ",": "comma", ".": "period", "/": "slash", "`": "grave",
         " ": "space"}
SHIFTED = dict(zip('!@#$%^&*()_+{}|:"<>?~', "1234567890-=[]\\;',./`"))
BUTTONS_X = {"left": 1, "middle": 2, "right": 3}


class X11Driver(Driver):
    def start(self) -> None:
        from Xlib import display as xdisplay
        env = dict(os.environ)
        self._xvfb = None
        use_xvfb = shutil.which("Xvfb") and os.environ.get("GGA_NATIVE_DISPLAY", "xvfb") == "xvfb"
        if use_xvfb:
            num = self._free_display()
            w, h = self.viewport
            self._xvfb = subprocess.Popen(["Xvfb", f":{num}", "-screen", "0", f"{w}x{h}x24", "-nolisten", "tcp"],
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            env["DISPLAY"] = f":{num}"
            for _ in range(100):
                if Path(f"/tmp/.X11-unix/X{num}").exists():
                    break
                time.sleep(0.05)
        elif not env.get("DISPLAY"):
            raise RuntimeError("no Xvfb and no $DISPLAY: install xvfb (sudo apt install xvfb)")
        self.display_name = env["DISPLAY"]
        self.d = xdisplay.Display(self.display_name)
        self.root = self.d.screen().root
        before = {w.id for w, _ in self._windows()}
        self._spawn(env)
        self.win = self._find_window(before)
        self._fit()

    @staticmethod
    def _free_display() -> int:
        for n in range(90, 200):
            if not Path(f"/tmp/.X11-unix/X{n}").exists() and not Path(f"/tmp/.X{n}-lock").exists():
                return n
        raise RuntimeError("no free X display number")

    def _windows(self):
        """Viewable windows larger than 50x50 as (window, depth)."""
        from Xlib import X
        out, todo = [], [(self.root, 0)]
        while todo:
            w, depth = todo.pop()
            try:
                kids = w.query_tree().children
            except Exception:
                continue
            for k in kids:
                try:
                    a = k.get_attributes()
                    g = k.get_geometry()
                except Exception:
                    continue
                if a.map_state == X.IsViewable and g.width > 50 and g.height > 50:
                    out.append((k, depth + 1))
                todo.append((k, depth + 1))
        return out

    def _pid_of(self, w) -> Optional[int]:
        atom = self.d.intern_atom("_NET_WM_PID")
        try:
            prop = w.get_full_property(atom, 0)
            return int(prop.value[0]) if prop else None
        except Exception:
            return None

    def _is_client(self, w) -> bool:
        """An application's top-level window (has a title, class or WM_STATE), not a WM frame."""
        try:
            return bool(w.get_wm_name() or w.get_wm_class()
                        or w.get_full_property(self.d.intern_atom("WM_STATE"), 0))
        except Exception:
            return False

    def _find_window(self, before: set[int], timeout: float = 90.0):
        t0 = time.time()
        while time.time() - t0 < timeout:
            if not self.alive():
                raise RuntimeError(f"game exited during startup (code {self.proc.returncode}); see {self.log_path}")
            wins = self._windows()
            pids = self.pids()
            mine = [(w, dp) for w, dp in wins if self._pid_of(w) in pids]
            new = [(w, dp) for w, dp in wins if w.id not in before and self._is_client(w)]
            pick = mine or new
            if pick:
                area = lambda wd: wd[0].get_geometry().width * wd[0].get_geometry().height
                best = max(area(wd) for wd in pick)
                return min((wd for wd in pick if area(wd) == best), key=lambda wd: wd[1])[0]
            time.sleep(0.25)
        raise RuntimeError("game window not found")

    def _fit(self) -> None:
        from Xlib import X
        w, h = self.viewport
        try:
            self.win.configure(width=w, height=h)
            if self._xvfb is not None:
                self.win.configure(x=0, y=0)
            self.win.set_input_focus(X.RevertToParent, X.CurrentTime)
            self.win.configure(stack_mode=X.Above)
            self.d.sync()
        except Exception:
            pass
        time.sleep(0.5)
        g = self.win.get_geometry()
        self.size = (g.width, g.height)

    def _origin(self) -> tuple[int, int]:
        c = self.win.translate_coords(self.root, 0, 0)
        return -c.x, -c.y

    def capture(self) -> Image.Image:
        from Xlib import X
        g = self.win.get_geometry()
        self.size = (g.width, g.height)
        raw = self.win.get_image(0, 0, g.width, g.height, X.ZPixmap, 0xFFFFFFFF)
        return Image.frombytes("RGB", (g.width, g.height), raw.data, "raw", "BGRX")

    def _keycode(self, name: str) -> tuple[int, bool]:
        from Xlib import XK
        shift = False
        if len(name) == 1:
            if name in SHIFTED:
                name, shift = SHIFTED[name], True
            sym_name = PUNCT.get(name, name.lower())
        else:
            sym_name = X11_KEYS.get(name, name)
        sym = XK.string_to_keysym(sym_name)
        code = self.d.keysym_to_keycode(sym)
        if not code:
            raise ValueError(f"no keycode for key {name!r}")
        return code, shift

    def key(self, name: str, down: bool) -> None:
        from Xlib import X
        from Xlib.ext import xtest
        code, shift = self._keycode(name)
        if shift and down:
            xtest.fake_input(self.d, X.KeyPress, self._keycode("Shift")[0])
        xtest.fake_input(self.d, X.KeyPress if down else X.KeyRelease, code)
        if shift and not down:
            xtest.fake_input(self.d, X.KeyRelease, self._keycode("Shift")[0])
        self.d.sync()

    def button(self, name: str, down: bool) -> None:
        from Xlib import X
        from Xlib.ext import xtest
        xtest.fake_input(self.d, X.ButtonPress if down else X.ButtonRelease, BUTTONS_X[name])
        self.d.sync()

    def move(self, x: int, y: int) -> None:
        from Xlib import X
        from Xlib.ext import xtest
        ox, oy = self._origin()
        xtest.fake_input(self.d, X.MotionNotify, x=ox + x, y=oy + y)
        self.d.sync()

    def wheel(self, dx: int, dy: int) -> None:
        from Xlib import X
        from Xlib.ext import xtest
        for delta, neg, pos in ((dy, 4, 5), (dx, 6, 7)):
            for _ in range(min(30, round(abs(delta) / 100) or (1 if delta else 0))):
                b = pos if delta > 0 else neg
                xtest.fake_input(self.d, X.ButtonPress, b); xtest.fake_input(self.d, X.ButtonRelease, b)
        self.d.sync()

    def close(self) -> None:
        super().close()
        try:
            self.d.close()
        except Exception:
            pass
        if self._xvfb is not None:
            self._xvfb.terminate()


# =========================================================================== Windows

class WindowsDriver(Driver):
    VK = {"ArrowUp": 0x26, "ArrowDown": 0x28, "ArrowLeft": 0x25, "ArrowRight": 0x27, "Space": 0x20,
          "Enter": 0x0D, "Escape": 0x1B, "Tab": 0x09, "Backspace": 0x08, "Delete": 0x2E, "Insert": 0x2D,
          "Home": 0x24, "End": 0x23, "PageUp": 0x21, "PageDown": 0x22, "Shift": 0x10, "ShiftLeft": 0xA0,
          "ShiftRight": 0xA1, "Control": 0x11, "ControlLeft": 0xA2, "ControlRight": 0xA3, "Alt": 0x12,
          "AltLeft": 0xA4, "AltRight": 0xA5, "Meta": 0x5B, "CapsLock": 0x14,
          **{f"F{i}": 0x6F + i for i in range(1, 25)}, **{f"Numpad{i}": 0x60 + i for i in range(10)},
          "Minus": 0xBD, "Equal": 0xBB, "BracketLeft": 0xDB, "BracketRight": 0xDD, "Backslash": 0xDC,
          "Semicolon": 0xBA, "Quote": 0xDE, "Comma": 0xBC, "Period": 0xBE, "Slash": 0xBF, "Backquote": 0xC0}
    PUNCT_VK = {"-": 0xBD, "=": 0xBB, "[": 0xDB, "]": 0xDD, "\\": 0xDC, ";": 0xBA, "'": 0xDE,
                ",": 0xBC, ".": 0xBE, "/": 0xBF, "`": 0xC0, " ": 0x20}
    EXTENDED = {0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x24, 0x23, 0x21, 0x22, 0xA3, 0xA5}

    def start(self) -> None:
        import ctypes
        self.u32 = ctypes.windll.user32
        self.u32.SetProcessDPIAware()
        before = set(self._hwnds())
        self._spawn(dict(os.environ))
        t0 = time.time()
        self.hwnd = None
        while time.time() - t0 < 90 and not self.hwnd:
            if not self.alive():
                raise RuntimeError(f"game exited during startup; see {self.log_path}")
            mine = [h for h, pid in self._hwnds().items() if pid in {self.proc.pid}]
            new = [h for h in self._hwnds() if h not in before]
            pick = mine or (new if len(new) == 1 else [])
            self.hwnd = pick[0] if pick else None
            time.sleep(0.25)
        if not self.hwnd:
            raise RuntimeError("game window not found")
        self.u32.SetForegroundWindow(self.hwnd)
        time.sleep(0.5)
        self.size = self._client_rect()[2:]
        import mss
        self._mss = mss.mss()

    def _hwnds(self) -> dict[int, int]:
        import ctypes
        from ctypes import wintypes
        out = {}

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(hwnd, _):
            if self.u32.IsWindowVisible(hwnd):
                pid = wintypes.DWORD()
                self.u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                r = wintypes.RECT()
                self.u32.GetClientRect(hwnd, ctypes.byref(r))
                if r.right > 50 and r.bottom > 50:
                    out[hwnd] = pid.value
            return True
        self.u32.EnumWindows(cb, 0)
        return out

    def _client_rect(self) -> tuple[int, int, int, int]:
        import ctypes
        from ctypes import wintypes
        r, pt = wintypes.RECT(), wintypes.POINT(0, 0)
        self.u32.GetClientRect(self.hwnd, ctypes.byref(r))
        self.u32.ClientToScreen(self.hwnd, ctypes.byref(pt))
        return pt.x, pt.y, r.right, r.bottom

    def capture(self) -> Image.Image:
        x, y, w, h = self._client_rect()
        self.size = (w, h)
        shot = self._mss.grab({"left": x, "top": y, "width": w, "height": h})
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")

    def _send(self, inputs) -> None:
        import ctypes
        n = len(inputs)
        arr = (type(inputs[0]) * n)(*inputs)
        self.u32.SendInput(n, arr, ctypes.sizeof(type(inputs[0])))

    def _input_types(self):
        import ctypes
        from ctypes import wintypes
        if hasattr(self, "_INPUT"):
            return self._INPUT
        ULONG_PTR = ctypes.POINTER(ctypes.c_ulong)

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

        class _U(ctypes.Union):
            _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("u", _U)]
        self._INPUT = (INPUT, MOUSEINPUT, KEYBDINPUT)
        return self._INPUT

    def _vk(self, name: str) -> tuple[int, bool]:
        if len(name) == 1:
            if name in SHIFTED:
                return self._vk(SHIFTED[name])[0], True
            if name.isalnum():
                return ord(name.upper()), False
            return self.PUNCT_VK[name], False
        return self.VK[name], False

    def key(self, name: str, down: bool) -> None:
        INPUT, _, KEYBDINPUT = self._input_types()
        vk, shift = self._vk(name)
        scan = self.u32.MapVirtualKeyW(vk, 0)

        def ki(v, s, up):
            flags = 0x0008 | (0x0002 if up else 0) | (0x0001 if v in self.EXTENDED else 0)  # SCANCODE
            i = INPUT(type=1); i.u.ki = KEYBDINPUT(v, s, flags, 0, None); return i
        seq = []
        if shift and down:
            seq.append(ki(0x10, self.u32.MapVirtualKeyW(0x10, 0), False))
        seq.append(ki(vk, scan, not down))
        if shift and not down:
            seq.append(ki(0x10, self.u32.MapVirtualKeyW(0x10, 0), True))
        self._send(seq)

    def _mouse(self, flags: int, data: int = 0) -> None:
        INPUT, MOUSEINPUT, _ = self._input_types()
        i = INPUT(type=0); i.u.mi = MOUSEINPUT(0, 0, data & 0xFFFFFFFF, flags, 0, None)
        self._send([i])

    def button(self, name: str, down: bool) -> None:
        flags = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}[name]
        self._mouse(flags[0] if down else flags[1])

    def move(self, x: int, y: int) -> None:
        cx, cy, _, _ = self._client_rect()
        self.u32.SetCursorPos(cx + x, cy + y)

    def wheel(self, dx: int, dy: int) -> None:
        if dy:
            self._mouse(0x0800, -int(dy * 120 / 100))
        if dx:
            self._mouse(0x01000, int(dx * 120 / 100))
