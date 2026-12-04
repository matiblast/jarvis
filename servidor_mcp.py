"""Servidor MCP (stdio) con las herramientas de Jarvis, para que Claude Code pueda usarlas.

Claude Code lo arranca solo; no hace falta ejecutarlo a mano.
"""
import io
import json
import sys

import control_pc
import herramientas

_SALIDA = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", newline="\n")
sys.stdout = sys.stderr  # cualquier print accidental no debe ensuciar el protocolo


def _enviar(mensaje):
    _SALIDA.write(json.dumps(mensaje, ensure_ascii=False) + "\n")
    _SALIDA.flush()


def _herramientas_mcp():
    return [{"name": h["name"], "description": h["description"], "inputSchema": h["input_schema"]}
            for h in herramientas.HERRAMIENTAS + control_pc.HERRAMIENTAS]


def _atender(metodo, params):
    if metodo == "initialize":
        return {
            "protocolVersion": params.get("protocolVersion", "2025-06-18"),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "jarvis", "version": "1.0"},
        }
    if metodo == "ping":
        return {}
    if metodo == "tools/list":
        return {"tools": _herramientas_mcp()}
    if metodo == "tools/call" and params.get("name") in control_pc.FUNCIONES:
        contenido, error = control_pc.ejecutar(params["name"], params.get("arguments") or {})
        return {"content": contenido, "isError": error}
    if metodo == "tools/call":
        texto, error = herramientas.ejecutar(params.get("name", ""), params.get("arguments") or {})
        return {"content": [{"type": "text", "text": texto}], "isError": error}
    raise LookupError(metodo)


def main():
    herramientas.precargar_apps()
    entrada = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8")
    for linea in entrada:
        if not linea.strip():
            continue
        try:
            mensaje = json.loads(linea)
        except json.JSONDecodeError:
            continue
        if "id" not in mensaje:  # notificación: no lleva respuesta
            continue
        try:
            _enviar({"jsonrpc": "2.0", "id": mensaje["id"],
                     "result": _atender(mensaje.get("method"), mensaje.get("params") or {})})
        except LookupError:
            _enviar({"jsonrpc": "2.0", "id": mensaje["id"],
                     "error": {"code": -32601, "message": f"Método desconocido: {mensaje.get('method')}"}})
        except Exception as error:
            _enviar({"jsonrpc": "2.0", "id": mensaje["id"], "error": {"code": -32603, "message": str(error)}})


if __name__ == "__main__":
    main()
