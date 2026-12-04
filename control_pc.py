"""Control total del PC para Jarvis: ver la pantalla, mouse, teclado y música.

Las coordenadas que recibe clic/mover/arrastrar son las de la captura que devuelve ver_pantalla.
"""
import base64
import ctypes
import ctypes.wintypes as wt
import io
import time

from PIL import ImageGrab

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # píxeles reales de la pantalla
except OSError:
    pass

user32 = ctypes.windll.user32
ANCHO_CAPTURA = 1366  # se achica la captura para que sea liviana

# ---------------------------------------------------------------- SendInput

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x2, 0x4
MOUSE = {"izquierdo": (0x2, 0x4), "derecho": (0x8, 0x10), "medio": (0x20, 0x40)}
MOUSEEVENTF_WHEEL = 0x800


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _U)]


def _enviar(*entradas):
    arreglo = (INPUT * len(entradas))(*entradas)
    user32.SendInput(len(entradas), arreglo, ctypes.sizeof(INPUT))


def _tecla(vk=0, scan=0, flags=0):
    return INPUT(INPUT_KEYBOARD, _U(ki=KEYBDINPUT(vk, scan, flags, 0, 0)))


def _raton(flags, datos=0):
    return INPUT(INPUT_MOUSE, _U(mi=MOUSEINPUT(0, 0, datos, flags, 0, 0)))


# ------------------------------------------------------------------ pantalla

def _escala():
    ancho = user32.GetSystemMetrics(0)
    return ancho / min(ancho, ANCHO_CAPTURA)


def ver_pantalla():
    imagen = ImageGrab.grab()
    escala = _escala()
    if escala != 1:
        imagen = imagen.resize((round(imagen.width / escala), round(imagen.height / escala)))
    buffer = io.BytesIO()
    imagen.convert("RGB").save(buffer, "JPEG", quality=70)
    punto = wt.POINT()
    user32.GetCursorPos(ctypes.byref(punto))
    texto = (f"Captura de {imagen.width}x{imagen.height}. Usa estas coordenadas para clic/mover/arrastrar. "
             f"El mouse está en ({round(punto.x / escala)}, {round(punto.y / escala)}).")
    return [{"type": "text", "text": texto},
            {"type": "image", "data": base64.b64encode(buffer.getvalue()).decode(), "mimeType": "image/jpeg"}]


def _mover(x, y):
    escala = _escala()
    user32.SetCursorPos(round(x * escala), round(y * escala))


def mover(x, y):
    _mover(x, y)
    return f"Mouse en ({x}, {y})."


def clic(x, y, boton="izquierdo", veces=1):
    if boton not in MOUSE:
        return f"Botón desconocido: {boton}. Usa izquierdo, derecho o medio."
    _mover(x, y)
    time.sleep(0.05)
    abajo, arriba = MOUSE[boton]
    for _ in range(max(1, min(int(veces), 3))):
        _enviar(_raton(abajo), _raton(arriba))
        time.sleep(0.06)
    return f"Clic {boton} x{veces} en ({x}, {y})."


def arrastrar(x1, y1, x2, y2):
    abajo, arriba = MOUSE["izquierdo"]
    _mover(x1, y1)
    time.sleep(0.05)
    _enviar(_raton(abajo))
    for paso in range(1, 11):
        _mover(x1 + (x2 - x1) * paso / 10, y1 + (y2 - y1) * paso / 10)
        time.sleep(0.02)
    _enviar(_raton(arriba))
    return f"Arrastrado de ({x1}, {y1}) a ({x2}, {y2})."


def rueda(cantidad):
    _enviar(_raton(MOUSEEVENTF_WHEEL, ctypes.c_uint32(int(cantidad) * 120).value))
    return "Rueda movida hacia " + ("arriba." if cantidad > 0 else "abajo.")


# ------------------------------------------------------------------- teclado

TECLAS = {
    "ctrl": 0x11, "control": 0x11, "alt": 0x12, "shift": 0x10, "mayus": 0x10, "win": 0x5B, "windows": 0x5B,
    "enter": 0x0D, "intro": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "espacio": 0x20, "space": 0x20,
    "backspace": 0x08, "borrar": 0x08, "delete": 0x2E, "supr": 0x2E, "insert": 0x2D,
    "arriba": 0x26, "up": 0x26, "abajo": 0x28, "down": 0x28, "izquierda": 0x25, "left": 0x25,
    "derecha": 0x27, "right": 0x27, "inicio": 0x24, "home": 0x24, "fin": 0x23, "end": 0x23,
    "pageup": 0x21, "repag": 0x21, "pagedown": 0x22, "avpag": 0x22, "printscreen": 0x2C,
    "play": 0xB3, "pausa": 0xB3, "siguiente": 0xB0, "anterior": 0xB1, "detener": 0xB2,
    "subir_volumen": 0xAF, "bajar_volumen": 0xAE, "silencio": 0xAD,
}
TECLAS.update({f"f{n}": 0x6F + n for n in range(1, 13)})
EXTENDIDAS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B}


def _vk(nombre):
    nombre = nombre.strip().lower()
    if nombre in TECLAS:
        return TECLAS[nombre]
    if len(nombre) == 1:
        resultado = user32.VkKeyScanW(ord(nombre))
        if resultado != -1:
            return resultado & 0xFF
    raise ValueError(f"Tecla desconocida: {nombre}")


def teclas(combinacion):
    """Ej.: 'ctrl+c', 'alt+tab', 'win+d', 'enter', 'play'."""
    codigos = [_vk(parte) for parte in combinacion.split("+")]
    for vk in codigos:
        _enviar(_tecla(vk, flags=1 if vk in EXTENDIDAS else 0))
        time.sleep(0.02)
    for vk in reversed(codigos):
        _enviar(_tecla(vk, flags=KEYEVENTF_KEYUP | (1 if vk in EXTENDIDAS else 0)))
        time.sleep(0.02)
    return f"Pulsado {combinacion}."


def escribir(texto):
    for caracter in texto:
        if caracter == "\n":
            teclas("enter")
            continue
        codigo = ord(caracter)
        _enviar(_tecla(scan=codigo, flags=KEYEVENTF_UNICODE),
                _tecla(scan=codigo, flags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
        time.sleep(0.005)
    return f"Escrito: {texto[:80]}"


ACCIONES_MUSICA = {"play": "play", "pausa": "pausa", "play_pausa": "play", "siguiente": "siguiente",
                   "anterior": "anterior", "subir_volumen": "subir_volumen", "bajar_volumen": "bajar_volumen",
                   "silencio": "silencio"}


def musica(accion, veces=1):
    if accion not in ACCIONES_MUSICA:
        return f"Acción desconocida. Usa: {', '.join(ACCIONES_MUSICA)}."
    for _ in range(max(1, min(int(veces), 50))):
        teclas(ACCIONES_MUSICA[accion])
    return f"Música: {accion}."


# -------------------------------------------------------------- definiciones

def _h(nombre, descripcion, propiedades, requeridas):
    return {"name": nombre, "description": descripcion,
            "input_schema": {"type": "object", "properties": propiedades, "required": requeridas}}


_XY = {"x": {"type": "number"}, "y": {"type": "number"}}
HERRAMIENTAS = [
    _h("ver_pantalla", "Toma una captura de la pantalla para ver qué hay. Úsala antes de hacer clic y después "
       "para comprobar que funcionó.", {}, []),
    _h("clic", "Hace clic en un punto de la pantalla (coordenadas de la última captura).",
       {**_XY, "boton": {"type": "string", "enum": ["izquierdo", "derecho", "medio"]},
        "veces": {"type": "integer", "description": "2 = doble clic"}}, ["x", "y"]),
    _h("mover", "Mueve el mouse a un punto.", _XY, ["x", "y"]),
    _h("arrastrar", "Arrastra con el botón izquierdo de un punto a otro.",
       {"x1": {"type": "number"}, "y1": {"type": "number"}, "x2": {"type": "number"}, "y2": {"type": "number"}},
       ["x1", "y1", "x2", "y2"]),
    _h("rueda", "Mueve la rueda del mouse: positivo arriba, negativo abajo.", {"cantidad": {"type": "integer"}},
       ["cantidad"]),
    _h("escribir", "Escribe texto donde esté el cursor (acepta tildes y ñ).", {"texto": {"type": "string"}},
       ["texto"]),
    _h("teclas", "Pulsa una tecla o combinación: 'enter', 'ctrl+c', 'alt+tab', 'win+d', 'ctrl+shift+esc'...",
       {"combinacion": {"type": "string"}}, ["combinacion"]),
    _h("musica", "Controla la música que suene en el PC (Spotify, YouTube...) con las teclas multimedia: "
       "play, pausa, siguiente, anterior, subir_volumen, bajar_volumen, silencio.",
       {"accion": {"type": "string", "enum": list(ACCIONES_MUSICA)},
        "veces": {"type": "integer", "description": "Repeticiones (para el volumen, cada una ±2%)"}}, ["accion"]),
]
FUNCIONES = {"ver_pantalla": ver_pantalla, "clic": clic, "mover": mover, "arrastrar": arrastrar, "rueda": rueda,
             "escribir": escribir, "teclas": teclas, "musica": musica}


def ejecutar(nombre, entrada):
    """Devuelve (lista de contenidos MCP, es_error)."""
    try:
        resultado = FUNCIONES[nombre](**entrada)
    except Exception as error:
        return [{"type": "text", "text": f"Error en {nombre}: {error}"}], True
    if isinstance(resultado, list):
        return resultado, False
    return [{"type": "text", "text": resultado}], False
