"""Escuchar por el micrófono (reconocimiento de Google) y hablar con voz neuronal (o la de Windows)."""
import ctypes
import re
import subprocess
import tempfile
import threading
from pathlib import Path

import numpy as np
import sounddevice as sd
import speech_recognition as sr

SIN_VENTANA = subprocess.CREATE_NO_WINDOW
SCRIPT_VOZ = Path(__file__).resolve().parent / "voz.ps1"
FRECUENCIA = 16000
BLOQUE = FRECUENCIA // 10  # 0.1 s


def idioma_windows():
    """Ej.: 'es-AR'. Se usa para el reconocimiento de voz."""
    buffer = ctypes.create_unicode_buffer(85)
    if ctypes.windll.kernel32.GetUserDefaultLocaleName(buffer, 85):
        return buffer.value
    return "es-ES"


# ------------------------------------------------------------------ escuchar

class Oido:
    def __init__(self):
        self.idioma = idioma_windows()
        self._parar = threading.Event()
        self.reconocedor = sr.Recognizer()

    def detener(self):
        self._parar.set()

    def escuchar(self, max_segundos=15, espera_inicio=7, silencio_final=1.2):
        """Graba hasta que dejes de hablar. Devuelve el texto, o None si no se oyó nada."""
        self._parar.clear()
        with sd.InputStream(samplerate=FRECUENCIA, channels=1, dtype="int16", blocksize=BLOQUE) as entrada:
            return self.grabar(entrada, max_segundos, espera_inicio, silencio_final)

    def grabar(self, entrada, max_segundos=15, espera_inicio=7, silencio_final=1.2,
               ruido_previo=None, audio_previo=()):
        """Graba de un micrófono ya abierto y reconoce el texto (o None).

        audio_previo: trozos ya grabados que se anteponen (p. ej. el "Jarvis, ..." recién dicho).
        """
        trozos, ruido, hablando, silencio, total = list(audio_previo), [], False, 0.0, 0.0
        if ruido_previo is not None:
            ruido.append(ruido_previo)
        while not self._parar.is_set() and total < max_segundos:
            datos, _ = entrada.read(BLOQUE)
            total += 0.1
            nivel = _nivel(datos)
            trozos.append(datos.copy())
            if not ruido and total <= 0.3:  # mide el ruido de fondo
                ruido.append(nivel)
                continue
            umbral = max(np.mean(ruido) * 2.5, 300)
            if nivel > umbral:
                hablando, silencio = True, 0.0
            elif hablando:
                silencio += 0.1
                if silencio >= silencio_final:
                    break
            elif total > espera_inicio:
                return None
        if not hablando:
            return None
        audio = sr.AudioData(np.concatenate(trozos).tobytes(), FRECUENCIA, 2)
        try:
            return self.reconocedor.recognize_google(audio, language=self.idioma)
        except sr.UnknownValueError:
            return None


def _nivel(datos):
    return float(np.sqrt(np.mean(datos.astype(np.float32) ** 2)))


# ------------------------------------------------------ palabra de activación

MODELO_DESPERTAR = Path(__file__).resolve().parent / "modelos" / "es"
# Palabras parecidas que compiten con "jarvis" para que no se active con cualquier cosa.
_GRAMATICA = ["jarvis", "jardín", "jarra", "marvin", "carlos", "martes", "harvard", "service",
              "arbitro", "parvis", "jabón", "chavos", "jamás", "nervios", "garbo", "jarabe", "tarvis", "[unk]"]
SEGUIDOS_PARA_DESPERTAR = 3


class Despertador:
    """Escucha continua y liviana (sin internet) hasta oír "Jarvis"; luego graba el pedido.

    al_despertar() se llama al oír la palabra; al_oir(texto o None) con el pedido reconocido.
    """

    def __init__(self, oido, al_despertar, al_oir, al_error):
        self.oido = oido
        self.al_despertar, self.al_oir, self.al_error = al_despertar, al_oir, al_error
        self._activo = threading.Event()   # encendido por el usuario
        self._pausa = threading.Event()    # mientras se usa el micrófono a mano
        self._hilo = None

    @staticmethod
    def disponible():
        try:
            import vosk  # noqa: F401
        except ImportError:
            return False
        return MODELO_DESPERTAR.exists()

    def encender(self):
        self._activo.set()
        if not (self._hilo and self._hilo.is_alive()):
            self._hilo = threading.Thread(target=self._bucle, daemon=True)
            self._hilo.start()

    def apagar(self):
        self._activo.clear()

    def pausar(self):
        self._pausa.set()

    def reanudar(self):
        self._pausa.clear()

    def _bucle(self):
        import json
        import vosk
        vosk.SetLogLevel(-1)
        try:
            modelo = vosk.Model(str(MODELO_DESPERTAR))
        except Exception as error:
            self.al_error(f"No pude cargar el modelo de voz: {error}")
            return
        gramatica = json.dumps(_GRAMATICA)
        while True:
            if not self._activo.is_set() or self._pausa.is_set():
                threading.Event().wait(0.2)
                continue
            try:
                self._escuchar(vosk.KaldiRecognizer(modelo, FRECUENCIA, gramatica))
            except Exception as error:
                self.al_error(f"El micrófono falló ({error}). Reintento en 5 s.")
                threading.Event().wait(5)

    def _escuchar(self, reconocedor):
        import json
        ruido, seguidos, recientes = [], 0, []
        with sd.InputStream(samplerate=FRECUENCIA, channels=1, dtype="int16", blocksize=BLOQUE) as entrada:
            while self._activo.is_set() and not self._pausa.is_set():
                datos, _ = entrada.read(BLOQUE)
                nivel = _nivel(datos)
                recientes = (recientes + [datos.copy()])[-15:]  # últimos 1,5 s
                if reconocedor.AcceptWaveform(datos.tobytes()):
                    texto = json.loads(reconocedor.Result()).get("text", "")
                else:
                    texto = json.loads(reconocedor.PartialResult()).get("partial", "")
                palabras = texto.split()
                # Debe oírse "jarvis" como última palabra durante 0,3 s seguidos (evita falsas alarmas).
                seguidos = seguidos + 1 if palabras and palabras[-1] == "jarvis" else 0
                if seguidos < SEGUIDOS_PARA_DESPERTAR:
                    if not palabras:
                        ruido = (ruido + [nivel])[-30:]  # ruido de fondo de los últimos 3 s
                    continue
                reconocedor.Reset()
                self.al_despertar()
                ruido_fondo = float(np.percentile(ruido, 30)) if ruido else None
                self.oido._parar.clear()
                pedido = self.oido.grabar(entrada, espera_inicio=5, ruido_previo=ruido_fondo,
                                          audio_previo=recientes)
                self.al_oir(_sin_nombre(pedido))
                return  # reabre el micrófono limpio


def _sin_nombre(texto):
    """Quita un "Jarvis" al principio, si Google lo incluyó."""
    if not texto:
        return texto
    return re.sub(r"^\W*((oye|hey|ey|hola)\W+)?[jyhgc]h?ar[bv]i[sz]+\b\W*", "", texto, flags=re.I).strip() or None


# -------------------------------------------------------------------- hablar

_ES = {"el", "la", "de", "que", "y", "es", "en", "un", "una", "por", "para", "con", "los", "las", "tu", "te"}
_EN = {"the", "and", "is", "you", "to", "of", "it", "your", "for", "with", "are", "this", "that"}


def _limpiar(texto):
    texto = re.sub(r"https?://\S+", "el enlace", texto)
    texto = re.sub(r"[*#`_>|~]", "", texto)
    return re.sub(r"\s+", " ", texto).strip()


def _cultura(texto):
    palabras = re.findall(r"[a-záéíóúñ]+", texto.lower())
    return "en" if sum(p in _EN for p in palabras) > sum(p in _ES for p in palabras) else "es"


# Voz neuronal de Microsoft (gratis, por internet). Si falla, se usa la voz de Windows.
# Una voz nativa por idioma (así no hay acento extranjero).
VOCES_NEURONALES = {"es": "es-ES-AlvaroNeural", "en": "en-GB-RyanNeural"}  # elegida por el usuario: Álvaro (España)
TONO, VELOCIDAD = "+0Hz", "+5%"
_mci = ctypes.windll.winmm.mciSendStringW


def _mci_cmd(orden):
    respuesta = ctypes.create_unicode_buffer(128)
    _mci(orden, respuesta, 128, None)
    return respuesta.value


_FIN_FRASE = re.compile(r"(?<=[.!?…;:])\s+|\n+")


class Boca:
    """Habla con voz neuronal. Puede hablar de a frases mientras el texto va llegando:
    empezar() → agregar(trozo)... → terminar(). hablar(texto) hace las tres cosas juntas."""

    def __init__(self):
        self._proceso = None
        self._candado = threading.Lock()
        self._turno = 0  # cada vez que habla o calla sube; los hilos viejos se detienen solos
        self._textos = None
        self._pendiente = ""
        self._enviados = 0
        self.voces = dict(VOCES_NEURONALES)

    def callar(self):
        with self._candado:
            self._turno += 1
            if self._proceso and self._proceso.poll() is None:
                self._proceso.kill()
            self._proceso = None
            if self._textos is not None:
                self._textos.put(None)
            self._textos = None

    def hablar(self, texto):
        self.empezar()
        self.agregar(texto)
        self.terminar()

    def empezar(self):
        import queue
        self.callar()
        self._textos = queue.Queue()
        self._pendiente, self._enviados = "", 0
        threading.Thread(target=self._hablar_neuronal, args=(self._turno, self._textos), daemon=True).start()

    def agregar(self, trozo):
        if self._textos is None:
            return
        self._pendiente += trozo
        partes = _FIN_FRASE.split(self._pendiente)
        if len(partes) < 2:
            # Primera frase larga: empieza a decirla desde una coma para no esperar al punto.
            coma = self._pendiente.rfind(", ")
            if self._enviados == 0 and len(self._pendiente) >= 45 and coma >= 20:
                self._textos.put(_limpiar(self._pendiente[:coma + 1]))
                self._enviados += 1
                self._pendiente = self._pendiente[coma + 2:]
            return
        completas = _limpiar(" ".join(partes[:-1]))
        minimo = 12 if self._enviados == 0 else 70  # la primera frase sale enseguida; luego trozos más largos
        if len(completas) >= minimo:
            self._textos.put(completas)
            self._enviados += 1
            self._pendiente = partes[-1]

    def terminar(self):
        if self._textos is None:
            return
        resto = _limpiar(self._pendiente)
        if resto:
            self._textos.put(resto)
        self._textos.put(None)
        self._textos, self._pendiente = None, ""

    def _vigente(self, turno):
        return self._turno == turno

    def _hablar_neuronal(self, turno, textos):
        import asyncio
        import queue
        try:
            import edge_tts
        except ImportError:
            edge_tts = None
        cola = queue.Queue()

        def sintetizar():
            numero = 0
            while True:
                trozo = textos.get()
                if trozo is None or not self._vigente(turno):
                    break
                if edge_tts is None:
                    cola.put((trozo, None))
                    continue
                numero += 1
                ruta = Path(tempfile.gettempdir()) / f"jarvis_{turno}_{numero}.mp3"
                try:
                    voz = self.voces.get(_cultura(trozo), self.voces["es"])
                    asyncio.run(edge_tts.Communicate(trozo, voz, rate=VELOCIDAD, pitch=TONO).save(str(ruta)))
                    cola.put((trozo, ruta))
                except Exception:
                    cola.put((trozo, None))  # sin internet u otro problema: este trozo con la voz de Windows
            cola.put(None)

        threading.Thread(target=sintetizar, daemon=True).start()
        while True:
            elemento = cola.get()
            if elemento is None or not self._vigente(turno):
                break
            trozo, ruta = elemento
            if ruta is None:
                self._hablar_windows(trozo, turno, esperar=True)
            elif self._reproducir(ruta, turno) is False:
                self._hablar_windows(trozo, turno, esperar=True)

    def _reproducir(self, ruta, turno):
        alias = f"jarvis{turno}"
        try:
            if _mci(f'open "{ruta}" type mpegvideo alias {alias}', None, 0, None) != 0:
                return False
            _mci_cmd(f"play {alias}")
            while self._vigente(turno) and _mci_cmd(f"status {alias} mode") == "playing":
                threading.Event().wait(0.05)
        finally:
            _mci_cmd(f"stop {alias}")
            _mci_cmd(f"close {alias}")
            try:
                ruta.unlink()
            except OSError:
                pass

    def _hablar_windows(self, texto, turno, esperar=False):
        with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8", delete=False) as f:
            f.write(texto)
        with self._candado:
            if not self._vigente(turno):
                return
            self._proceso = subprocess.Popen(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT_VOZ),
                 f.name, _cultura(texto)],
                creationflags=SIN_VENTANA,
            )
            proceso = self._proceso
        if esperar:
            proceso.wait()
