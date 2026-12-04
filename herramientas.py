"""Las habilidades de Jarvis: abrir apps y webs, recordatorios, memoria, info del PC y archivos."""
import datetime as dt
import difflib
import json
import os
import re
import subprocess
import threading
import time
import unicodedata
import webbrowser
from pathlib import Path

import psutil

import datos

SIN_VENTANA = subprocess.CREATE_NO_WINDOW
CASA = Path.home().resolve()


def _normalizar(texto):
    texto = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in texto if unicodedata.category(c) != "Mn").strip()


# ---------------------------------------------------------------- apps y webs

_apps = None
_apps_candado = threading.Lock()

ATAJOS = {
    "explorador": "explorer.exe",
    "explorador de archivos": "explorer.exe",
    "archivos": "explorer.exe",
    "configuracion": "ms-settings:",
    "ajustes": "ms-settings:",
    "administrador de tareas": "taskmgr.exe",
}


def _lista_apps():
    """Apps del menú Inicio (de escritorio y de la tienda), vía Get-StartApps."""
    global _apps
    with _apps_candado:
        if _apps is None:
            try:
                salida = subprocess.run(
                    ["powershell", "-NoProfile", "-Command",
                     "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
                    capture_output=True, text=True, encoding="utf-8", timeout=40, creationflags=SIN_VENTANA,
                ).stdout
                lista = json.loads(salida or "[]")
                if isinstance(lista, dict):
                    lista = [lista]
                _apps = [(a["Name"], a["AppID"]) for a in lista if a.get("Name") and a.get("AppID")]
            except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
                _apps = []
        return _apps


def precargar_apps():
    threading.Thread(target=_lista_apps, daemon=True).start()


def _lanzar(app_id):
    if os.path.isabs(app_id) and os.path.exists(app_id):
        os.startfile(app_id)
    else:
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app_id}"], creationflags=SIN_VENTANA)


def abrir_app(nombre):
    buscado = _normalizar(nombre)
    if buscado in ATAJOS:
        os.startfile(ATAJOS[buscado])
        return f"Abrí {nombre}."
    apps = _lista_apps()
    nombres = {_normalizar(n): (n, i) for n, i in apps}
    elegido = nombres.get(buscado)
    if not elegido:
        contienen = [k for k in nombres if buscado in k or k in buscado]
        if contienen:
            elegido = nombres[min(contienen, key=len)]
    if not elegido:
        parecidos = difflib.get_close_matches(buscado, nombres.keys(), n=1, cutoff=0.6)
        if parecidos:
            elegido = nombres[parecidos[0]]
    if not elegido:
        sugerencias = difflib.get_close_matches(buscado, nombres.keys(), n=5, cutoff=0.3)
        return (f"No encontré una app llamada '{nombre}'. Parecidas: "
                + (", ".join(nombres[s][0] for s in sugerencias) or "ninguna"))
    _lanzar(elegido[1])
    return f"Abrí {elegido[0]}."


def abrir_web(url):
    url = url.strip()
    esquema = re.match(r"^([a-z][a-z0-9+.-]*):(?!\d)", url, re.IGNORECASE)
    if esquema and esquema.group(1).lower() not in ("http", "https"):
        return "Solo puedo abrir direcciones web (http o https)."
    if "://" not in url:
        url = "https://" + url
    if not url.lower().startswith(("http://", "https://")):
        return "Solo puedo abrir direcciones web (http o https)."
    webbrowser.open(url)
    return f"Abrí {url} en el navegador."


# ------------------------------------------------------------ recordatorios

def _formato(momento):
    hoy = dt.date.today()
    if momento.date() == hoy:
        dia = "hoy"
    elif momento.date() == hoy + dt.timedelta(days=1):
        dia = "mañana"
    else:
        dia = momento.strftime("%d/%m/%Y")
    return f"{dia} a las {momento.strftime('%H:%M')}"


def crear_recordatorio(mensaje, minutos=None, fecha_hora=None):
    if minutos is not None:
        if minutos <= 0:
            return "Los minutos tienen que ser más que cero."
        momento = dt.datetime.now() + dt.timedelta(minutes=minutos)
    elif fecha_hora:
        try:
            momento = dt.datetime.fromisoformat(fecha_hora)
        except ValueError:
            return "La fecha y hora debe tener el formato AAAA-MM-DDTHH:MM."
        if momento.tzinfo:
            momento = momento.astimezone().replace(tzinfo=None)
        if momento <= dt.datetime.now():
            return "Esa hora ya pasó. Indica una hora futura."
    else:
        return "Falta indicar 'minutos' o 'fecha_hora'."
    lista = datos.cargar("recordatorios", [])
    nuevo_id = max((r["id"] for r in lista), default=0) + 1
    lista.append({"id": nuevo_id, "mensaje": mensaje, "cuando": momento.isoformat(timespec="seconds")})
    datos.guardar("recordatorios", lista)
    return f"Recordatorio #{nuevo_id} para {_formato(momento)}: {mensaje}"


def ver_recordatorios():
    lista = datos.cargar("recordatorios", [])
    if not lista:
        return "No hay recordatorios pendientes."
    lista.sort(key=lambda r: r["cuando"])
    return "\n".join(f"#{r['id']} — {_formato(dt.datetime.fromisoformat(r['cuando']))}: {r['mensaje']}" for r in lista)


def borrar_recordatorio(id):
    lista = datos.cargar("recordatorios", [])
    quedan = [r for r in lista if r["id"] != id]
    if len(quedan) == len(lista):
        return f"No existe el recordatorio #{id}."
    datos.guardar("recordatorios", quedan)
    return f"Borré el recordatorio #{id}."


def recordatorios_vencidos():
    """Saca y devuelve los recordatorios cuya hora ya llegó (lo llama la ventana cada segundo)."""
    lista = datos.cargar("recordatorios", [])
    ahora = dt.datetime.now()
    vencidos = [r for r in lista if dt.datetime.fromisoformat(r["cuando"]) <= ahora]
    if vencidos:
        datos.guardar("recordatorios", [r for r in lista if r not in vencidos])
    return vencidos


# ------------------------------------------------------------------ memoria

def recuerdos():
    return datos.cargar("memoria", [])


def recordar(dato):
    lista = recuerdos()
    nuevo_id = max((r["id"] for r in lista), default=0) + 1
    lista.append({"id": nuevo_id, "dato": dato, "fecha": dt.date.today().isoformat()})
    datos.guardar("memoria", lista)
    return f"Guardado en memoria (#{nuevo_id})."


def olvidar(id):
    lista = recuerdos()
    quedan = [r for r in lista if r["id"] != id]
    if len(quedan) == len(lista):
        return f"No existe el recuerdo #{id}."
    datos.guardar("memoria", quedan)
    return f"Olvidé el recuerdo #{id}."


# ------------------------------------------------------------------ info PC

def info_pc():
    partes = []
    bateria = psutil.sensors_battery()
    if bateria:
        estado = "cargando" if bateria.power_plugged else "sin cargador"
        partes.append(f"Batería: {bateria.percent:.0f}% ({estado})")
    else:
        partes.append("Batería: no tiene (PC de escritorio)")
    partes.append(f"CPU: {psutil.cpu_percent(interval=0.5):.0f}% de uso")
    ram = psutil.virtual_memory()
    partes.append(f"RAM: {ram.percent:.0f}% usada ({ram.used / 2**30:.1f} de {ram.total / 2**30:.1f} GB)")
    disco = psutil.disk_usage("C:\\")
    partes.append(f"Disco C: {disco.free / 2**30:.0f} GB libres de {disco.total / 2**30:.0f} GB")
    encendido = dt.timedelta(seconds=int(time.time() - psutil.boot_time()))
    partes.append(f"Encendida desde hace: {encendido}")
    procesos = []
    for p in psutil.process_iter(["name", "memory_info"]):
        try:
            procesos.append((p.info["memory_info"].rss, p.info["name"]))
        except (psutil.Error, AttributeError, TypeError):
            pass
    procesos.sort(reverse=True)
    partes.append("Lo que más RAM usa: " + ", ".join(f"{n} ({m / 2**20:.0f} MB)" for m, n in procesos[:5]))
    return "\n".join(partes)


# ----------------------------------------------------------------- archivos

CARPETAS_BUSQUEDA = ["Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos", "OneDrive"]
SALTAR = {"appdata", "node_modules", "__pycache__", ".git", "$recycle.bin"}
EJECUTABLES = {".exe", ".bat", ".cmd", ".com", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf",
               ".wsh", ".msi", ".msp", ".scr", ".lnk", ".url", ".hta", ".cpl", ".reg", ".jar", ".pif", ".dll"}


def buscar_archivos(nombre):
    buscado = _normalizar(nombre)
    resultados, limite = [], time.monotonic() + 8
    for carpeta in CARPETAS_BUSQUEDA:
        raiz = CASA / carpeta
        if not raiz.exists():
            continue
        for actual, subcarpetas, archivos in os.walk(raiz):
            subcarpetas[:] = [d for d in subcarpetas if d.lower() not in SALTAR and not d.startswith(".")]
            for item in subcarpetas + archivos:
                if buscado in _normalizar(item):
                    resultados.append(os.path.join(actual, item))
                    if len(resultados) >= 25:
                        return "\n".join(resultados) + "\n(hay más; afina la búsqueda)"
            if time.monotonic() > limite:
                return ("\n".join(resultados) or "Nada todavía") + "\n(búsqueda cortada por tiempo)"
    return "\n".join(resultados) or f"No encontré nada con '{nombre}' en tus carpetas personales."


def abrir_archivo(ruta):
    destino = Path(ruta).expanduser().resolve()
    if not destino.is_relative_to(CASA):
        return "Solo abro archivos dentro de tu carpeta de usuario."
    if not destino.exists():
        return "Ese archivo o carpeta no existe."
    if destino.is_file() and destino.suffix.lower() in EJECUTABLES:
        return "Por seguridad no abro programas ni scripts; ábrelo tú si confías en él."
    os.startfile(destino)
    return f"Abrí {destino}."


# ------------------------------------------------------------- definiciones

def _herramienta(nombre, descripcion, propiedades, requeridas):
    return {
        "name": nombre,
        "description": descripcion,
        "eager_input_streaming": True,
        "input_schema": {"type": "object", "properties": propiedades, "required": requeridas},
    }


HERRAMIENTAS = [
    _herramienta("abrir_app", "Abre una aplicación instalada en el PC (Roblox Studio, Spotify, Chrome, Calculadora, Discord...).",
                 {"nombre": {"type": "string", "description": "Nombre de la app"}}, ["nombre"]),
    _herramienta("abrir_web", "Abre una página web en el navegador. Para buscar en YouTube o Google, arma la URL de búsqueda.",
                 {"url": {"type": "string"}}, ["url"]),
    _herramienta("crear_recordatorio",
                 "Crea un recordatorio o alarma que avisa con ventana y voz. Usa 'minutos' para 'en X minutos' "
                 "o 'fecha_hora' (hora local, AAAA-MM-DDTHH:MM) para una hora concreta.",
                 {"mensaje": {"type": "string"},
                  "minutos": {"type": "number", "description": "Dentro de cuántos minutos avisar"},
                  "fecha_hora": {"type": "string", "description": "AAAA-MM-DDTHH:MM, hora local"}},
                 ["mensaje"]),
    _herramienta("ver_recordatorios", "Lista los recordatorios pendientes.", {}, []),
    _herramienta("borrar_recordatorio", "Borra un recordatorio por su número.", {"id": {"type": "integer"}}, ["id"]),
    _herramienta("recordar",
                 "Guarda un dato duradero sobre el usuario para recordarlo en futuras conversaciones "
                 "(gustos, nombres, proyectos, datos que pida recordar). Una frase corta y clara.",
                 {"dato": {"type": "string"}}, ["dato"]),
    _herramienta("olvidar", "Borra un recuerdo guardado por su número.", {"id": {"type": "integer"}}, ["id"]),
    _herramienta("info_pc", "Estado del PC: batería, CPU, RAM, disco, tiempo encendido y lo que más memoria usa.", {}, []),
    _herramienta("buscar_archivos", "Busca archivos o carpetas por nombre en Escritorio, Documentos, Descargas, Imágenes, Música, Videos y OneDrive.",
                 {"nombre": {"type": "string", "description": "Parte del nombre a buscar"}}, ["nombre"]),
    _herramienta("abrir_archivo", "Abre un archivo o carpeta del usuario con su programa predeterminado (no abre programas ni scripts).",
                 {"ruta": {"type": "string", "description": "Ruta completa"}}, ["ruta"]),
]

FUNCIONES = {
    "abrir_app": abrir_app, "abrir_web": abrir_web, "crear_recordatorio": crear_recordatorio,
    "ver_recordatorios": ver_recordatorios, "borrar_recordatorio": borrar_recordatorio,
    "recordar": recordar, "olvidar": olvidar, "info_pc": info_pc,
    "buscar_archivos": buscar_archivos, "abrir_archivo": abrir_archivo,
}

_TIPOS = {"string": str, "integer": int, "number": (int, float)}


def _validar(nombre, entrada):
    """Con eager_input_streaming el servidor no valida la entrada, así que la validamos aquí."""
    definicion = next((h for h in HERRAMIENTAS if h["name"] == nombre), None)
    if definicion is None:
        return f"Herramienta desconocida: {nombre}"
    if not isinstance(entrada, dict):
        return "La entrada no es un objeto."
    esquema = definicion["input_schema"]
    for clave in esquema["required"]:
        if clave not in entrada:
            return f"Falta el campo '{clave}'."
    for clave, valor in entrada.items():
        prop = esquema["properties"].get(clave)
        if prop is None:
            return f"Campo no esperado: '{clave}'."
        tipo = _TIPOS[prop["type"]]
        if isinstance(valor, bool) or not isinstance(valor, tipo):
            return f"El campo '{clave}' debe ser {prop['type']}."
    return None


def ejecutar(nombre, entrada):
    """Devuelve (texto_resultado, es_error)."""
    problema = _validar(nombre, entrada)
    if problema:
        return json.dumps({"INVALID_JSON": json.dumps(entrada, ensure_ascii=False), "problema": problema},
                          ensure_ascii=False), True
    try:
        return FUNCIONES[nombre](**entrada), False
    except Exception as error:  # una herramienta rota no debe tumbar a Jarvis
        return f"Error al ejecutar {nombre}: {error}", True
