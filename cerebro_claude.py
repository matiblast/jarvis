"""Cerebro alternativo: usa Claude Code (tu plan de Claude) en vez de la API de pago.

Un Claude Code queda abierto en segundo plano recibiendo los pedidos (stream-json) y usa las
herramientas de Jarvis a través de servidor_mcp.py.
"""
import json
import os
import queue
import shutil
import subprocess
import threading
from pathlib import Path

import cerebro
import herramientas

CARPETA = Path(__file__).resolve().parent
CARPETA_SESION = CARPETA / "datos" / "sesion"  # Claude Code guarda aquí sus sesiones de Jarvis
PREFIJO = "mcp__jarvis__"
MODELO = "sonnet"  # gasta menos del límite del plan que opus


ACCESO_TOTAL = """

Tienes acceso total al PC del usuario (Windows 11). El usuario te lo dio a propósito:
- Puedes VER la pantalla con ver_pantalla y manejar mouse y teclado (clic, escribir, teclas, rueda, arrastrar).
  Para tareas en apps: mira la pantalla, actúa y vuelve a mirar para comprobar el resultado.
- Puedes usar la terminal (PowerShell/Bash) y leer, crear y editar archivos.
- Música: para "dale play", "pausa", "siguiente" usa la herramienta musica. Si Spotify no está abierto,
  ábrelo con abrir_app, espera unos segundos y luego musica play. Para una canción concreta, abre
  spotify:search:<canción> con abrir_web, mira la pantalla y haz clic en reproducir.
- Haz las cosas directamente, sin pedir permiso, EXCEPTO lo que no tiene vuelta atrás o afecta a otros:
  borrar archivos o carpetas, desinstalar, formatear, cambiar contraseñas o configuración del sistema,
  enviar mensajes o correos, publicar, comprar o pagar. Para eso pregunta primero y espera un "sí" claro
  (el reconocimiento de voz se equivoca a veces).
- Al terminar, confirma en una frase corta; no describas cada clic."""


class ErrorClaude(Exception):
    """Error ya explicado en palabras para el usuario."""


def ruta_claude():
    encontrado = shutil.which("claude")
    if encontrado:
        return encontrado
    local = Path.home() / ".local" / "bin" / "claude.exe"
    return str(local) if local.exists() else None


def _config_mcp():
    ruta = CARPETA / "datos" / "mcp.json"
    python = Path(shutil.which("python") or "python")
    pythonw = python.with_name("python.exe")
    config = {"mcpServers": {"jarvis": {
        "command": str(pythonw if pythonw.exists() else python),
        "args": [str(CARPETA / "servidor_mcp.py")],
    }}}
    ruta.write_text(json.dumps(config, indent=1), encoding="utf-8")
    return ruta


class CerebroClaude:
    """Mantiene un Claude Code abierto en segundo plano (responde en ~1 s en vez de arrancar cada vez)."""

    def __init__(self):
        self.claude = ruta_claude()
        CARPETA_SESION.mkdir(parents=True, exist_ok=True)
        self.mcp = _config_mcp()
        self.proceso = None
        self.sesion = None
        self._candado = threading.Lock()
        self.nueva_conversacion()

    # ------------------------------------------------------------ proceso

    def _escribir_sistema(self):
        lista = herramientas.recuerdos()
        sistema = cerebro.INSTRUCCIONES.replace("usa la búsqueda web", "usa WebSearch") + ACCESO_TOTAL
        if lista:
            sistema += "\n\nLo que recuerdas del usuario (puedes borrar con 'olvidar'):\n"
            sistema += "\n".join(f"#{r['id']}: {r['dato']}" for r in lista)
        self.archivo_sistema = CARPETA / "datos" / "sistema.txt"
        self.archivo_sistema.write_text(sistema, encoding="utf-8")

    def _arrancar(self, reanudar=None):
        orden = [
            self.claude, "-p", "--input-format", "stream-json",
            "--output-format", "stream-json", "--verbose", "--include-partial-messages",
            "--system-prompt-file", str(self.archivo_sistema),
            "--mcp-config", str(self.mcp), "--strict-mcp-config",
            "--dangerously-skip-permissions",  # acceso total al PC, pedido por el usuario
            # Solo las herramientas que Jarvis usa y sin ajustes/hooks del usuario: gasta ~3 veces menos.
            "--tools", "Bash,PowerShell,Read,Write,Edit,Glob,Grep,WebSearch,WebFetch",
            "--setting-sources", "local",
            "--model", MODELO, "--effort", "low",
        ]
        if reanudar:
            orden += ["--resume", reanudar]
        self.proceso = subprocess.Popen(
            orden, cwd=CARPETA_SESION, env={**os.environ, "ENABLE_TOOL_SEARCH": "false"},
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
        self.eventos = queue.Queue()
        proceso, eventos = self.proceso, self.eventos

        def leer():
            for linea in proceso.stdout:
                eventos.put(linea)
            eventos.put(None)  # el proceso terminó

        threading.Thread(target=leer, daemon=True).start()
        threading.Thread(target=lambda: proceso.stderr.read(), daemon=True).start()

    def _cerrar(self):
        if self.proceso and self.proceso.poll() is None:
            try:
                self.proceso.stdin.close()
                self.proceso.wait(timeout=3)
            except Exception:
                self.proceso.kill()
        self.proceso = None

    def nueva_conversacion(self):
        with self._candado:
            self._cerrar()
            self.sesion = None
            self._escribir_sistema()
            self._arrancar()

    def cerrar(self):
        self._cerrar()

    # ----------------------------------------------------------- responder

    def responder(self, texto, al_escribir, al_usar_herramienta):
        with self._candado:
            for intento in range(2):
                if self.proceso is None or self.proceso.poll() is not None:
                    self._arrancar(reanudar=self.sesion)
                try:
                    return self._preguntar(texto, al_escribir, al_usar_herramienta)
                except _ProcesoCaido:
                    self.proceso = None
                    if intento:
                        raise ErrorClaude(_explicar(None, "Claude Code se cerró inesperadamente."))

    def _preguntar(self, texto, al_escribir, al_usar_herramienta):
        mensaje = {"type": "user", "message": {"role": "user", "content": f"{cerebro._ahora()} {texto}"}}
        try:
            self.proceso.stdin.write(json.dumps(mensaje, ensure_ascii=False) + "\n")
            self.proceso.stdin.flush()
        except OSError:
            raise _ProcesoCaido()

        partes, nuevo_bloque = [], False
        while True:
            linea = self.eventos.get()
            if linea is None:
                if partes:
                    return "".join(partes).strip()
                raise _ProcesoCaido()
            try:
                evento = json.loads(linea)
            except json.JSONDecodeError:
                continue
            tipo = evento.get("type")
            if tipo == "stream_event":
                ev = evento.get("event", {})
                if ev.get("type") == "content_block_start" and ev.get("content_block", {}).get("type") == "text":
                    nuevo_bloque = bool(partes)
                elif ev.get("type") == "content_block_delta" and ev["delta"].get("type") == "text_delta":
                    trozo = ev["delta"]["text"]
                    if nuevo_bloque and not partes[-1].endswith((" ", "\n")):
                        trozo = " " + trozo
                    nuevo_bloque = False
                    al_escribir(trozo)
                    partes.append(trozo)
            elif tipo == "assistant":
                for bloque in evento.get("message", {}).get("content", []):
                    if bloque.get("type") == "tool_use":
                        al_usar_herramienta(bloque["name"].removeprefix(PREFIJO), bloque.get("input") or {})
            elif tipo == "result":
                self.sesion = evento.get("session_id") or self.sesion
                if evento.get("is_error"):
                    raise ErrorClaude(_explicar(evento, ""))
                return "".join(partes).strip() or (evento.get("result") or "").strip()


class _ProcesoCaido(Exception):
    pass


def _explicar(final, error):
    detalle = " ".join(str(x) for x in ((final or {}).get("result"), error) if x).strip()
    bajo = detalle.lower()
    if "login" in bajo or "log in" in bajo or "authenticat" in bajo:
        return "Claude Code no tiene la sesión iniciada. Abre una terminal, escribe claude y entra con tu cuenta."
    if "limit" in bajo:
        return "Llegaste al límite de uso de tu plan de Claude por ahora. Prueba más tarde."
    return f"Claude Code falló: {detalle[:300] or 'sin detalles'}"
