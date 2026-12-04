"""El cerebro de Jarvis: conversa con Claude y ejecuta sus herramientas."""
import datetime as dt

import anthropic

import herramientas

MODELO = "claude-opus-5-5"
MAX_VUELTAS = 10  # tope de idas y vueltas con herramientas por cada pedido

INSTRUCCIONES = """Eres Jarvis, el asistente personal del usuario en su PC con Windows. Tienes la \
personalidad del mayordomo digital de las películas: educado, eficaz, con un toque de humor seco.

Tus respuestas se leen en voz alta, así que:
- Sé breve: normalmente una a tres frases.
- Nada de markdown, listas, tablas ni emojis, salvo que te pidan algo largo como un texto o un plan.
- Responde en el idioma en que te hablen.

Cómo actuar:
- Si te piden hacer algo que tus herramientas permiten (abrir apps o webs, recordatorios, info del PC, \
buscar o abrir archivos), hazlo directamente, sin pedir confirmación, y luego confirma en pocas palabras.
- Para el clima, noticias o cualquier dato actual, usa la búsqueda web.
- Cuando el usuario te cuente algo duradero sobre sí mismo (su nombre, gustos, proyectos, gente importante) \
o te pida recordar algo, guárdalo con la herramienta 'recordar'. No guardes cosas pasajeras.
- Cada mensaje del usuario empieza con la fecha y hora actual entre corchetes; úsala para calcular \
recordatorios. No la repitas salvo que te pregunten la hora.
- El reconocimiento de voz a veces se equivoca; si una frase no tiene sentido, interpreta lo más probable."""

BUSQUEDA_WEB = {"type": "web_search_20260209", "name": "web_search", "max_uses": 3}

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]


def _ahora():
    a = dt.datetime.now()
    return f"[{DIAS[a.weekday()]} {a.day} de {MESES[a.month - 1]} de {a.year}, {a:%H:%M} — {a.isoformat(timespec='minutes')}]"


def _limpiar_fallback(bloques):
    """Si otro modelo continuó a mitad de la respuesta, quita lo que no se puede reenviar antes del cambio."""
    ultimo = max((i for i, b in enumerate(bloques) if b.type == "fallback"), default=-1)
    if ultimo < 0:
        return bloques
    con_resultado = {getattr(b, "tool_use_id", None) for b in bloques[:ultimo] if b.type.endswith("_tool_result")}
    limpios = []
    for i, b in enumerate(bloques):
        if i < ultimo:
            if b.type == "server_tool_use" and b.id not in con_resultado:
                continue
            if b.type not in ("text", "server_tool_use") and not b.type.endswith("_tool_result"):
                continue
        limpios.append(b)
    return limpios


class Cerebro:
    def __init__(self, clave_api=None):
        self.cliente = anthropic.Anthropic(api_key=clave_api) if clave_api else anthropic.Anthropic()
        self.nueva_conversacion()

    def nueva_conversacion(self):
        # Las instrucciones (con la memoria) se fijan al empezar cada conversación: cambiarlas a mitad
        # rompería la caché y el historial. Lo que se guarda ahora ya queda visible en esta conversación.
        self.mensajes = []
        self.sistema = self._sistema()

    def _sistema(self):
        recuerdos = herramientas.recuerdos()
        if not recuerdos:
            return INSTRUCCIONES
        lista = "\n".join(f"#{r['id']}: {r['dato']}" for r in recuerdos)
        return f"{INSTRUCCIONES}\n\nLo que recuerdas del usuario (puedes borrar con 'olvidar'):\n{lista}"

    def responder(self, texto, al_escribir, al_usar_herramienta):
        """Envía el pedido y devuelve la respuesta completa. Llama a al_escribir con cada trozo de texto."""
        inicio = len(self.mensajes)
        self.mensajes.append({"role": "user", "content": f"{_ahora()} {texto}"})
        respuesta_total, fallos_json = [], 0
        try:
            for _ in range(MAX_VUELTAS):
                try:
                    with self.cliente.beta.messages.stream(
                        model=MODELO,
                        max_tokens=16000,
                        system=self.sistema,
                        tools=herramientas.HERRAMIENTAS + [BUSQUEDA_WEB],
                        messages=self.mensajes,
                        output_config={"effort": "low"},
                        cache_control={"type": "ephemeral"},
                        betas=["server-side-fallback-2026-07-01"],
                        fallbacks="default",
                    ) as flujo:
                        for evento in flujo:
                            if evento.type == "text":
                                al_escribir(evento.text)
                                respuesta_total.append(evento.text)
                        mensaje = flujo.get_final_message()
                    fallos_json = 0
                except ValueError:
                    # El SDK recibió JSON imposible de leer en una herramienta: se repite la vuelta.
                    fallos_json += 1
                    if fallos_json > 2:
                        raise
                    continue

                contenido = _limpiar_fallback(list(mensaje.content))
                self.mensajes.append({"role": "assistant", "content": contenido})

                if mensaje.stop_reason == "pause_turn":
                    continue
                if mensaje.stop_reason == "refusal":
                    aviso = "Lo siento, con eso no puedo ayudarte."
                    al_escribir(aviso)
                    respuesta_total.append(aviso)
                    break
                usos = [b for b in contenido if b.type == "tool_use"]
                if not usos:
                    break

                resultados = []
                for uso in usos:
                    if mensaje.stop_reason == "max_tokens":
                        salida, error = "La entrada llegó cortada; inténtalo de nuevo.", True
                    else:
                        al_usar_herramienta(uso.name, uso.input)
                        salida, error = herramientas.ejecutar(uso.name, uso.input)
                    resultados.append({"type": "tool_result", "tool_use_id": uso.id,
                                       "content": salida, "is_error": error})
                self.mensajes.append({"role": "user", "content": resultados})
                if respuesta_total and not respuesta_total[-1].endswith((" ", "\n")):
                    al_escribir(" ")
                    respuesta_total.append(" ")
        except Exception:
            # Si algo falla, deja la conversación como estaba antes de este pedido.
            del self.mensajes[inicio:]
            raise
        return "".join(respuesta_total).strip()


def explicar_error(error):
    if isinstance(error, anthropic.AuthenticationError):
        return "Tu clave de API no es válida. Revísala con el botón ⚙ Clave."
    if isinstance(error, anthropic.PermissionDeniedError):
        return "La clave no tiene permiso para usar este modelo."
    if isinstance(error, anthropic.RateLimitError):
        return "Estoy recibiendo demasiados pedidos; espera un momento."
    if isinstance(error, anthropic.BadRequestError) and "credit balance" in str(error).lower():
        return "Tu cuenta de Anthropic no tiene saldo. Carga créditos en platform.claude.com, en Billing."
    if isinstance(error, anthropic.APIStatusError):
        return f"Error del servidor de Claude ({error.status_code}): {error.message}"
    if isinstance(error, anthropic.APIConnectionError):
        return "No pude conectarme con Claude. ¿Hay internet?"
    return f"Error inesperado: {error}"
