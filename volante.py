"""Volante Xbox -> volante de PC.

Lee el volante con nuestro servicio lector, aprende sus controles con un
asistente web y los envia a nuestro driver de volante virtual.

  python volante.py          uso normal
  python volante.py --sim    volante simulado, para pruebas
"""
import ctypes as C
import json
import os
import random
import shutil
import socket
import struct
import sys
import threading
import time
import webbrowser
from ctypes import wintypes as W
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
DATA = Path(getattr(sys, "_MEIPASS", HERE))  # en el .exe la web va dentro
# Carpeta comun: la version de Python y el .exe comparten la configuracion.
STORE = Path(os.environ["APPDATA"]) / "Volante PC"
SIM = "--sim" in sys.argv
CONFIG = STORE / ("mapa-sim.json" if SIM else "mapa.json")
SETTINGS = STORE / ("ajustes-sim.json" if SIM else "ajustes.json")
PORT = 8459 if SIM else 8458
READER_PORT = 8460
DPAD = ("arriba", "derecha", "abajo", "izquierda")


# ------------------------------------------------------------- configuracion
def import_old():
    """Las primeras versiones guardaban junto al programa: se copia una vez, sin borrar lo antiguo."""
    for path in (CONFIG, SETTINGS):
        old = HERE / path.name
        if not SIM and not path.exists() and old.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(old, path)


def load(path):
    """Lo guardado, o None si no hay nada o esta estropeado."""
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None


def store(path, data):
    """Escribe aparte y cambia el archivo de golpe: un corte no deja la configuracion a medias."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2), "utf-8")
    os.replace(temp, path)


# ------------------------------------------------------------------- lectura
# Informe: giro, acelerador, freno y embrague (u16) y botones (u32).
AXES = (0, 2, 4, 6)
BUTTON_BYTES = range(8, 12)
NOISE = 1600  # temblor de los sensores en reposo, sobre 65535


class ServiceReader:
    """Recibe el estado del volante que manda nuestro servicio (lector/)."""

    def __init__(self, on_report):
        self.on_report = on_report
        self.connected, self.error = False, ""

    def run(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", READER_PORT))
        sock.settimeout(1.5)
        while True:
            try:
                data = sock.recv(64)
            except socket.timeout:
                self.connected, self.error = False, "el servicio lector no responde"
                continue
            if len(data) != 17 or data[:4] != b"VPC1":
                continue
            self.connected, self.error = bool(data[4]), ""
            # Tambien sin cambios: un juego recien abierto cree que los pedales
            # estan a medias hasta que le llega un informe.
            if self.connected:
                self.on_report(data[5:])


class SimReader:
    """Volante falso, con temblor como el real, controlado por POST /api/sim."""
    connected, error = True, ""

    def __init__(self, on_report):
        self.on_report = on_report
        self.state = {"steer": 32768, "gas": 0, "brake": 0, "clutch": 0, "buttons": 0}

    def run(self):
        while True:
            self.push({})
            time.sleep(0.01)

    def push(self, change):
        self.state.update(change)
        *axes, buttons = self.state.values()
        axes = [max(0, min(65535, int(v) + random.randint(-500, 500))) for v in axes]
        self.on_report(struct.pack("<4HI", *axes, int(buttons)))


# ---------------------------------------------------------------- aprendizaje
def field(report, spec):
    return int.from_bytes(report[spec["at"]:spec["at"] + 2], "little")


def learn_axis(rest, samples, used):
    """El eje libre que mas se ha alejado del reposo, si se ha movido de verdad."""
    best = None
    for at in AXES:
        if at in used:
            continue
        spec = {"at": at}
        start = field(rest, spec)
        end = max((field(s, spec) for s in samples), key=lambda v: abs(v - start))
        if abs(end - start) > 13000 and (not best or abs(end - start) > abs(best["end"] - best["rest"])):
            best = {**spec, "rest": start, "end": end}
    return best


def learn_pedal(samples, used):
    """El pedal libre que se ha pisado a fondo. Suelto es 0 y a fondo 65535:
    asi no se confunde con otro pedal que estuviera pisado y se suelte."""
    for at in AXES[1:]:
        values = [field(s, {"at": at}) for s in samples]
        if at not in used and values[-1] > 58000 and values[-1] - min(values) > 20000:
            return {"at": at, "rest": 0, "end": 65535}
    return None


def learn_button(rest, report, used):
    for at in BUTTON_BYTES:
        for bit in range(8):
            if (rest[at] ^ report[at]) >> bit & 1 and (at, bit) not in used:
                return {"at": at, "bit": bit, "idle": rest[at] >> bit & 1}
    return None


def ratio(value, start, end):
    return 0.0 if start == end else max(0.0, min(1.0, (value - start) / (end - start)))


def decode(report, m):
    out = {"steer": 0.0, "gas": 0.0, "brake": 0.0, "pressed": []}
    axes = m["axes"]
    if "left" in axes and "right" in axes:
        v, l, r = field(report, axes["left"]), axes["left"], axes["right"]
        side = r if (v - r["rest"]) * (r["end"] - r["rest"]) > 0 else l
        out["steer"] = ratio(v, side["rest"], side["end"]) * (1 if side is r else -1)
    for name in ("gas", "brake"):
        if name in axes:
            s = axes[name]
            out[name] = ratio(field(report, s), s["rest"], s["end"])
    out["pressed"] = [n for n, b in m["buttons"].items()
                      if b["at"] < len(report) and (report[b["at"]] >> b["bit"] & 1) != b["idle"]]
    return out


# ------------------------------------------------------------------- ajustes
BUTTONS = ("a", "b", "x", "y", "leva_izq", "leva_der", "vista", "menu", "extra1", "extra2", "extra3", "extra4")
DEFAULTS = {
    "degrees": 240,       # giro real del volante, de tope a tope
    "range": 240,         # grados que bastan para mandar el giro completo
    "deadzone": 3,        # % sin efecto en el centro
    "curve": 0,           # 0 lineal, 100 centro muy suave
    "invert": False, "swap": False,
    "gas_start": 5, "gas_end": 95, "gas_curve": 0,      # % de recorrido donde empieza y acaba
    "brake_start": 5, "brake_end": 95, "brake_curve": 0,
    "mode": "xbox",       # lo que ven los juegos: "xbox" (mando) o "joystick" (volante generico)
    "active": True,       # boton de activar y desactivar, en modo mando
    "skip": 0,            # % que se suma al salir del centro, para saltar la zona muerta del juego
    "buttons": {n: i + 1 for i, n in enumerate(BUTTONS)},
    # Las levas van a B y X, subir y bajar marcha en Forza.
    "xbox": dict(zip(BUTTONS, ("A", "B", "X", "Y", "X", "B", "Vista", "Menú", "LB", "RB", "LS", "RS"))),
}
XBOX = {"A": 0x1000, "B": 0x2000, "X": 0x4000, "Y": 0x8000, "LB": 0x100, "RB": 0x200, "LS": 0x40, "RS": 0x80,
        "Vista": 0x20, "Menú": 0x10, "Nada": 0}
XBOX_PAD = {"arriba": 1, "abajo": 2, "izquierda": 4, "derecha": 8}


def bend(v, amount):
    return v ** (1 + amount / 50)


def tune(raw, cfg):
    """Aplica los ajustes a lo leido: lo que sale es lo que recibe el juego."""
    v = raw["steer"] * cfg["degrees"] / cfg["range"]
    size = bend(ratio(abs(v), cfg["deadzone"] / 100, 1), cfg["curve"])
    out = {**raw, "steer": size if (v > 0) != cfg["invert"] else -size}
    pedals = (raw["brake"], raw["gas"]) if cfg["swap"] else (raw["gas"], raw["brake"])
    for name, value in zip(("gas", "brake"), pedals):
        out[name] = bend(ratio(value, cfg[name + "_start"] / 100, cfg[name + "_end"] / 100), cfg[name + "_curve"])
    return out


# ------------------------------------------------------------ volante virtual
class GUID(C.Structure):
    _fields_ = [("a", W.DWORD), ("b", W.WORD), ("c", W.WORD), ("d", C.c_ubyte * 8)]


class InterfaceData(C.Structure):
    _fields_ = [("size", W.DWORD), ("guid", GUID), ("flags", W.DWORD), ("reserved", C.c_void_p)]


class HidAttributes(C.Structure):
    _fields_ = [("size", W.DWORD), ("vid", W.WORD), ("pid", W.WORD), ("version", W.WORD)]


class Device:
    """Dispositivo abierto con la API de Windows (open() de Python no los admite)."""
    def __init__(self, path, access):
        self.k = C.WinDLL("kernel32", use_last_error=True)
        self.k.CreateFileW.restype = C.c_void_p
        self.k.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, C.c_void_p, W.DWORD, W.DWORD, C.c_void_p]
        self.k.WriteFile.argtypes = [C.c_void_p, C.c_char_p, W.DWORD, C.c_void_p, C.c_void_p]
        self.k.CloseHandle.argtypes = [C.c_void_p]
        self.handle = self.k.CreateFileW(path, access, 3, None, 3, 0, None)
        if self.handle == C.c_void_p(-1).value:
            raise C.WinError(C.get_last_error())

    def write(self, data):
        n = W.DWORD()
        if not self.k.WriteFile(self.handle, data, len(data), C.byref(n), None):
            raise C.WinError(C.get_last_error())

    def close(self):
        self.k.CloseHandle(self.handle)


def hid_id(hid, path):
    """(vid, pid) preguntando al propio dispositivo: la ruta de los virtuales no lo lleva."""
    try:
        dev = Device(path, 0)
    except OSError:
        return None
    try:
        a = HidAttributes(size=C.sizeof(HidAttributes))
        return (a.vid, a.pid) if hid.HidD_GetAttributes(C.c_void_p(dev.handle), C.byref(a)) else None
    finally:
        dev.close()


def interfaces(guid):
    """Rutas de los dispositivos presentes que ofrecen esa interfaz."""
    setup, found = C.WinDLL("setupapi"), []
    setup.SetupDiGetClassDevsW.restype = C.c_void_p
    devs = C.c_void_p(setup.SetupDiGetClassDevsW(C.byref(guid), None, None, 0x12))
    try:
        i, data = 0, InterfaceData(size=C.sizeof(InterfaceData))
        while setup.SetupDiEnumDeviceInterfaces(devs, None, C.byref(guid), i, C.byref(data)):
            buf = C.create_unicode_buffer(1024)
            C.cast(buf, C.POINTER(W.DWORD))[0] = 8
            if setup.SetupDiGetDeviceInterfaceDetailW(devs, C.byref(data), buf, C.sizeof(buf), None, None):
                found.append(C.wstring_at(C.addressof(buf) + 4))
            i += 1
    finally:
        setup.SetupDiDestroyDeviceInfoList(devs)
    return found


def find_hid(vid, pid):
    """Ruta del dispositivo HID presente con ese identificador."""
    hid, guid = C.WinDLL("hid"), GUID()
    hid.HidD_GetHidGuid(C.byref(guid))
    return next((p for p in interfaces(guid) if hid_id(hid, p) == (vid, pid)), None)


class Wheel:
    """Nuestro driver: recibe el informe 2 y lo publica como volante."""
    ID = (0x1209, 0x0001)

    def __init__(self):
        self.file, self.status, self.retry = None, "driver no disponible", 0.0
        self.paused = False
        self.numbers = DEFAULTS["buttons"]

    def pause(self):
        """Suelta el dispositivo: Windows no puede desactivarlo si esta abierto."""
        self.paused = True
        if self.file:
            self.file.close()
        self.file, self.status = None, "desactivado"

    def resume(self):
        self.paused, self.retry = False, 0.0

    def find(self):
        return find_hid(*self.ID)

    def connect(self):
        if self.paused:
            return False
        if self.file:
            return True
        if time.monotonic() < self.retry:
            return False
        self.retry = time.monotonic() + 2
        path = self.find()
        if not path:
            self.status = "driver no disponible"
            return False
        try:
            self.file = Device(path, 0xC0000000)
            self.status = "activo"
        except OSError as e:
            self.status = f"no se puede abrir ({e.strerror})"
        return bool(self.file)

    def pack(self, s):
        hat = pov(s["pressed"])
        buttons = 0
        for name in s["pressed"]:
            if name in self.numbers:
                buttons |= 1 << self.numbers[name] - 1
        steer = max(0, min(65535, round(32768 + s["steer"] * 32768)))
        return struct.pack("<BHHHBH", 2, steer, round(s["gas"] * 65535), round(s["brake"] * 65535),
                           8 if hat < 0 else hat // 4500, buttons)

    def send(self, s):
        if not self.connect():
            return
        try:
            self.file.write(self.pack(s))
        except OSError:
            self.file.close()
            self.file, self.status = None, "desconectado, reintentando"


class Pad(Wheel):
    """Nuestro driver de mando: 12 bytes con la forma de XINPUT_GAMEPAD. Los juegos solo lo ven mientras esta abierto."""
    FEED = GUID(0x6D1B6E0F, 0x6C1C, 0x4B5E, (C.c_ubyte * 8)(0x9A, 0x57, 0x0C, 0x3F, 0x2A, 0x7B, 0x9E, 0x41))

    def __init__(self):
        super().__init__()
        self.numbers, self.skip = DEFAULTS["xbox"], 0

    def find(self):
        return next(iter(interfaces(self.FEED)), None)

    def pack(self, s):
        buttons = 0
        for name in s["pressed"]:
            buttons |= XBOX_PAD.get(name) or XBOX[self.numbers.get(name, "Nada")]
        size = abs(s["steer"])
        if size:
            size = self.skip / 100 + size * (1 - self.skip / 100)
        steer = round(min(1, size) * 32767)
        return struct.pack("<HBBhhhh", buttons, round(s["brake"] * 255), round(s["gas"] * 255),
                           steer if s["steer"] > 0 else -steer, 0, 0, 0)


def pov(pressed):
    up, right, down, left = (d in pressed for d in DPAD)
    x, y = right - left, up - down
    return {(0, 1): 0, (1, 1): 4500, (1, 0): 9000, (1, -1): 13500, (0, -1): 18000,
            (-1, -1): 22500, (-1, 0): 27000, (-1, 1): 31500}.get((x, y), -1)


# ------------------------------------------------------------------ aplicacion
class App:
    def __init__(self):
        self.lock = threading.RLock()
        self.report = self.rest = self.anchor = None
        self.samples, self.recording, self.last_change = [], False, 0.0
        self.count = 0
        self.outputs = {"joystick": Wheel(), "xbox": Pad()}
        self.mapping = {"axes": {}, "buttons": {}}
        self.ready = False
        self.settings = json.loads(json.dumps(DEFAULTS))
        import_old()
        self.settings.update(load(SETTINGS) or {})
        self.prepare()
        saved = load(CONFIG)
        if saved:
            self.mapping, self.ready = saved, True
        self.reader = (SimReader if SIM else ServiceReader)(self.on_report)

    @property
    def wheel(self):
        """La salida elegida."""
        return self.outputs[self.settings["mode"]]

    def prepare(self):
        self.outputs["joystick"].numbers = self.settings["buttons"]
        self.outputs["xbox"].numbers, self.outputs["xbox"].skip = self.settings["xbox"], self.settings["skip"]

    def pause(self):
        with self.lock:
            for output in self.outputs.values():
                output.pause()

    def on_report(self, report):
        with self.lock:
            if self._moved(report):
                self.anchor, self.last_change = report, time.monotonic()
            self.report, self.count = report, self.count + 1
            if self.recording and len(self.samples) < 20000:
                self.samples.append(report)
            if self.ready and not SIM:
                self.wheel.send(self.output())

    def output(self):
        return tune(decode(self.report, self.mapping), self.settings)

    def refresh(self):
        """Reenvia el estado actual, por si han cambiado los ajustes o el driver."""
        with self.lock:
            if self.report and self.ready and not SIM:
                self.wheel.send(self.output())

    def configure(self, change):
        with self.lock:
            self.settings.update(change)
            self.prepare()
        self.refresh()

    def save_settings(self):
        with self.lock:
            store(SETTINGS, self.settings)

    def center(self):
        """La posicion actual pasa a ser el centro."""
        with self.lock:
            axes = self.mapping["axes"]
            if not self.ready or not self.report:
                return False
            now = field(self.report, axes["left"])
            if abs(now - 32768) > 10000:  # girado: seguro que no es el centro
                return False
            axes["left"]["rest"] = axes["right"]["rest"] = now
            store(CONFIG, self.mapping)
        self.refresh()
        return True

    def _moved(self, report):
        """Cambio de verdad, no el temblor de los sensores."""
        old = self.anchor
        return old is None or old[8:] != report[8:] or any(
            abs(field(old, {"at": a}) - field(report, {"at": a})) > NOISE for a in AXES)

    def state(self):
        with self.lock:
            if not SIM:
                self.wheel.connect()
            live = self.output() if self.report and self.ready else None
            return {"connected": self.reader.connected, "error": self.reader.error, "count": self.count,
                    "ready": self.ready, "live": live, "wheel": self.wheel.status,
                    "raw": self.report.hex(" ") if self.report else ""}

    def begin(self, _):
        with self.lock:
            self.mapping, self.ready, self.rest = {"axes": {}, "buttons": {}}, False, None
        return {}

    def set_rest(self, _):
        with self.lock:
            still = self.report is not None and time.monotonic() - self.last_change > 0.8
            if still:
                self.rest = self.report
            return {"ok": still}

    def step(self, _):
        with self.lock:
            self.samples, self.recording = [], True
        return {}

    def check(self, q):
        """Mira si el control pedido ya se ha movido. Devuelve ok y lo aprendido."""
        name, kind = q["name"], q["kind"]
        with self.lock:
            if not self.samples or self.rest is None:
                return {"ok": False}
            m = self.mapping
            if kind == "button":
                used = {(b["at"], b["bit"]) for b in m["buttons"].values()}
                for s in self.samples:
                    found = learn_button(self.rest, s, used)
                    if found:
                        m["buttons"][name] = found
                        self.recording = False
                        return {"ok": True, "found": found}
                return {"ok": False}
            # Eje: hace falta mantenerlo quieto en el tope un momento.
            held = time.monotonic() - self.last_change > 0.35
            samples = self.samples
            if name == "right" and "left" in m["axes"]:
                l = m["axes"]["left"]
                direction = 1 if l["end"] < l["rest"] else -1
                far = max((field(s, l) for s in samples), key=lambda v: v * direction)
                enough = (far - l["rest"]) * direction > abs(l["end"] - l["rest"]) * 0.5
                now = field(self.report, l)
                near = abs(now - far) < abs(far - l["rest"]) * 0.05
                if not (enough and held and near):
                    return {"ok": False}
                found = {**l, "end": far}
            elif name in ("gas", "brake"):
                found = learn_pedal(samples, {s["at"] for s in m["axes"].values()})
                if not found or not held:
                    return {"ok": False}
            else:
                found = learn_axis(self.rest, samples, {s["at"] for s in m["axes"].values()})
                if not found or not held:
                    return {"ok": False}
                now = field(self.report, found)
                if abs(now - found["end"]) > abs(found["end"] - found["rest"]) * 0.05:
                    return {"ok": False}
            m["axes"][name] = found
            self.recording = False
            return {"ok": True, "found": found}

    def save(self, _):
        with self.lock:
            if not {"left", "right"} <= self.mapping["axes"].keys():
                return {"ok": False}
            store(CONFIG, self.mapping)
            self.ready = True
            return {"ok": True}

    def sim(self, change):
        if SIM:
            self.reader.push(change)
        return {}


def handler(app):
    routes = {f"/api/{n}": getattr(app, f) for n, f in
              {"begin": "begin", "rest": "set_rest", "step": "step", "check": "check", "save": "save", "sim": "sim"}.items()}
    hosts = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}

    class Handler(BaseHTTPRequestHandler):
        def reply(self, body, kind="application/json", code=200):
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def allowed(self):
            origin = self.headers.get("Origin")
            return self.headers.get("Host") in hosts and (not origin or origin.split("//")[-1] in hosts)

        def do_GET(self):
            if not self.allowed():
                self.reply(b"{}", code=403)
            elif self.path == "/":
                self.reply((DATA / "asistente.html").read_bytes(), "text/html")
            elif self.path == "/api/state":
                self.reply(json.dumps(app.state()).encode())
            else:
                self.reply(b"{}", code=404)

        def do_POST(self):
            action = routes.get(self.path)
            if not action or not self.allowed():
                return self.reply(b"{}", code=403)
            data = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            self.reply(json.dumps(action(json.loads(data or b"{}"))).encode())

        def log_message(self, *_):
            pass

    return Handler


def start():
    """Arranca lector y web. Devuelve la aplicacion, o None si ya estaba abierta."""
    ThreadingHTTPServer.allow_reuse_address = False
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), BaseHTTPRequestHandler)
    except OSError:
        return None
    app = App()
    server.RequestHandlerClass = handler(app)
    threading.Thread(target=app.reader.run, daemon=True).start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return app


def main():
    app = start()
    if app:
        print(f"Volante en marcha: http://127.0.0.1:{PORT}  (cierra esta ventana para pararlo)", flush=True)
    if not app or "--no-browser" not in sys.argv:
        webbrowser.open(f"http://127.0.0.1:{PORT}")
    while app:
        time.sleep(1)


if __name__ == "__main__":
    main()
