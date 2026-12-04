"""Instala Jarvis en este PC: dependencias, modelo de voz para "Jarvis" y accesos directos.

Uso:  python instalar.py            (instala todo)
      python instalar.py --sin-inicio   (no lo arranca con Windows)
"""
import io
import os
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
MODELO_URL = "https://alphacephei.com/vosk/models/vosk-model-small-es-0.42.zip"
MODELO = CARPETA / "modelos" / "es"
APP_ID = "JarvisAsistente.App"  # igual que en jarvis.py, para que la barra de tareas los agrupe


def paso(texto):
    print(f"\n==> {texto}")


def dependencias():
    paso("Instalando dependencias de Python")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", str(CARPETA / "requirements.txt")])


def modelo_voz():
    if MODELO.exists():
        paso("El modelo de voz ya está descargado")
        return
    paso("Descargando el modelo de voz para despertar con «Jarvis» (~40 MB)")
    try:
        import truststore
        truststore.inject_into_ssl()  # usa los certificados de Windows (antivirus que revisan HTTPS)
    except ImportError:
        pass
    with urllib.request.urlopen(MODELO_URL) as respuesta:
        datos = respuesta.read()
    with zipfile.ZipFile(io.BytesIO(datos)) as archivo:
        archivo.extractall(CARPETA / "modelos")
    (CARPETA / "modelos" / "vosk-model-small-es-0.42").rename(MODELO)


def accesos(con_inicio=True):
    paso("Creando accesos directos (menú Inicio, escritorio" + (", inicio de Windows)" if con_inicio else ")"))
    import pythoncom
    from win32com.propsys import propsys, pscon
    from win32com.shell import shell, shellcon

    pythonw = Path(sys.executable).with_name("pythonw.exe")
    script = f'"{CARPETA / "jarvis.py"}"'

    def crear(ruta, argumentos):
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                          shell.IID_IShellLink)
        link.SetPath(str(pythonw))
        link.SetArguments(argumentos)
        link.SetWorkingDirectory(str(CARPETA))
        link.SetIconLocation(str(CARPETA / "jarvis.ico"), 0)
        link.SetDescription("Jarvis, tu asistente personal")
        almacen = link.QueryInterface(propsys.IID_IPropertyStore)
        almacen.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(APP_ID))
        almacen.Commit()
        link.QueryInterface(pythoncom.IID_IPersistFile).Save(ruta, 0)
        print("   ", ruta)

    carpeta = lambda csidl: shell.SHGetFolderPath(0, csidl, None, 0)
    crear(os.path.join(carpeta(shellcon.CSIDL_PROGRAMS), "Jarvis.lnk"), script)
    crear(os.path.join(carpeta(shellcon.CSIDL_DESKTOPDIRECTORY), "Jarvis.lnk"), script)
    if con_inicio:
        crear(os.path.join(carpeta(shellcon.CSIDL_STARTUP), "Jarvis.lnk"), script + " --minimizado")


if __name__ == "__main__":
    dependencias()
    modelo_voz()
    accesos(con_inicio="--sin-inicio" not in sys.argv)
    paso("Listo. Abre Jarvis desde el menú Inicio o el escritorio.")
