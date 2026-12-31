"""Ventana de Volante PC: dibujo del volante, ajustes, comprobacion y boton del driver.

  pythonw programa.py          uso normal
  python programa.py --sim     volante simulado, para pruebas
"""
import ctypes as C
import struct
import subprocess
import threading
import time
import tkinter as tk
import traceback
import webbrowser
import winreg
from ctypes import wintypes as W
from tkinter import messagebox, ttk

from PIL import Image, ImageDraw, ImageTk

import volante

BG, PANEL, LINE, TEXT, MUTED = "#14161a", "#1d2026", "#343a44", "#eef0f3", "#a3abb6"
YELLOW, GREEN, RED = "#ffc928", "#4cc38a", "#ff6b5e"
FONT = "Segoe UI"
SIZE = 360
LABELS = {"a": "A", "b": "B", "x": "X", "y": "Y", "leva_izq": "Leva izq.", "leva_der": "Leva der.",
          "vista": "Vista", "menu": "Menú", "extra1": "Extra 1", "extra2": "Extra 2", "extra3": "Extra 3",
          "extra4": "Extra 4", "arriba": "↑", "derecha": "→", "abajo": "↓", "izquierda": "←"}


# ------------------------------------------------------------ driver y Windows
HARDWARE = {"joystick": r"Root\VolantePC", "xbox": r"Root\VolantePCMando"}


def subkeys(path):
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
        return [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]


def driver_instance(mode):
    """Identificador en Windows de nuestro dispositivo de ese modo."""
    base = r"SYSTEM\CurrentControlSet\Enum\ROOT"
    for group in ("HIDCLASS", "SYSTEM", "XNACOMPOSITE"):
        try:
            for name in subkeys(rf"{base}\{group}"):
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"{base}\{group}\{name}") as key:
                    try:
                        if HARDWARE[mode] in winreg.QueryValueEx(key, "HardwareID")[0]:
                            return rf"ROOT\{group}\{name}"
                    except OSError:
                        pass  # dispositivo de otro, sin ese dato
        except OSError:
            pass
    return None


def driver_state(mode):
    """'on', 'off', 'missing' o 'error'."""
    instance = driver_instance(mode)
    cfg, node, status, problem = C.WinDLL("cfgmgr32"), W.DWORD(), W.ULONG(), W.ULONG()
    if not instance or cfg.CM_Locate_DevNodeW(C.byref(node), instance, 0):
        return "missing"
    if cfg.CM_Get_DevNode_Status(C.byref(status), C.byref(problem), node, 0):
        return "missing"
    return {0: "on", 22: "off"}.get(problem.value, "error")


class ShellInfo(C.Structure):
    _fields_ = [("size", W.DWORD), ("mask", W.ULONG), ("hwnd", W.HWND), ("verb", W.LPCWSTR), ("file", W.LPCWSTR),
                ("params", W.LPCWSTR), ("dir", W.LPCWSTR), ("show", C.c_int), ("inst", W.HINSTANCE),
                ("idlist", C.c_void_p), ("cls", W.LPCWSTR), ("key", W.HKEY), ("hot", W.DWORD),
                ("icon", W.HANDLE), ("process", W.HANDLE)]


def steam_game():
    """Si Steam dice que hay un juego abierto."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            return winreg.QueryValueEx(key, "RunningAppID")[0] != 0
    except OSError:
        return False


def switch_driver(mode, on):
    """Deja activo solo el dispositivo de ese modo, o ninguno, con un unico permiso.
    Devuelve el codigo de pnputil, o None si se cancela."""
    # El mando no hace falta desactivarlo: desaparece solo cuando app.pause() lo cierra.
    steps = [("enable" if on and mode == "joystick" else "disable", "joystick")]
    if on and mode == "xbox":
        steps.append(("enable", "xbox"))
    steps = [(verb, m) for verb, m in steps if driver_state(m) not in ("missing", "on" if verb == "enable" else "off")]
    if not steps:
        return 0
    line = " & ".join(f'pnputil.exe /{verb}-device "{driver_instance(m)}"' for verb, m in steps)
    shell, kernel = C.WinDLL("shell32", use_last_error=True), C.WinDLL("kernel32")
    info = ShellInfo(size=C.sizeof(ShellInfo), mask=0x40, verb="runas", file="cmd.exe", show=0, params=f'/s /c "{line}"')
    if not shell.ShellExecuteExW(C.byref(info)):
        return None
    code, process = W.DWORD(), W.HANDLE(info.process)
    kernel.WaitForSingleObject(process, 60000)
    kernel.GetExitCodeProcess(process, C.byref(code))
    kernel.CloseHandle(process)
    return code.value


class JoyInfo(C.Structure):
    _fields_ = [(n, W.DWORD) for n in "size flags x y z r u v buttons number pov a b".split()]


def xbox_view():
    """Lo que un juego leeria de nuestro mando de Xbox, o None si Windows no lo ofrece."""
    xinput, caps, state = C.WinDLL("xinput1_4"), C.create_string_buffer(64), C.create_string_buffer(16)
    for i in range(4):
        # 108: XInputGetCapabilitiesEx. 045E:028E como el de Microsoft, con nuestra revision.
        if xinput[108](1, i, 0, caps) == 0 and caps.raw[20:26] == b"\x5e\x04\x8e\x02\x58\x04":
            if xinput.XInputGetState(i, state) == 0:
                _, buttons, lt, rt, x = struct.unpack_from("<IHBBh", state.raw)
                return x / 32767, rt / 255, lt / 255, buttons
    return None


def windows_view():
    """Lo que un juego leeria de nuestro volante, o None si Windows no lo ofrece."""
    mm, caps = C.WinDLL("winmm"), C.create_string_buffer(728)
    for i in range(16):
        if mm.joyGetDevCapsW(i, caps, 728) == 0 and caps.raw[:4] == b"\x09\x12\x01\x00":
            j = JoyInfo(size=C.sizeof(JoyInfo), flags=0xFF)
            if mm.joyGetPosEx(i, C.byref(j)) == 0:
                return j.x / 32767.5 - 1, j.y / 65535, j.z / 65535, j.buttons, j.pov
    return None


def other_program():
    """True si Xbox Wheel Compatibility esta creando su mando de Xbox falso."""
    out = subprocess.run(["sc", "query", "WheelCompatibilityService"], capture_output=True,
                         creationflags=subprocess.CREATE_NO_WINDOW).stdout
    return b"RUNNING" in out


# --------------------------------------------------------------------- dibujo
def draw_wheel():
    """Volante al doble de tamano, para que al girarlo quede suave."""
    n = SIZE * 2
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d, c = ImageDraw.Draw(img), n / 2

    def ring(r, color, width):
        d.ellipse((c - r, c - r, c + r, c + r), outline=color, width=width)

    d.polygon([(c - 290, c - 48), (c + 290, c - 48), (c + 290, c + 30), (c + 90, c + 95),
               (c + 60, c + 300), (c - 60, c + 300), (c - 90, c + 95), (c - 290, c + 30)], fill="#3a404b")
    ring(345, "#0c0d10", 76)
    ring(339, "#2c313a", 64)
    ring(322, "#3b424e", 8)
    for a in (150, -30):  # agarres rojos a las tres menos cuarto
        d.arc((c - 339, c - 339, c + 339, c + 339), a, a + 60, fill="#c4291f", width=64)
    d.arc((c - 345, c - 345, c + 345, c + 345), 266, 274, fill=YELLOW, width=76)
    d.ellipse((c - 105, c - 105, c + 105, c + 105), fill="#22262d", outline="#555e6c", width=6)
    d.ellipse((c - 48, c - 48, c + 48, c + 48), fill=YELLOW)
    for dx, dy, color in ((0, -30, "#f2c230"), (0, 30, "#48b66a"), (-30, 0, "#3f8fe0"), (30, 0, "#e0483d")):
        d.ellipse((c + 185 + dx - 14, c - 8 + dy - 14, c + 185 + dx + 14, c - 8 + dy + 14), fill=color)
    d.rounded_rectangle((c - 222, c - 19, c - 148, c + 3), 6, fill="#14161a")
    d.rounded_rectangle((c - 196, c - 45, c - 174, c + 29), 6, fill="#14161a")
    return img


class Window:
    def __init__(self, app):
        self.app, self.busy, self.view, self.saving = app, False, None, None
        self.todo = []
        self.driver, self.other, self.shown = driver_state(self.mode), False, None
        if self.driver == "off" or self.mode == "xbox" and not app.settings["active"]:
            app.pause()
            self.driver = self.state()
        self.root = root = tk.Tk()
        root.title("Volante PC")
        root.configure(bg=BG)
        self.k = root.winfo_fpixels("1i") / 96
        root.geometry(f"{self.px(1040)}x{self.px(740)}")
        root.minsize(self.px(1000), self.px(720))
        self.styles()
        self.header()
        body = tk.Frame(root, bg=BG)
        body.pack(fill="both", expand=True, padx=self.px(20), pady=(0, self.px(16)))
        right = tk.Frame(body, bg=BG, width=self.px(440))
        right.pack(side="right", fill="y", padx=(self.px(20), 0))
        right.pack_propagate(False)
        left = tk.Frame(body, bg=BG)
        left.pack(side="left", fill="both", expand=True)
        self.live_panel(left)
        self.settings_panel(right)
        threading.Thread(target=self.watch, daemon=True).start()
        self.tick()

    @property
    def mode(self):
        return self.app.settings["mode"]

    def state(self):
        """Estado del modo elegido. El mando tambien esta apagado cuando no estamos conectados a el."""
        state = driver_state(self.mode)
        return "off" if state == "on" and self.mode == "xbox" and self.app.wheel.paused else state

    def px(self, n):
        return round(n * self.k)

    def label(self, parent, text="", size=10, color=TEXT, bold=False, **kw):
        return tk.Label(parent, text=text, fg=color, bg=parent["bg"], font=(FONT, size, "bold" if bold else "normal"), **kw)

    def button(self, parent, text, command, main=False):
        return tk.Button(parent, text=text, command=command, font=(FONT, 10, "bold"), relief="flat", bd=0,
                         bg=YELLOW if main else LINE, fg="#14161a" if main else TEXT, cursor="hand2",
                         activebackground="#ffdb70" if main else "#454d5a", activeforeground="#14161a" if main else TEXT,
                         disabledforeground=MUTED, padx=self.px(14), pady=self.px(7))

    def styles(self):
        s = ttk.Style()
        s.theme_use("clam")
        s.configure("TNotebook", background=BG, borderwidth=0, bordercolor=BG, lightcolor=BG, darkcolor=BG)
        s.configure("TNotebook.Tab", background=BG, foreground=MUTED, font=(FONT, 11), borderwidth=0,
                    lightcolor=BG, bordercolor=BG, padding=(self.px(16), self.px(8)))
        s.map("TNotebook.Tab", background=[("selected", PANEL)], foreground=[("selected", TEXT)],
              lightcolor=[("selected", PANEL)], bordercolor=[("selected", PANEL)])
        s.configure("Horizontal.TScale", background=YELLOW, troughcolor=LINE, borderwidth=0,
                    lightcolor=YELLOW, darkcolor=YELLOW, bordercolor=PANEL)
        s.map("Horizontal.TScale", background=[("active", "#ffdb70")])
        s.configure("TCombobox", fieldbackground=LINE, background=LINE, foreground=TEXT, arrowcolor=TEXT,
                    bordercolor=LINE, lightcolor=LINE, darkcolor=LINE)
        s.map("TCombobox", fieldbackground=[("readonly", LINE)], foreground=[("readonly", TEXT)],
              selectbackground=[("readonly", LINE)], selectforeground=[("readonly", TEXT)])
        for key, value in (("background", PANEL), ("foreground", TEXT), ("selectBackground", YELLOW), ("selectForeground", BG)):
            self.root.option_add(f"*TCombobox*Listbox.{key}", value)

    # ---------------------------------------------------------------- cabecera
    def header(self):
        bar = tk.Frame(self.root, bg=PANEL)
        bar.pack(fill="x", pady=(0, self.px(16)))
        self.toggle = self.button(bar, "", self.on_toggle, main=True)
        self.toggle.pack(side="right", padx=self.px(20), pady=self.px(14))
        box = tk.Frame(bar, bg=PANEL)
        box.pack(side="left", padx=self.px(20), pady=self.px(10))
        self.driver_text = self.label(box, size=13, bold=True, anchor="w")
        self.driver_text.pack(anchor="w")
        self.wheel_text = self.label(box, color=MUTED, anchor="w")
        self.wheel_text.pack(anchor="w")

    def on_toggle(self):
        self.switch(self.mode, self.driver != "on")

    def on_mode(self, mode):
        if mode != self.mode and not self.busy:
            self.switch(mode, True)

    def switch(self, mode, on):
        before, self.busy = self.driver, True
        self.toggle.configure(state="disabled", text="Espera…")

        def work():
            before_joystick = driver_state("joystick")
            self.app.pause()
            time.sleep(0.4)  # deja terminar la ultima lectura de watch()
            code = switch_driver(mode, on)
            time.sleep(0.8)
            state = {m: driver_state(m) for m in HARDWARE}
            if on:  # nunca los dos a la vez: el juego recibiria el giro por duplicado
                done = state[mode] == "on" and (mode == "joystick" or state["joystick"] != "on")
            else:
                done = state["joystick"] != "on"
            if done:
                self.app.configure({"mode": mode, "active": on})
                self.app.save_settings()
                self.todo.append(self.load)
                # Bus Simulator no recupera solo un volante que se ha desconectado: hay que volver a elegirlo.
                if on and mode == "joystick" and before_joystick != "on" and steam_game():
                    self.todo.append(lambda: messagebox.showinfo("Volante PC", "Tienes un juego abierto y el volante se acaba "
                                    "de volver a conectar.\n\nSi el juego no responde, ciérralo del todo y ábrelo otra vez."))
            if on if done else before == "on":
                self.app.wheel.resume()
                C.WinDLL("winmm").joyConfigChanged(0)
                self.app.refresh()
            self.driver, self.view, self.busy = self.state(), None, False
            if code is not None and not done:
                self.todo.append(lambda: messagebox.showwarning("Volante PC", "Windows no ha podido cambiar el driver "
                                f"(código {code}). Cierra Steam y los juegos y prueba otra vez."))
        threading.Thread(target=work, daemon=True).start()

    def watch(self):
        """Consulta a Windows aparte, para no frenar el dibujo."""
        turn = 0
        while True:
            if not self.busy:
                try:
                    if turn % 40 == 0:
                        self.other = other_program()
                    if turn % 20 == 0:
                        state = self.state()
                        if not self.busy:
                            self.driver = state
                    mode = self.mode
                    view = (xbox_view if mode == "xbox" else windows_view)() if self.driver == "on" else None
                    self.view = view and (mode, *view)
                except OSError:
                    self.view = None
                turn += 1
            time.sleep(0.05)

    # ------------------------------------------------------------------ en vivo
    def live_panel(self, parent):
        self.source = draw_wheel()
        top = tk.Frame(parent, bg=BG)
        top.pack()
        self.gauges = {}
        self.gauge(top, "brake", "Freno").pack(side="left", padx=self.px(10))
        self.canvas = tk.Label(top, bg=BG, bd=0)
        self.canvas.pack(side="left")
        self.gauge(top, "gas", "Gas").pack(side="left", padx=self.px(10))
        self.degrees = self.label(parent, "0°", 34, bold=True)
        self.degrees.pack()
        self.side = self.label(parent, "Centro", 11, MUTED)
        self.side.pack()
        chips = tk.Frame(parent, bg=BG)
        chips.pack(pady=self.px(10))
        self.chips = {}
        for i, name in enumerate(("leva_izq", "a", "b", "x", "y", "leva_der", "vista", "arriba", "izquierda", "derecha", "abajo", "menu")):
            chip = tk.Label(chips, text=LABELS[name], font=(FONT, 10), width=8, bg=PANEL, fg=MUTED, pady=self.px(4))
            chip.grid(row=i // 6, column=i % 6, padx=self.px(3), pady=self.px(3))
            self.chips[name] = chip
        box = tk.Frame(parent, bg=PANEL)
        box.pack(fill="x", side="bottom")
        self.label(box, "Lo que recibe el juego", 11, bold=True).pack(anchor="w", padx=self.px(16), pady=(self.px(10), 0))
        self.game = self.label(box, size=11, justify="left", anchor="w", wraplength=self.px(500))
        self.game.pack(anchor="w", padx=self.px(16), pady=(self.px(2), self.px(10)))

    def gauge(self, parent, name, title):
        box = tk.Frame(parent, bg=BG)
        value = self.label(box, "0 %", 11, bold=True, width=6)
        value.pack()
        w, h = self.px(34), self.px(220)
        bar = tk.Canvas(box, width=w, height=h, bg=PANEL, highlightthickness=0)
        bar.pack(pady=self.px(6))
        fill = bar.create_rectangle(0, h, w, h, fill=GREEN if name == "gas" else RED, width=0)
        self.label(box, title, 10, MUTED).pack()
        self.gauges[name] = (bar, fill, value, w, h)
        return box

    def tick(self):
        while self.todo:  # lo que piden los otros hilos: solo este puede tocar la ventana
            self.todo.pop(0)()
        app = self.app
        with app.lock:
            report, ready = app.report, app.ready
            raw = volante.decode(report, app.mapping) if report and ready else None
            out = app.output() if raw else None
            total = app.settings["degrees"]
        connected = app.reader.connected
        steer = raw["steer"] if raw and connected else 0
        angle = steer * total / 2
        if self.shown is None or abs(angle - self.shown) > 0.15:
            self.shown = angle
            side = self.px(SIZE)
            img = self.source.rotate(-angle, Image.BICUBIC).resize((side, side), Image.BOX if self.k == 1 else Image.BILINEAR)
            self.photo = ImageTk.PhotoImage(img)
            self.canvas.configure(image=self.photo)
        shown = round(abs(angle))
        self.degrees.configure(text=f"{shown}°")
        self.side.configure(text="Centro" if not shown else "Hacia la derecha" if angle > 0 else "Hacia la izquierda")
        for name, (bar, fill, value, w, h) in self.gauges.items():
            v = out[name] if out and connected else 0
            bar.coords(fill, 0, h * (1 - v), w, h)
            value.configure(text=f"{round(v * 100)} %")
        for name, chip in self.chips.items():
            on = bool(raw and name in raw["pressed"])
            chip.configure(bg=YELLOW if on else PANEL, fg=BG if on else MUTED)
        self.texts(connected, ready)
        self.root.after(15, self.tick)

    def texts(self, connected, ready):
        state, view = self.driver, self.view
        title, color = {"on": ("Driver activado", GREEN), "off": ("Driver desactivado", RED),
                        "missing": ("El driver no está instalado", RED),
                        "error": ("El driver tiene un problema en Windows", RED)}[state]
        self.driver_text.configure(text=title, fg=color)
        if not self.busy:
            self.toggle.configure(text="Desactivar driver" if state == "on" else "Activar driver",
                                  state="disabled" if state == "missing" else "normal")
        text = "Volante conectado" if connected else self.app.reader.error or "No encuentro el volante: revisa el cable USB"
        if connected and not ready:
            text = "Volante conectado. Falta enseñarle los controles: pulsa «Aprender controles»"
        if self.other:
            text += "  ·  Xbox Wheel Compatibility también está activo"
        self.wheel_text.configure(text=text)
        if state != "on":
            game = "Nada: con el driver desactivado, los juegos no ven el volante."
        elif not view:
            game = "Windows todavía no ofrece el volante."
        elif view[0] == "xbox":
            _, x, gas, brake, buttons = view
            pressed = ", ".join([n for n, bit in volante.XBOX.items() if buttons & bit]
                                + [LABELS[n] for n, bit in volante.XBOX_PAD.items() if buttons & bit]) or "ninguno"
            game = (f"Mando de Xbox:  stick izquierdo {x * 100:+.0f} %     RT {gas * 100:.0f} %     LT {brake * 100:.0f} %\n"
                    f"Botones: {pressed}")
        else:
            _, x, gas, brake, buttons, pov = view
            pressed = ", ".join(str(i + 1) for i in range(16) if buttons >> i & 1) or "ninguno"
            game = (f"Giro {x * 100:+.0f} %     Gas {gas * 100:.0f} %     Freno {brake * 100:.0f} %\n"
                    f"Botones: {pressed}     Cruceta: {'suelta' if pov == 65535 else f'{pov // 100}°'}")
        self.game.configure(text=game)

    # ------------------------------------------------------------------ ajustes
    def settings_panel(self, parent):
        self.controls = []
        foot = tk.Frame(parent, bg=BG)
        foot.pack(side="bottom", fill="x", pady=(self.px(12), 0))
        self.button(foot, "Aprender controles", lambda: webbrowser.open(f"http://127.0.0.1:{volante.PORT}")).pack(side="left")
        self.button(foot, "Restaurar ajustes", self.reset).pack(side="right")
        self.label(parent, "Los juegos lo ven como", color=MUTED).pack(anchor="w")
        row = tk.Frame(parent, bg=BG)
        row.pack(fill="x", pady=(self.px(4), self.px(10)))
        self.modes = {}
        for mode, title in (("xbox", "Mando de Xbox"), ("joystick", "Volante genérico")):
            self.modes[mode] = self.button(row, title, lambda mode=mode: self.on_mode(mode))
            self.modes[mode].pack(side="left", fill="x", expand=True)
        tabs = ttk.Notebook(parent)
        tabs.pack(fill="both", expand=True)
        pages = []
        for name in ("Volante", "Pedales", "Botones"):
            page = tk.Frame(tabs, bg=PANEL, padx=self.px(18), pady=self.px(12))
            tabs.add(page, text=name)
            pages.append(page)
        self.tabs = tabs
        page = pages[0]
        self.slider(page, "range", "Grados para girar a tope", 60, 240, "°", "Menos grados: el coche gira más con menos volante.")
        self.slider(page, "deadzone", "Zona muerta del centro", 0, 20, " %", "Súbela si el coche se va solo estando suelto.")
        self.slider(page, "curve", "Suavidad en el centro", 0, 100, " %", "Más suave: movimientos pequeños más finos.")
        self.slider(page, "degrees", "Grados reales del volante", 180, 360, "°", "De tope a tope. Solo para que el dibujo coincida.")
        self.check(page, "invert", "Invertir izquierda y derecha")
        row = tk.Frame(page, bg=PANEL)
        row.pack(fill="x", pady=(self.px(12), 0))
        self.button(row, "Poner aquí el centro", self.on_center).pack(side="left")
        self.center_text = self.label(row, color=MUTED, wraplength=self.px(200), justify="left")
        self.center_text.pack(side="left", padx=self.px(10))
        page = pages[1]
        for name, title in (("gas", "Acelerador"), ("brake", "Freno")):
            self.label(page, title, 12, YELLOW, bold=True).pack(anchor="w", pady=(self.px(4), 0))
            self.slider(page, name + "_start", "Empieza a contar en", 0, 45, " %")
            self.slider(page, name + "_end", "Llega a tope en", 50, 100, " %")
            self.slider(page, name + "_curve", "Suavidad al principio", 0, 100, " %")
        self.check(page, "swap", "Cambiar acelerador por freno")
        page = pages[2]
        self.label(page, "Botón que recibe el juego", color=MUTED).grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, self.px(8)))
        self.combos = {}
        for i, name in enumerate(volante.BUTTONS):
            col = 2 * (i % 2)
            self.label(page, LABELS[name], 11, anchor="w", width=9).grid(row=1 + i // 2, column=col, sticky="w", pady=self.px(6))
            combo = ttk.Combobox(page, width=6, state="readonly", font=(FONT, 10))
            combo.grid(row=1 + i // 2, column=col + 1, padx=(0, self.px(18)))
            combo.bind("<<ComboboxSelected>>", self.on_combo)
            self.combos[name] = combo
        self.skip_page = tk.Frame(page, bg=PANEL)
        self.skip_page.grid(row=9, column=0, columnspan=4, sticky="ew", pady=(self.px(16), 0))
        self.slider(self.skip_page, "skip", "Saltar la zona muerta del juego", 0, 30, " %",
                    "Solo como mando de Xbox: súbelo si al girar poco el coche no responde.")
        self.load()

    def slider(self, parent, key, title, low, high, unit, note=""):
        row = tk.Frame(parent, bg=PANEL)
        row.pack(fill="x", pady=(self.px(6), 0))
        self.label(row, title, 11).pack(side="left")
        value = self.label(row, size=11, bold=True)
        value.pack(side="right")

        def moved(v):
            v = round(float(v))
            value.configure(text=f"{v}{unit}")
            if self.app.settings[key] != v:
                self.change({key: v})
        scale = ttk.Scale(parent, from_=low, to=high, command=moved)
        scale.pack(fill="x", pady=(self.px(3), 0))
        for event, step in (("<Left>", -1), ("<Right>", 1)):
            scale.bind(event, lambda e, step=step: (scale.set(round(scale.get()) + step), "break")[1])
        if note:
            self.label(parent, note, 9, MUTED).pack(anchor="w")
        self.controls.append(lambda: scale.set(self.app.settings[key]))

    def check(self, parent, key, title):
        var = tk.BooleanVar()
        tk.Checkbutton(parent, text=title, variable=var, command=lambda: self.change({key: var.get()}), bg=PANEL, fg=TEXT,
                       selectcolor=LINE, activebackground=PANEL, activeforeground=TEXT, font=(FONT, 11), bd=0,
                       highlightthickness=0).pack(anchor="w", pady=(self.px(10), 0))
        self.controls.append(lambda: var.set(self.app.settings[key]))

    def load(self):
        for control in self.controls:
            control()
        key, values = ("xbox", list(volante.XBOX)) if self.mode == "xbox" else ("buttons", list(range(1, 17)))
        for name, combo in self.combos.items():
            combo.configure(values=values)
            combo.set(self.app.settings[key][name])
        for mode, button in self.modes.items():
            chosen = mode == self.mode
            button.configure(bg=YELLOW if chosen else LINE, fg="#14161a" if chosen else TEXT,
                             activebackground="#ffdb70" if chosen else "#454d5a", activeforeground="#14161a" if chosen else TEXT)

    def change(self, values):
        self.app.configure(values)
        if self.saving:
            self.root.after_cancel(self.saving)
        self.saving = self.root.after(400, self.save)

    def save(self):
        self.saving = None
        self.app.save_settings()

    def on_combo(self, _):
        if self.mode == "xbox":
            self.change({"xbox": {n: c.get() for n, c in self.combos.items()}})
        else:
            self.change({"buttons": {n: int(c.get()) for n, c in self.combos.items()}})

    def on_center(self):
        ok = self.app.center()
        self.center_text.configure(text="Centro guardado." if ok else "Suelta el volante y prueba otra vez.")

    def reset(self):
        self.change({k: dict(v) if isinstance(v, dict) else v for k, v in volante.DEFAULTS.items() if k not in ("mode", "active")})
        self.load()

    def run(self):
        self.root.mainloop()
        if self.saving:
            self.app.save_settings()


def main():
    C.WinDLL("user32").SetProcessDPIAware()
    app = volante.start()
    if app:
        Window(app).run()
    else:
        tk.Tk().withdraw()
        messagebox.showinfo("Volante PC", "Volante PC ya está abierto. Cierra la otra ventana primero.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        C.WinDLL("user32").MessageBoxW(None, traceback.format_exc(), "Volante PC: error", 0x10)
