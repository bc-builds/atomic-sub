"""Los modelos: qué hay, y bajarlos una sola vez, con su avance, y siguiendo por donde iban si se corta."""
import http.client
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DATOS = Path(os.environ.get("ATOMIC_SUB_DATOS") or (
    Path(os.environ["LOCALAPPDATA"]) / "Atomic Sub" if sys.platform == "win32" else Path.home() / ".atomic-sub"))
CARPETA = DATOS / "modelos"
WEB = "https://huggingface.co"

# nombre: (repositorio, bytes aproximados, archivos)
_WHISPER = ["config.json", "tokenizer.json", "vocabulary.json", "preprocessor_config.json", "model.bin"]
MODELOS = {
    "rapida": ("Systran/faster-whisper-small", 486_000_000, ["config.json", "tokenizer.json", "vocabulary.txt", "model.bin"]),
    "buena": ("mobiuslabsgmbh/faster-whisper-large-v3-turbo", 1_621_000_000, _WHISPER),
    "maxima": ("Systran/faster-whisper-large-v3", 3_091_000_000, _WHISPER),
    "traductor": ("Nextcloud-AI/madlad400-3b-mt-ct2-int8", 2_972_000_000, ["config.json", "shared_vocabulary.json", "tokenizer.json", "model.bin"]),
    "voz": ("Eddycrack864/audio-separator-models", 67_000_000, ["mdx-net/UVR-MDX-NET-Voc_FT.onnx"]),
}
_EN = {"traductor": "traductor-madlad"}   # carpeta, si no se llama igual
_VIEJAS = {"traductor": "traductor"}      # la del traductor de antes: se quita cuando ya está el nuevo


class SinConexion(Exception):
    pass


def carpeta(nombre):
    return CARPETA / _EN.get(nombre, nombre)


def bajado(nombre):
    return (carpeta(nombre) / "listo").is_file()


def _abrir(url, desde=0):
    cab = {"User-Agent": "atomic-sub"}
    if desde:
        cab["Range"] = f"bytes={desde}-"
    return urllib.request.urlopen(urllib.request.Request(url, headers=cab), timeout=30)


def _insistir(hacer, seguir):
    """Los cortes y los «demasiadas peticiones» de Hugging Face se pasan solos: se espera un poco y se sigue."""
    for intento in range(6):
        try:
            return hacer()
        except (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError) as e:
            codigo = getattr(e, "code", None)
            if intento == 5 or (codigo and codigo < 500 and codigo != 429):
                raise SinConexion(str(e)) from e
            espera = getattr(e, "headers", None) and e.headers.get("Retry-After") or ""
            for _ in range(min(int(espera), 60) if espera.isdigit() else 2 ** intento):
                seguir()
                time.sleep(1)


def traer(nombre, avance=lambda pct: None, seguir=lambda: None):
    """La carpeta del modelo; si falta, lo baja. «seguir» lanza una excepción cuando hay que parar."""
    repo, _, archivos = MODELOS[nombre]
    dir_ = carpeta(nombre)
    if bajado(nombre):
        return dir_
    dir_.mkdir(parents=True, exist_ok=True)

    def preguntar():
        with _abrir(f"{WEB}/api/models/{repo}?blobs=true") as r:
            return json.load(r)

    info = _insistir(preguntar, seguir)
    tam = {s["rfilename"]: s["size"] for s in info["siblings"] if s["rfilename"] in archivos}
    total, hecho = sum(tam.values()), 0

    def bajar(f, bytes_, medio):
        va = medio.stat().st_size if medio.is_file() else 0
        if va > bytes_:
            medio.unlink()
            va = 0
        if va < bytes_:
            # «info["sha"]»: todos los archivos de la misma versión, aunque la cambien a mitad
            with _abrir(f"{WEB}/{repo}/resolve/{info['sha']}/{f}", va) as r, open(medio, "ab" if va and r.status == 206 else "wb") as s:
                va = s.tell()
                while trozo := r.read(1 << 20):
                    seguir()
                    s.write(trozo)
                    va += len(trozo)
                    avance(100 * (hecho + va) / total)
            if va != bytes_:
                raise ConnectionError("se ha cortado")

    for f, bytes_ in tam.items():
        fin, medio = dir_ / f, dir_ / (f + ".parte")
        fin.parent.mkdir(parents=True, exist_ok=True)
        if not fin.is_file():
            _insistir(lambda: bajar(f, bytes_, medio), seguir)
            medio.replace(fin)
        hecho += bytes_
    (dir_ / "listo").write_text(info["sha"])
    if nombre in _VIEJAS:
        shutil.rmtree(CARPETA / _VIEJAS[nombre], ignore_errors=True)
    return dir_
