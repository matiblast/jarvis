# J.A.R.V.I.S.

Asistente personal con voz para Windows, con Claude como cerebro. Le hablas, te responde en voz alta y puede manejar tu PC.

## Qué hace

- **Se despierta al decir «Jarvis»**: escucha continua liviana y sin internet (Vosk, ~0,2 % de CPU). También puedes pulsar 🎤 o F2, o escribirle.
- **Habla con voz humana**: voces neuronales de Microsoft (edge-tts), gratis y sin clave. Empieza a hablar con la primera frase mientras piensa el resto. Sin internet usa la voz de Windows.
- **Control total del PC**: ve la pantalla, hace clic, escribe, usa atajos, la terminal y los archivos. Antes de algo irreversible (borrar, desinstalar, enviar, pagar) pregunta.
- **Música**: play, pausa, siguiente y volumen en Spotify, YouTube o cualquier reproductor.
- **Apps y webs**: abre cualquier app instalada o página web.
- **Recordatorios y alarmas** con aviso en ventana y en voz.
- **Memoria**: recuerda lo que le pidas entre conversaciones.
- **Búsqueda web** para clima, noticias y datos actuales.

## Cerebro: dos opciones

| | Cómo | Costo |
|---|---|---|
| **Claude Code** (por defecto) | Usa tu plan de Claude a través de [Claude Code](https://claude.com/claude-code), que debe estar instalado y con sesión iniciada. Queda abierto en segundo plano y responde en ~1 s. | Sin costo extra: gasta del límite de tu plan. |
| **API de Anthropic** | Pega una clave `sk-ant-…` con el botón ⚙ Clave. Se guarda cifrada con tu cuenta de Windows (DPAPI). | Pago por uso. |

Si hay una clave guardada se usa la API; si no, Claude Code.

## Instalación

Requisitos: Windows 10/11, Python 3.12 o más nuevo y, para usarlo sin API, Claude Code con sesión iniciada.

```
git clone https://github.com/matiblast/jarvis.git
cd jarvis
python instalar.py
```

El instalador instala las dependencias, descarga el modelo de voz (~40 MB) y crea accesos directos en el menú Inicio, el escritorio y el inicio de Windows (Jarvis arranca minimizado y escuchando). Para que no arranque con Windows: `python instalar.py --sin-inicio`.

## Uso

- Di **«Jarvis»** y tu pedido, todo seguido o con una pausa: «Jarvis, abre Spotify», «Jarvis, recuérdame en 20 minutos sacar la pizza».
- **F2** o 🎤: hablarle sin decir su nombre. **Esc**: que se calle.
- **↺ Nueva conversación**: empieza de cero (gasta menos tokens que una conversación larga).

## Archivos

| Archivo | Qué es |
|---|---|
| `jarvis.py` | La ventana (tkinter), arranque y una sola instancia |
| `cerebro_claude.py` | Cerebro con Claude Code (proceso persistente, stream-json) |
| `cerebro.py` | Cerebro con la API de Anthropic |
| `servidor_mcp.py` | Servidor MCP que le da a Claude Code las herramientas de Jarvis |
| `herramientas.py` | Apps, webs, recordatorios, memoria, info del PC, archivos |
| `control_pc.py` | Pantalla, mouse, teclado y música |
| `voz.py` / `voz.ps1` | Oír (Google), palabra de activación (Vosk) y hablar (edge-tts / SAPI) |
| `clave.py` | Guarda la clave de API cifrada |
| `instalar.py` | Instalador |

Los datos personales (memoria, recordatorios, clave, sesiones) quedan en `datos/`, que no se sube al repositorio.

## Notas

- Si un antivirus revisa las conexiones HTTPS (por ejemplo Avast), Jarvis usa los certificados de Windows con `truststore`.
- El acceso total al PC es a propósito: Jarvis ejecuta acciones sin pedir permiso salvo las irreversibles. Úsalo solo en tu propio PC.
