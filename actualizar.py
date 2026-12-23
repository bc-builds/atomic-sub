"""Versiones nuevas: las busca en GitHub, las baja por detrás, comprueba que son las publicadas y las pone al cerrar la app."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request
import uuid
import zipfile
from pathlib import Path

import modelos

AQUI = Path(__file__).resolve().parent
REPOSITORIO = "bc-builds/atomic-sub"
# Con el repo en privado GitHub no enseña nada y no hay actualizaciones
LISTA = os.environ.get("ATOMIC_SUB_VERSIONES") or f"https://api.github.com/repos/{REPOSITORIO}/releases/latest"
NUEVA = modelos.DATOS / "nueva"   # nueva/<versión>: bajada entera y lista para poner


def numeros(texto):
    return tuple(int(n) for n in texto.split(".") if n.isdigit())


def instalada():
    """Solo la llevan las versiones publicadas. Si trabajas con el repositorio clonado, no se toca nada."""
    try:
        return "" if (AQUI / ".git").exists() else (AQUI / "version.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def lista():
    """La versión ya bajada que está esperando, o None."""
    mia = instalada()
    if not mia or not NUEVA.is_dir():
        return None
    hay = [d.name for d in NUEVA.iterdir() if numeros(d.name) > numeros(mia) and (d / "app.py").is_file()]
    return max(hay, key=numeros, default=None)


def buscar():
    """Mira si hay versión nueva y la baja. Sin red o con el repo privado no pasa nada: otra vez será."""
    mia = instalada()
    if not mia:
        return
    try:
        pet = urllib.request.Request(LISTA, headers={"Accept": "application/vnd.github+json", "User-Agent": "atomic-sub"})
        with urllib.request.urlopen(pet, timeout=15) as r:
            v = json.load(r)
        n = v["tag_name"].removeprefix("v")
        if numeros(n) <= max(numeros(mia), numeros(lista() or "")):
            return
        z = next(a for a in v["assets"] if a["name"].endswith(".zip") and (a.get("digest") or "").startswith("sha256:"))
        with urllib.request.urlopen(z["browser_download_url"], timeout=60) as r:
            datos = r.read()
        if hashlib.sha256(datos).hexdigest() != z["digest"].removeprefix("sha256:"):
            raise ValueError("lo bajado no coincide con lo publicado")
        medio = modelos.DATOS / f".nueva-{uuid.uuid4().hex}"
        try:
            medio.mkdir(parents=True)
            zip_ = medio / "v.zip"
            zip_.write_bytes(datos)
            with zipfile.ZipFile(zip_) as f:
                f.extractall(medio)
            NUEVA.mkdir(exist_ok=True)
            (medio / "atomic-sub").replace(NUEVA / ".".join(map(str, numeros(n))))   # de golpe: nunca aparece a medias
        finally:
            shutil.rmtree(medio, ignore_errors=True)
    except (OSError, ValueError, KeyError, StopIteration, zipfile.BadZipFile) as e:
        print(f"Sin actualizar: {e!r}", file=sys.stderr)


def poner():
    """Cambia los archivos de la app por los nuevos. Si algo falla, los deja como estaban. True si se ha puesto."""
    n = lista()
    if not n:
        return False
    de, copia = NUEVA / n, modelos.DATOS / "anterior"
    # version.txt el último: si se corta la luz a mitad, al abrir se vuelve a poner
    rutas = sorted((f.relative_to(de) for f in de.rglob("*") if f.is_file()), key=lambda r: r.name == "version.txt")
    puestos = []
    try:
        shutil.rmtree(copia, ignore_errors=True)
        for r in rutas:
            if (AQUI / r).is_file():
                (copia / r).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(AQUI / r, copia / r)
        for r in rutas:
            fin = AQUI / r
            fin.parent.mkdir(parents=True, exist_ok=True)
            medio = fin.with_name(fin.name + ".nuevo")
            shutil.copyfile(de / r, medio)
            if fin.suffix == ".sh":
                medio.chmod(0o755)
            puestos.append(r)
            medio.replace(fin)
    except OSError as e:
        print(f"No he podido poner la versión {n}: {e}", file=sys.stderr)
        for r in puestos:
            (AQUI / r).with_name(r.name + ".nuevo").unlink(missing_ok=True)
            if (copia / r).is_file():
                shutil.copy2(copia / r, AQUI / r)
        return False
    shutil.rmtree(NUEVA, ignore_errors=True)
    shutil.rmtree(copia, ignore_errors=True)
    return True


def reabrir():
    """Abre la app otra vez pasando por iniciar, que instala lo que la versión nueva necesite."""
    if sys.platform == "win32":
        subprocess.Popen(["cmd", "/c", ".\\iniciar.bat", *sys.argv[1:]], cwd=AQUI, creationflags=subprocess.CREATE_NEW_CONSOLE)
    else:
        sys.stdout.flush()
        os.execv("/usr/bin/env", ["env", "bash", str(AQUI / "iniciar.sh"), *sys.argv[1:]])
