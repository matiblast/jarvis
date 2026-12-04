"""Guardado simple en archivos JSON dentro de la carpeta datos/."""
import json
import threading
from pathlib import Path

CARPETA = Path(__file__).resolve().parent / "datos"
CARPETA.mkdir(exist_ok=True)
_candado = threading.Lock()


def cargar(nombre, por_defecto):
    ruta = CARPETA / f"{nombre}.json"
    with _candado:
        try:
            return json.loads(ruta.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return por_defecto


def guardar(nombre, valor):
    ruta = CARPETA / f"{nombre}.json"
    with _candado:
        temporal = ruta.with_suffix(".tmp")
        temporal.write_text(json.dumps(valor, ensure_ascii=False, indent=2), encoding="utf-8")
        temporal.replace(ruta)
