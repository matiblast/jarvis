"""Jarvis: asistente personal con voz para Windows, con Claude como cerebro.

Ejecutar con:  pythonw jarvis.py
"""
import truststore

truststore.inject_into_ssl()  # usa los certificados de Windows (necesario con el escudo web de Avast)

import queue
import threading
import tkinter as tk
import winsound
from tkinter import scrolledtext, simpledialog

import cerebro
import cerebro_claude
import clave
import datos
import herramientas
import voz

FONDO, PANEL, TEXTO, ACENTO, GRIS = "#0b1220", "#131c2e", "#d7e3ff", "#4fc3f7", "#7a879e"
FUENTE = ("Segoe UI", 11)

AVISOS_HERRAMIENTA = {
    "abrir_app": lambda e: f"abriendo {e.get('nombre', '')}",
    "abrir_web": lambda e: f"abriendo {e.get('url', '')}",
    "crear_recordatorio": lambda e: "creando recordatorio",
    "ver_recordatorios": lambda e: "revisando recordatorios",
    "ver_pantalla": lambda e: "mirando la pantalla",
    "clic": lambda e: "haciendo clic",
    "escribir": lambda e: "escribiendo",
    "teclas": lambda e: f"pulsando {e.get('combinacion', '')}",
    "musica": lambda e: f"música: {e.get('accion', '')}",
    "Bash": lambda e: "usando la terminal",
    "PowerShell": lambda e: "usando la terminal",
    "Read": lambda e: "leyendo un archivo",
    "Write": lambda e: "escribiendo un archivo",
    "Edit": lambda e: "editando un archivo",
    "WebSearch": lambda e: "buscando en internet",
    "WebFetch": lambda e: "leyendo una página web",
    "borrar_recordatorio": lambda e: "borrando recordatorio",
    "recordar": lambda e: "guardando en memoria",
    "olvidar": lambda e: "borrando de la memoria",
    "info_pc": lambda e: "mirando el estado del PC",
    "buscar_archivos": lambda e: f"buscando '{e.get('nombre', '')}'",
    "abrir_archivo": lambda e: "abriendo archivo",
}


class Ventana:
    def __init__(self):
        import ctypes
        from pathlib import Path
        # Que Windows la muestre como app propia (ícono y grupo en la barra de tareas), no como Python.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("JarvisAsistente.App")
        self.raiz = tk.Tk()
        self.raiz.title("J.A.R.V.I.S.")
        icono = Path(__file__).resolve().parent / "jarvis.ico"
        if icono.exists():
            self.raiz.iconbitmap(default=str(icono))
        self.raiz.geometry("560x680")
        self.raiz.minsize(420, 400)
        self.raiz.configure(bg=FONDO)

        self.eventos = queue.Queue()
        self.ocupado = False
        self.escuchando = False
        self.voz_activa = tk.BooleanVar(value=True)
        self.ajustes = datos.cargar("ajustes", {})
        self.despertar_activo = tk.BooleanVar(value=self.ajustes.get("despertar", True))
        self.oido = voz.Oido()
        self.boca = voz.Boca()
        self.despertador = voz.Despertador(
            self.oido,
            al_despertar=lambda: self.eventos.put(("despierto",)),
            al_oir=lambda texto: self.eventos.put(("oido", texto)),
            al_error=lambda texto: self.eventos.put(("aviso", texto)),
        )
        self.cerebro = None

        self._construir()
        self.raiz.bind("<F2>", lambda _e: self.microfono())
        self.raiz.bind("<Escape>", lambda _e: self.boca.callar())
        self.raiz.protocol("WM_DELETE_WINDOW", self.cerrar)

        herramientas.precargar_apps()
        self._conectar()
        self.raiz.after(100, self._procesar_eventos)
        self.raiz.after(1000, self._revisar_recordatorios)
        self._cambiar_despertar()

    # ------------------------------------------------------------- interfaz

    def _construir(self):
        cabecera = tk.Frame(self.raiz, bg=FONDO)
        cabecera.pack(fill="x", padx=14, pady=(12, 4))
        tk.Label(cabecera, text="J.A.R.V.I.S.", font=("Segoe UI Semibold", 18), fg=ACENTO, bg=FONDO).pack(side="left")
        self.estado = tk.Label(cabecera, text="", font=("Segoe UI", 10), fg=GRIS, bg=FONDO)
        self.estado.pack(side="right")

        self.chat = scrolledtext.ScrolledText(
            self.raiz, wrap="word", font=FUENTE, bg=PANEL, fg=TEXTO, relief="flat", padx=12, pady=10,
            insertbackground=TEXTO, state="disabled", borderwidth=0)
        self.chat.pack(fill="both", expand=True, padx=14, pady=6)
        self.chat.tag_config("tu", foreground=ACENTO, spacing1=10)
        self.chat.tag_config("jarvis", foreground=TEXTO, spacing1=10)
        self.chat.tag_config("nombre", foreground=ACENTO, font=("Segoe UI Semibold", 11))
        self.chat.tag_config("sistema", foreground=GRIS, font=("Segoe UI", 9, "italic"), spacing1=4)

        abajo = tk.Frame(self.raiz, bg=FONDO)
        abajo.pack(fill="x", padx=14, pady=(4, 6))
        self.entrada = tk.Entry(abajo, font=FUENTE, bg=PANEL, fg=TEXTO, relief="flat", insertbackground=TEXTO)
        self.entrada.pack(side="left", fill="x", expand=True, ipady=8)
        self.entrada.bind("<Return>", lambda _e: self.enviar_escrito())
        self.entrada.focus_set()
        self.boton_mic = self._boton(abajo, "🎤", self.microfono)
        self.boton_mic.pack(side="left", padx=(6, 0))
        self._boton(abajo, "➤", self.enviar_escrito).pack(side="left", padx=(6, 0))

        opciones = tk.Frame(self.raiz, bg=FONDO)
        opciones.pack(fill="x", padx=14, pady=(0, 10))
        tk.Checkbutton(opciones, text="Hablar en voz alta", variable=self.voz_activa, command=self._cambiar_voz,
                       bg=FONDO, fg=GRIS, selectcolor=PANEL, activebackground=FONDO, activeforeground=TEXTO,
                       font=("Segoe UI", 9)).pack(side="left")
        tk.Checkbutton(opciones, text="Despertar con «Jarvis»", variable=self.despertar_activo,
                       command=self._cambiar_despertar, bg=FONDO, fg=GRIS, selectcolor=PANEL, activebackground=FONDO,
                       activeforeground=TEXTO, font=("Segoe UI", 9)).pack(side="left")
        tk.Label(opciones, text="F2: micrófono · Esc: callar", font=("Segoe UI", 9), fg=GRIS, bg=FONDO).pack(side="left", padx=10)
        self._boton(opciones, "⚙ Clave", self.pedir_clave, chico=True).pack(side="right")
        self._boton(opciones, "↺ Nueva conversación", self.nueva_conversacion, chico=True).pack(side="right", padx=6)

    def _boton(self, padre, texto, accion, chico=False):
        return tk.Button(padre, text=texto, command=accion, font=("Segoe UI", 9 if chico else 12), bg=PANEL, fg=TEXTO,
                         activebackground=ACENTO, activeforeground=FONDO, relief="flat", cursor="hand2",
                         padx=8 if chico else 12, pady=2 if chico else 4)

    def _escribir(self, texto, etiqueta):
        self.chat.configure(state="normal")
        self.chat.insert("end", texto, etiqueta)
        self.chat.configure(state="disabled")
        self.chat.see("end")

    def _linea(self, quien, texto, etiqueta):
        self._escribir("\n" if self.chat.index("end-1c") != "1.0" else "", etiqueta)
        if quien:
            self._escribir(f"{quien}: ", (etiqueta, "nombre"))
        self._escribir(texto, etiqueta)

    def sistema(self, texto):
        self._linea("", texto, "sistema")

    def _poner_estado(self, texto):
        self.estado.configure(text=texto)

    def _cambiar_voz(self):
        if not self.voz_activa.get():
            self.boca.callar()

    def _cambiar_despertar(self):
        activo = self.despertar_activo.get()
        self.ajustes["despertar"] = activo
        datos.guardar("ajustes", self.ajustes)
        if not activo:
            self.despertador.apagar()
        elif voz.Despertador.disponible():
            self.despertador.encender()
        else:
            self.despertar_activo.set(False)
            self.sistema("Para despertarme con «Jarvis» falta el modelo de voz en la carpeta modelos/es.")

    def _saludo(self):
        if self.despertar_activo.get():
            return "A su servicio. Diga «Jarvis», escríbame o pulse 🎤 (o F2)."
        return "A su servicio. Escríbame o pulse 🎤 (o F2) para hablarme."

    # --------------------------------------------------------------- clave

    def _conectar(self):
        guardada = clave.leer()
        if guardada or clave.hay_credenciales_del_sistema():
            self.cerebro = cerebro.Cerebro(guardada)
            self._linea("Jarvis", self._saludo(), "jarvis")
        elif cerebro_claude.ruta_claude():
            # Sin clave de API: usa Claude Code con el plan de Claude del usuario.
            self.cerebro = cerebro_claude.CerebroClaude()
            self.sistema("Usando tu plan de Claude (a través de Claude Code), sin clave de API.")
            self._linea("Jarvis", self._saludo(), "jarvis")
        else:
            self.sistema("No encontré Claude Code ni una clave de API. Instala Claude Code o pon una clave con ⚙ Clave.")

    def pedir_clave(self):
        texto = simpledialog.askstring(
            "Clave de API",
            "Pega tu clave de API de Anthropic (empieza con sk-ant-).\n"
            "Se guarda cifrada con tu cuenta de Windows, solo para Jarvis.",
            parent=self.raiz, show="•")
        if not texto:
            return
        texto = texto.strip()
        if not texto.startswith("sk-ant-"):
            self.sistema("Eso no parece una clave de Anthropic (debe empezar con sk-ant-).")
            return
        clave.guardar(texto)
        self.cerebro = cerebro.Cerebro(texto)
        self.sistema("Clave guardada.")
        self._linea("Jarvis", self._saludo(), "jarvis")

    # -------------------------------------------------------------- pedidos

    def enviar_escrito(self):
        texto = self.entrada.get().strip()
        if texto:
            self.entrada.delete(0, "end")
            self.enviar(texto)

    def enviar(self, texto):
        if self.ocupado:
            self.sistema("Espera a que termine de responder.")
            return
        if self.cerebro is None:
            self.pedir_clave()
            return
        if self.voz_activa.get():
            self.boca.empezar()  # va diciendo cada frase apenas llega
        else:
            self.boca.callar()
        self.ocupado = True
        self._linea("Tú", texto, "tu")
        self._linea("Jarvis", "", "jarvis")
        self._poner_estado("Pensando…")
        threading.Thread(target=self._trabajar, args=(texto,), daemon=True).start()

    def _trabajar(self, texto):
        try:
            final = self.cerebro.responder(
                texto,
                al_escribir=lambda t: self.eventos.put(("texto", t)),
                al_usar_herramienta=lambda n, e: self.eventos.put(("herramienta", n, e)),
            )
            self.eventos.put(("fin", final))
        except Exception as error:
            if isinstance(error, cerebro_claude.ErrorClaude):
                self.eventos.put(("error", str(error)))
            else:
                self.eventos.put(("error", cerebro.explicar_error(error)))

    def nueva_conversacion(self):
        if self.ocupado:
            return
        if self.cerebro:
            self.cerebro.nueva_conversacion()
        self.boca.callar()
        self.chat.configure(state="normal")
        self.chat.delete("1.0", "end")
        self.chat.configure(state="disabled")
        self._linea("Jarvis", "Conversación nueva. Sigo recordando lo que me pediste guardar.", "jarvis")

    # ----------------------------------------------------------- micrófono

    def microfono(self):
        if self.escuchando:
            self.oido.detener()
            return
        if self.ocupado:
            return
        self.boca.callar()
        self.despertador.pausar()
        self._marcar_escuchando()
        threading.Thread(target=self._escuchar, daemon=True).start()

    def _marcar_escuchando(self):
        self.escuchando = True
        self.boton_mic.configure(bg="#c62828")
        self._poner_estado("Escuchando…")

    def _despertar(self):
        """Se dijo «Jarvis»: el despertador ya está grabando el pedido."""
        self.boca.callar()
        winsound.PlaySound("SystemAsterisk", winsound.SND_ALIAS | winsound.SND_ASYNC)
        if self.raiz.state() == "iconic":
            self.raiz.deiconify()
        self.raiz.lift()
        self.raiz.attributes("-topmost", True)
        self.raiz.after(300, lambda: self.raiz.attributes("-topmost", False))
        self._marcar_escuchando()

    def _escuchar(self):
        try:
            self.eventos.put(("oido", self.oido.escuchar()))
        except Exception as error:
            self.eventos.put(("oido_error", str(error)))

    # -------------------------------------------------------------- eventos

    def _procesar_eventos(self):
        try:
            while True:
                evento = self.eventos.get_nowait()
                tipo = evento[0]
                if tipo == "texto":
                    self._escribir(evento[1], "jarvis")
                    if self.voz_activa.get():
                        self.boca.agregar(evento[1])
                elif tipo == "herramienta":
                    aviso = AVISOS_HERRAMIENTA.get(evento[1], lambda e: evento[1])(evento[2] or {})
                    self._poner_estado(f"⚙ {aviso}…")
                elif tipo == "fin":
                    self.ocupado = False
                    self._poner_estado("")
                    self.boca.terminar()
                elif tipo == "error":
                    self.boca.terminar()
                    self.ocupado = False
                    self._poner_estado("")
                    self.sistema(evento[1])
                elif tipo == "despierto":
                    self._despertar()
                elif tipo == "aviso":
                    self.sistema(evento[1])
                elif tipo in ("oido", "oido_error"):
                    self.escuchando = False
                    self.despertador.reanudar()
                    self.boton_mic.configure(bg=PANEL)
                    self._poner_estado("")
                    if tipo == "oido_error":
                        self.sistema(f"Problema con el micrófono: {evento[1]}")
                    elif evento[1]:
                        self.enviar(evento[1])
                    else:
                        self.sistema("No te escuché. Intenta de nuevo.")
        except queue.Empty:
            pass
        self.raiz.after(50, self._procesar_eventos)

    # -------------------------------------------------------- recordatorios

    def _revisar_recordatorios(self):
        try:
            for r in herramientas.recordatorios_vencidos():
                self._avisar(r["mensaje"])
        except Exception as error:
            self.sistema(f"No pude revisar los recordatorios: {error}")
        self.raiz.after(1000, self._revisar_recordatorios)

    def _avisar(self, mensaje):
        winsound.PlaySound("SystemExclamation", winsound.SND_ALIAS | winsound.SND_ASYNC)
        self._linea("⏰ Recordatorio", mensaje, "jarvis")
        if self.voz_activa.get():
            self.boca.hablar(f"Recordatorio: {mensaje}")
        aviso = tk.Toplevel(self.raiz, bg=FONDO, padx=24, pady=18)
        aviso.title("Recordatorio de Jarvis")
        aviso.attributes("-topmost", True)
        tk.Label(aviso, text="⏰ Recordatorio", font=("Segoe UI Semibold", 13), fg=ACENTO, bg=FONDO).pack()
        tk.Label(aviso, text=mensaje, font=("Segoe UI", 12), fg=TEXTO, bg=FONDO, wraplength=360).pack(pady=10)
        self._boton(aviso, "Listo", aviso.destroy).pack()
        aviso.focus_force()

    def cerrar(self):
        self.boca.callar()
        if hasattr(self.cerebro, "cerrar"):
            self.cerebro.cerrar()
        self.oido.detener()
        self.despertador.apagar()
        self.raiz.destroy()

    def iniciar(self):
        self.raiz.mainloop()


def ya_abierto():
    """Si ya hay un Jarvis corriendo, lo trae al frente y devuelve True (evita dos escuchando a la vez)."""
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32 = ctypes.windll.user32
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    global _MUTEX  # se mantiene vivo mientras corre el programa
    _MUTEX = kernel32.CreateMutexW(None, False, r"Local\JarvisAsistente")
    if ctypes.get_last_error() != 183:  # ERROR_ALREADY_EXISTS
        return False
    ventana = user32.FindWindowW(None, "J.A.R.V.I.S.")
    if ventana:
        user32.ShowWindow(ventana, 9)  # SW_RESTORE
        user32.SetForegroundWindow(ventana)
    return True


if __name__ == "__main__":
    import sys
    if not ya_abierto():
        app = Ventana()
        if "--minimizado" in sys.argv:
            app.raiz.iconify()
        app.iniciar()
