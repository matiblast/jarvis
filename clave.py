"""Guarda la clave de API cifrada con la cuenta de Windows (DPAPI), solo para Jarvis.

No se usa la variable ANTHROPIC_API_KEY del sistema para que no afecte a otros programas
(por ejemplo, Claude Code cambiaría a cobrar por API si la encuentra).
"""
import ctypes
import ctypes.wintypes as wt
import os
from pathlib import Path

import datos

ARCHIVO = datos.CARPETA / "clave.bin"


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _a_blob(datos_bytes):
    buffer = ctypes.create_string_buffer(datos_bytes, len(datos_bytes))
    return _Blob(len(datos_bytes), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), buffer


def _de_blob(blob):
    resultado = ctypes.string_at(blob.pbData, blob.cbData)
    ctypes.windll.kernel32.LocalFree(blob.pbData)
    return resultado


def _cifrar(texto):
    entrada, _buf = _a_blob(texto.encode("utf-8"))
    salida = _Blob()
    if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(entrada), "Jarvis", None, None, None, 0,
                                                  ctypes.byref(salida)):
        raise OSError("No se pudo cifrar la clave")
    return _de_blob(salida)


def _descifrar(cifrado):
    entrada, _buf = _a_blob(cifrado)
    salida = _Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(entrada), None, None, None, None, 0,
                                                    ctypes.byref(salida)):
        raise OSError("No se pudo descifrar la clave")
    return _de_blob(salida).decode("utf-8")


def guardar(clave):
    ARCHIVO.write_bytes(_cifrar(clave.strip()))


def leer():
    """La clave guardada para Jarvis, o None."""
    try:
        return _descifrar(ARCHIVO.read_bytes())
    except (FileNotFoundError, OSError, UnicodeDecodeError):
        return None


def hay_credenciales_del_sistema():
    """ANTHROPIC_API_KEY ya definida, o una sesión de `ant auth login`."""
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    appdata = os.environ.get("APPDATA")
    return bool(appdata) and (Path(appdata) / "Anthropic" / "credentials" / "default.json").exists()
