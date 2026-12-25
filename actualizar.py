"""Versiones nuevas: las busca en GitHub, las baja por detrás, comprueba que son las publicadas y las pone al cerrar la app."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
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
# La del instalador de Windows se actualiza con el instalador nuevo; las demás, con el zip
INSTALADA = Path(sys.executable).name.lower() == "atomic sub.exe"
CLAVE = "instalador.exe" if INSTALADA else "app.py"
INTENTOS = 2   # si una versión falla tantas veces, ya no se intenta sola: queda el botón
APUNTES = modelos.DATOS / "actualizaciones.txt"   # «versión intentos» de la última que se ha intentado
DIARIO = modelos.DATOS / "instalador.txt"         # lo que cuenta el instalador de Windows


def apuntar(texto):
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {texto}", flush=True)


def intentos(version):
    try:
        v, n = APUNTES.read_text(encoding="utf-8").split()
        return int(n) if v == version else 0
    except (OSError, ValueError):
        return 0


def contar(version):
    n = intentos(version) + 1
    modelos.DATOS.mkdir(parents=True, exist_ok=True)
    APUNTES.write_text(f"{version} {n}", encoding="utf-8")
    return n


def agotada(version):
    return intentos(version) >= INTENTOS


def apagando():
    if sys.platform != "win32":
        return False
    import ctypes
    return bool(ctypes.windll.user32.GetSystemMetrics(0x2000))   # Windows se está cerrando


def al_abrir():
    """Deja dicho qué versión es y, si la última actualización no se puso, por qué."""
    mia = instalada()
    if not mia:
        return
    apuntar(f"Versión {mia}")
    n = lista()
    if n and intentos(n):
        apuntar(f"La versión {n} no se ha instalado (intento {intentos(n)} de {INTENTOS})")
        try:
            print(*DIARIO.read_text(encoding="utf-8-sig", errors="replace").splitlines()[-8:], sep="\n", flush=True)
        except OSError:
            pass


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
    hay = [d.name for d in NUEVA.iterdir() if numeros(d.name) > numeros(mia) and (d / CLAVE).is_file()]
    return max(hay, key=numeros, default=None)


def buscar():
    """Mira si hay versión nueva y la baja. False si no ha habido manera de llegar: conviene volver pronto."""
    mia, n = instalada(), None
    if not mia:
        return True
    for d in NUEVA.glob("*"):   # la que se acaba de poner
        if numeros(d.name) <= numeros(mia):
            shutil.rmtree(d, ignore_errors=True)
    try:
        pet = urllib.request.Request(LISTA, headers={"Accept": "application/vnd.github+json", "User-Agent": "atomic-sub"})
        with urllib.request.urlopen(pet, timeout=15) as r:
            v = json.load(r)
        n = ".".join(map(str, numeros(v["tag_name"].removeprefix("v"))))
        apuntar(f"Tengo la {mia}; la última publicada es la {n}")
        if numeros(n) <= max(numeros(mia), numeros(lista() or "")):
            return True
        if agotada(n):
            apuntar(f"La {n} ya ha fallado {INTENTOS} veces: no insisto")
            return True
        z = next(a for a in v["assets"] if a["name"].endswith(".exe" if INSTALADA else ".zip") and (a.get("digest") or "").startswith("sha256:"))
        medio = modelos.DATOS / f".nueva-{uuid.uuid4().hex}"
        try:
            (medio / "atomic-sub").mkdir(parents=True)
            bajado, suma = medio / ("atomic-sub/instalador.exe" if INSTALADA else "v.zip"), hashlib.sha256()
            with urllib.request.urlopen(z["browser_download_url"], timeout=60) as r, open(bajado, "wb") as f:
                while trozo := r.read(1 << 20):
                    suma.update(trozo)
                    f.write(trozo)
            if suma.hexdigest() != z["digest"].removeprefix("sha256:"):
                raise ValueError("lo bajado no coincide con lo publicado")
            if not INSTALADA:
                with zipfile.ZipFile(bajado) as f:
                    f.extractall(medio)
            NUEVA.mkdir(parents=True, exist_ok=True)
            (medio / "atomic-sub").replace(NUEVA / n)   # de golpe: nunca aparece a medias
        finally:
            shutil.rmtree(medio, ignore_errors=True)
        apuntar(f"Versión {n} bajada y comprobada")
    except OSError as e:   # sin red, GitHub caído, sin sitio…
        apuntar(f"No he podido mirar o bajar la versión nueva: {e!r}")
        return False
    except (ValueError, KeyError, StopIteration, zipfile.BadZipFile) as e:
        apuntar(f"La versión {n} no vale: {e!r}" + (f" (intento {contar(n)} de {INTENTOS})" if n else ""))
    return True


def poner():
    """Cambia los archivos de la app por los nuevos. Si algo falla, los deja como estaban. True si se ha puesto."""
    n = lista()
    if not n or apagando():
        return False
    apuntar(f"Poniendo la versión {n} (intento {contar(n)})")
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
        apuntar(f"No he podido poner la versión {n}: {e}")
        for r in puestos:
            (AQUI / r).with_name(r.name + ".nuevo").unlink(missing_ok=True)
            if (copia / r).is_file():
                shutil.copy2(copia / r, AQUI / r)
        return False
    shutil.rmtree(NUEVA, ignore_errors=True)
    shutil.rmtree(copia, ignore_errors=True)
    return True


def al_cerrar(reabrir_, escondida=False):
    """Lo último que hace la app: ponerse la versión nueva, si la hay, y abrirse otra vez si se lo han pedido."""
    n = lista()
    toca = n and not apagando() and (reabrir_ or not agotada(n))   # con el botón se intenta siempre
    if not INSTALADA:
        if toca:
            poner()
        if reabrir_:
            reabrir([x for x in sys.argv[1:] if not os.path.exists(x)])   # las películas ya no
    elif toca:
        try:
            apuntar(f"Instalando la versión {n} (intento {contar(n)})")   # sin poder contarlo no se lanza: insistiría siempre
            subprocess.Popen([str(NUEVA / n / CLAVE), "/SUPPRESSMSGBOXES", "/NORESTART", f"/LOG={DIARIO}", *(["/VERYSILENT", "/REABRIR=2"] if reabrir_ and escondida else ["/SILENT", "/REABRIR=1"] if reabrir_ else ["/VERYSILENT"])])
        except OSError as e:
            apuntar(f"No se ha podido lanzar el instalador: {e!r}")


def reabrir(args=None):
    """Abre la app otra vez pasando por iniciar, que instala lo que la versión nueva necesite."""
    args = sys.argv[1:] if args is None else args
    if sys.platform == "win32":
        subprocess.Popen(["cmd", "/c", ".\\iniciar.bat", *args], cwd=AQUI, creationflags=subprocess.CREATE_NEW_CONSOLE)
    else:
        sys.stdout.flush()
        os.execv("/usr/bin/env", ["env", "bash", str(AQUI / "iniciar.sh"), *args])
