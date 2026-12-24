"""Abre un zip publicado como lo haría cualquiera: lo inicia, subtitula de verdad y comprueba que se actualiza solo.

    python test/recorrido.py Atomic-Sub-0.1.5.zip [--ventana]
"""
import hashlib
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

PUERTO, VERSIONES = 8795, 8796
AUDIO = "https://raw.githubusercontent.com/SYSTRAN/faster-whisper/master/tests/data/jfk.flac"
base = Path(tempfile.mkdtemp(prefix="atomic sub "))   # con un espacio, como «Mis documentos»


def api(ruta, datos=None, tipo="application/json"):
    cuerpo = datos if datos is None or isinstance(datos, bytes) else json.dumps(datos).encode()
    with urllib.request.urlopen(urllib.request.Request(f"http://localhost:{PUERTO}{ruta}", cuerpo, {"X-Atomic": "sub", "Content-Type": tipo}), timeout=60) as r:
        return json.loads(r.read() or "null")


def esperar(que, mirar, segundos):
    fin = time.time() + segundos
    while time.time() < fin:
        try:
            if r := mirar():
                print("bien:", que, flush=True)
                return r
        except OSError:
            pass
        time.sleep(2)
    sys.exit(f"MAL: {que}")


# una «versión 99» de mentira, servida aquí mismo
web = base / "web"
web.mkdir()
with zipfile.ZipFile(sys.argv[1]) as z, zipfile.ZipFile(web / "v.zip", "w") as n:
    z.extractall(base)
    for f in z.namelist():
        n.writestr(f, b"99.0.0" if f.endswith("/version.txt") else z.read(f))
(web / "ultima.json").write_text(json.dumps({"tag_name": "v99.0.0", "assets": [{
    "name": "v.zip", "browser_download_url": f"http://localhost:{VERSIONES}/v.zip",
    "digest": "sha256:" + hashlib.sha256((web / "v.zip").read_bytes()).hexdigest()}]}))
servir = http.server.ThreadingHTTPServer(("127.0.0.1", VERSIONES), lambda *a: http.server.SimpleHTTPRequestHandler(*a, directory=str(web)))
threading.Thread(target=servir.serve_forever, daemon=True).start()

app = base / "atomic-sub"
if os.name != "nt":
    (app / "iniciar.sh").chmod(0o755)
ventana = "--ventana" in sys.argv
orden = [*(["cmd", "/c", ".\\iniciar.bat"] if os.name == "nt" else ["./iniciar.sh"]), "--puerto", str(PUERTO), *([] if ventana else ["--sin-abrir"])]
proceso = subprocess.Popen(orden, cwd=app, stdin=subprocess.DEVNULL, env={**os.environ, "ATOMIC_SUB_VERSIONES": f"http://localhost:{VERSIONES}/ultima.json",
                 "ATOMIC_SUB_DATOS": os.environ.get("ATOMIC_SUB_DATOS") or str(base / "datos"), "ATOMIC_SUB_CARPETA": str(base / "sale")})

def abrirse():
    if proceso.poll() is not None:
        sys.exit(f"MAL: se ha cerrado sin abrirse ({proceso.returncode})")
    return api("/api/estado")


mia = esperar("se instala y se abre", abrirse, 600)["version"]
if ventana:
    def abierta():
        api("/api/mostrar", b"")
        return True
    esperar("tiene su ventana", abierta, 60)

audio = esperar("baja el audio de prueba", lambda: urllib.request.urlopen(AUDIO, timeout=30).read(), 180)   # a veces GitHub dice que esperes
a = api("/api/subir?nombre=jfk.flac", audio, "application/octet-stream")
api("/api/trabajos", {"archivo": a["id"], "pista": 0, "habla": None, "idiomas": ["es", "original"], "calidad": "rapida"})
t = esperar("acaba de subtitular", lambda: next((t for t in api("/api/trabajos") if t["estado"] not in ("cola", "marcha")), None), 900)
assert t["estado"] == "listo", t
for i, palabra in (("en", "country"), ("es", "país")):
    texto = (base / "sale" / f"jfk.{i}.srt").read_text(encoding="utf-8-sig")
    print(texto, flush=True)
    assert palabra in texto.lower(), i

esperar("baja la versión nueva sola", lambda: api("/api/novedad")["version"], 60)
api("/api/novedad", {})
esperar(f"se actualiza de {mia} a la 99 y se reabre", lambda: api("/api/estado")["version"] == "99.0.0", 180)
assert (app / "version.txt").read_text() == "99.0.0"
