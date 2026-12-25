"""La carpeta vigilada: qué vídeos nuevos han llegado y ya están enteros. Lo que había al elegirla no se toca."""
import json
import os
import time
from pathlib import Path

import modelos

GUARDADA = modelos.DATOS / "vigilada.json"
VIDEOS = {".mkv", ".mp4", ".avi", ".mov", ".m4v", ".webm", ".wmv", ".flv", ".mpg", ".mpeg", ".ts", ".m2ts", ".ogv", ".3gp"}
QUIETO = float(os.environ.get("ATOMIC_SUB_QUIETO", 60))   # tanto tiempo sin crecer ni cambiar: ya ha acabado de bajar
MIAS = (" (subtitulada", " (corrigiendo")


def _marca(ruta):
    """Lo que no cambia aunque le cambies el nombre o la muevas de sitio."""
    s = os.stat(ruta)
    return f"{s.st_size}-{int(s.st_mtime)}"


def videos(carpeta):
    """{ruta: marca} de los vídeos que hay, también en las carpetas de dentro."""
    salen = {}
    for base, dentro, archivos in os.walk(carpeta):
        dentro[:] = [d for d in dentro if not d.startswith((".", "$"))]
        for n in archivos:
            raiz, ext = os.path.splitext(n)
            if ext.lower() not in VIDEOS or n.startswith(".") or any(m in n for m in MIAS) or raiz.lower() in ("sample", "muestra") or raiz.lower().endswith(("-sample", ".sample")):
                continue
            ruta = os.path.join(base, n)
            try:
                salen[ruta] = _marca(ruta)
            except OSError:   # la han quitado mientras miraba
                pass
    return salen


class Vigilada:
    def __init__(self):
        self.carpeta, self.opciones, self.vistos, self.quietos = None, {}, set(), {}
        try:
            d = json.loads(GUARDADA.read_text(encoding="utf-8"))
            self.carpeta, self.opciones, self.vistos = d["carpeta"], dict(d["opciones"]), set(d["vistos"])
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def guardar(self):
        medio = GUARDADA.with_suffix(".tmp")
        medio.write_text(json.dumps({"carpeta": self.carpeta, "opciones": self.opciones, "vistos": sorted(self.vistos)}, ensure_ascii=False), encoding="utf-8")
        medio.replace(GUARDADA)

    def poner(self, carpeta, opciones):
        if carpeta and carpeta != self.carpeta:
            self.vistos, self.quietos = set(videos(carpeta).values()), {}
        self.carpeta, self.opciones = carpeta, opciones
        self.guardar()

    def esta(self):
        return bool(self.carpeta) and os.path.isdir(self.carpeta)

    def nuevos(self):
        """Los que han llegado y llevan un rato quietos."""
        if not self.esta():   # un disco sin enchufar: ya volverá
            return []
        ahora, hay, listos = time.monotonic(), videos(self.carpeta), []
        for ruta, marca in hay.items():
            if marca in self.vistos:
                continue
            antes = self.quietos.get(ruta)
            if not antes or antes[0] != marca:
                self.quietos[ruta] = marca, ahora
            elif ahora - antes[1] >= QUIETO and _se_deja(ruta):
                listos.append(ruta)
        self.quietos = {r: v for r, v in self.quietos.items() if r in hay}
        return sorted(listos)

    def visto(self, ruta):
        """Este ya no hay que volver a mirarlo."""
        marca = self.quietos.pop(ruta, (None,))[0]
        if marca:
            self.vistos.add(marca)
            self.guardar()


def _se_deja(ruta):
    """¿Se puede leer, y no lo está escribiendo nadie? Los de torrents reservan el sitio entero desde el principio: por el tamaño no se nota."""
    if os.name == "nt":
        import ctypes
        abrir = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
        abrir.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
        abrir.restype = ctypes.c_void_p
        h = abrir(ruta, 0x80000000, 1 | 4, None, 3, 0, None)   # leer, sin permitir que otro escriba: si hay alguien, falla
        if h in (None, ctypes.c_void_p(-1).value):
            return False
        cerrar = ctypes.windll.kernel32.CloseHandle
        cerrar.argtypes = [ctypes.c_void_p]
        cerrar(h)
    try:
        with open(ruta, "rb") as f:
            return bool(f.read(1))
    except OSError:
        return False


def ya_tiene(ruta, idiomas, idioma_de):
    """¿Tiene ya al lado los subtítulos que se piden?"""
    base = Path(ruta).with_suffix("")
    piden = [i for i in idiomas if i != "original"]
    if piden and all(Path(f"{base}.{i}.srt").exists() for i in piden):
        return True
    suelto = Path(f"{base}.srt")
    return suelto.exists() and (not piden or [idioma_de(suelto)] == piden)
