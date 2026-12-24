"""Atomic Sub: pone subtítulos a cualquier película, escuchándola. Todo en tu ordenador."""
import argparse
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import uuid
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, abort, jsonify, request, send_file

import actualizar
import modelos
import motor
from idiomas import A_TRADUCIR, IDIOMAS, nombre
from motor import Cancelado, ErrorUsuario

PUERTO = 8775
DESCARGAS = Path(os.environ.get("ATOMIC_SUB_CARPETA", Path.home() / "Downloads" / "Atomic Sub"))
TEMPORAL = modelos.DATOS / "temporal"
REGISTRO = modelos.DATOS / "registro.txt"   # donde escribe la versión instalada, que no tiene consola
VISTAS = modelos.DATOS / "novedades.txt"     # hasta qué novedad se ha enseñado
CALIDADES = ["rapida", "buena", "maxima"]
ACTIVOS = ("cola", "marcha")

app = Flask(__name__, static_folder="static", static_url_path="/static")
pool = ThreadPoolExecutor(max_workers=1)   # de uno en uno: cada uno ya usa toda la máquina
archivos: dict[str, dict] = {}             # lo que has soltado. La página solo maneja su id, nunca la ruta
trabajos: dict[str, dict] = {}
cerrojo = threading.RLock()
ventana = None
novedades: list[str] = []                  # lo que ha cambiado desde la última vez, hasta que se enseña
en_navegador = False                       # sin ventana propia
entrantes: list[dict] = []                 # lo que llega de fuera (clic derecho en el Explorador) y la página aún no ha recogido
reinicio = threading.Event()               # han pedido reabrirla con la versión nueva


# ---------- archivos ----------

def registrar(ruta, subido=False):
    ruta = os.path.abspath(ruta)
    if os.path.isdir(ruta):
        raise ErrorUsuario("Es una carpeta: suelta los vídeos de dentro.")
    a = {"id": uuid.uuid4().hex, "ruta": ruta, "nombre": os.path.basename(ruta), "subido": subido,
         "bytes": os.path.getsize(ruta), **motor.mirar(ruta)}
    if a["video"]:
        f = TEMPORAL / f"{a['id']}.jpg"
        a["foto"] = motor.foto(ruta, a["duracion"], f)
    archivos[a["id"]] = a
    return ficha(a)


def ficha(a):
    return {k: a.get(k) for k in ("id", "nombre", "bytes", "duracion", "pistas", "elegida", "subs", "video", "foto")}


def registrar_varios(rutas):
    """[{ficha}] y [{error}] de lo que no ha podido ser."""
    salen = []
    for r in rutas:
        try:
            salen.append(registrar(r))
        except ErrorUsuario as e:
            salen.append({"error": f"{os.path.basename(r)}: {e}"})
        except OSError:
            salen.append({"error": f"{os.path.basename(r)}: no me deja abrirlo."})
    return salen


def donde_guardar(a):
    """Al lado de la película, que es donde los reproductores buscan los subtítulos. Si ahí no se puede, en Descargas."""
    junto = Path(a["ruta"]).parent
    if not a["subido"]:
        prueba = junto / f".atomic-sub-{uuid.uuid4().hex}"
        try:
            prueba.touch(exist_ok=False)
            prueba.unlink()
            return junto
        except OSError:
            pass
    DESCARGAS.mkdir(parents=True, exist_ok=True)
    return DESCARGAS


# ---------- trabajos ----------

def hacer(t, turno):
    if t["turno"] != turno or t["cancelar"]:   # cancelado mientras esperaba en la cola
        return
    a = archivos[t["archivo"]]
    ultimo = {"fase": None, "ini": 0.0, "pct": 0.0}

    def seguir():
        if t["cancelar"]:
            raise Cancelado

    def avisar(fase, pct, texto):
        ahora = time.monotonic()
        if fase != ultimo["fase"]:
            ultimo.update(fase=fase, ini=ahora, pct=pct or 0)
        van, hecho = ahora - ultimo["ini"], (pct or 0) - ultimo["pct"]
        t.update(fase=fase, porcentaje=None if pct is None else round(pct, 1), texto=texto or (t["texto"] if fase == t["fase"] else None),
                 restante=round(van / hecho * (100 - pct)) if van > 8 and hecho > .5 else None)

    try:
        seguir()
        t.update(estado="marcha", creado=time.monotonic())
        avisar("preparando", None, None)
        hablado, hechos = motor.subtitular(a["ruta"], t["pista"], a["pistas"][t["pista"]]["canales"], t["habla"], t["calidad"],
                                           t["idiomas"], t["dentro"] and a["video"], donde_guardar(a), avisar, seguir)
        t.update(hablado=hablado, hechos=hechos, estado="listo", segundos=round(time.monotonic() - t["creado"]))
    except Cancelado:
        t["estado"] = "cancelado"
    except Exception as e:   # pase lo que pase, la cola sigue
        t.update(estado="error", error=explicar(e))
    finally:
        t.update(porcentaje=None, restante=None, texto=None)


def explicar(e):
    if isinstance(e, ErrorUsuario):
        return str(e)
    traceback.print_exception(e)
    if isinstance(e, modelos.SinConexion):
        return "No he podido bajar el modelo. Mira la conexión y dale a Reintentar: sigue por donde iba."
    if isinstance(e, MemoryError) or "out of memory" in str(e).lower():
        return "Me he quedado sin memoria. Cierra algún programa o prueba con menos calidad."
    if isinstance(e, OSError) and e.errno == 28:
        return "No queda sitio en el disco."
    return f"Algo ha fallado. El detalle está en {REGISTRO}" if actualizar.INSTALADA else "Algo ha fallado. El detalle está en la ventana negra de la consola."


def publico(t):
    a = archivos[t["archivo"]]
    return {**{k: t[k] for k in ("id", "archivo", "estado", "fase", "porcentaje", "restante", "texto", "error", "segundos")},
            "nombre": a["nombre"], "foto": a.get("foto"), "hablado": t["hablado"] and nombre(t["hablado"]),
            "hechos": [os.path.basename(h) for h in t["hechos"]],
            "carpeta": t["hechos"] and Path(t["hechos"][0]).parent.name}


def buscar(id):
    return trabajos.get(id) or abort(404)


# ---------- API ----------

@app.before_request
def comprobar_host():
    """Solo este ordenador, y sin que otra web pueda usar la app (DNS rebinding y peticiones cruzadas)."""
    if not ipaddress.ip_address(request.remote_addr).is_loopback or urlsplit(f"//{request.host}").hostname not in ("localhost", "127.0.0.1"):
        abort(403)
    if request.method != "GET" and request.headers.get("X-Atomic") != "sub":
        abort(403)


@app.after_request
def cabeceras(r):
    r.headers["Content-Security-Policy"] = "default-src 'none'; script-src 'self' 'unsafe-inline' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'"
    r.headers["Cache-Control"] = "no-store"
    return r


@app.errorhandler(ErrorUsuario)
def error_usuario(e):
    return jsonify(error=str(e)), 400


@app.get("/")
def inicio():
    return app.send_static_file("index.html")


@app.get("/api/estado")
def estado():
    return jsonify(
        app="atomic-sub", version=actualizar.instalada(), archivos=len(archivos), grafica=motor.hay_grafica(), faltaGrafica=motor.falta_nvidia(), novedades=novedades,
        calidades=[{"id": c, "bytes": modelos.MODELOS[c][1], "bajado": modelos.bajado(c)} for c in CALIDADES],
        traductor={"bytes": modelos.MODELOS["traductor"][1], "bajado": modelos.bajado("traductor")},
        aTraducir=[{"id": i, "nombre": nombre(i)} for i in A_TRADUCIR],
        habla=sorted(({"id": i, "nombre": n[0]} for i, n in IDIOMAS.items()), key=lambda x: x["nombre"].replace("Á", "A")))


@app.get("/api/novedad")
def novedad():
    v = actualizar.lista()
    return jsonify(version=v, sola=bool(v) and not actualizar.agotada(v))


@app.post("/api/novedades")
def novedades_vistas():
    novedades.clear()
    VISTAS.write_text(str(ultima_novedad()), encoding="utf-8")
    return "", 204


@app.post("/api/novedad")
def poner_novedad():
    with cerrojo:
        if any(t["estado"] in ACTIVOS for t in trabajos.values()):
            raise ErrorUsuario("Espera a que acaben los subtítulos y vuelve a darle.")
    if not actualizar.lista():
        raise ErrorUsuario("Ya tienes la última versión.")
    reinicio.set()
    if ventana:
        threading.Timer(.3, ventana.destroy).start()   # después de contestar a la página
    return "", 204


def vigilar():
    while True:
        time.sleep(6 * 3600 if actualizar.buscar() else 600)


def leer_novedades():
    return json.loads((actualizar.AQUI / "static" / "novedades.json").read_text(encoding="utf-8"))


def ultima_novedad():
    return max(x["n"] for x in leer_novedades())


def preparar_novedades():
    """Lo que ha cambiado desde lo último que se enseñó. Recién instalada, nada: todo es nuevo."""
    usada = any((modelos.DATOS / x).exists() for x in ("ventana", "modelos", "nueva"))
    try:
        vista = int(VISTAS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        vista = 0 if usada else ultima_novedad()
        if not usada:
            modelos.DATOS.mkdir(parents=True, exist_ok=True)
            VISTAS.write_text(str(vista), encoding="utf-8")
    novedades[:] = [l for x in leer_novedades() if x["n"] > vista for l in x["lineas"]]


@app.post("/api/mostrar")
def mostrar():
    if en_navegador:
        abort(404)
    traer_delante()
    return "", 204


@app.post("/api/abrir")
def abrir():
    """Archivos que manda otra copia de la app: la de «Subtitular con Atomic Sub» cuando esta ya estaba abierta."""
    rutas = request.get_json().get("rutas")
    if not isinstance(rutas, list) or not all(isinstance(r, str) for r in rutas):
        raise ErrorUsuario("Petición incorrecta.")
    entrantes.extend(registrar_varios(rutas))
    traer_delante()
    return "", 204


@app.post("/api/entrantes")
def recoger():
    with cerrojo:
        van = entrantes[:]
        del entrantes[:len(van)]
    return jsonify(van)


@app.post("/api/subir")
def subir():
    """Solo cuando se usa desde el navegador, que no dice dónde está el archivo: se copia para poder leerlo."""
    limpio = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", request.args.get("nombre") or "video").strip(". ")[-150:] or "video"
    carpeta = TEMPORAL / uuid.uuid4().hex
    carpeta.mkdir(parents=True)
    try:
        with open(carpeta / limpio, "wb") as s:
            shutil.copyfileobj(request.stream, s, 1 << 20)
        return jsonify(registrar(carpeta / limpio, subido=True)), 201
    except BaseException:
        shutil.rmtree(carpeta, ignore_errors=True)
        raise


@app.get("/api/foto/<id>")
def foto(id):
    a = archivos.get(id)
    if not a or not a.get("foto"):
        abort(404)
    return send_file(TEMPORAL / f"{id}.jpg")


@app.get("/api/trabajos")
def listar():
    with cerrojo:
        return jsonify([publico(t) for t in trabajos.values()])


@app.post("/api/trabajos")
def crear():
    d = request.get_json()
    a = archivos.get(d.get("archivo")) if isinstance(d, dict) else None
    if not a:
        raise ErrorUsuario("Ese archivo ya no está. Suéltalo otra vez.")
    pista, habla, idiomas_ = d.get("pista"), d.get("habla") or None, d.get("idiomas")
    if not isinstance(pista, int) or not 0 <= pista < len(a["pistas"]) or d.get("calidad") not in CALIDADES \
            or (habla and habla not in IDIOMAS) or not isinstance(idiomas_, list) or not set(idiomas_) <= {"original", *A_TRADUCIR}:
        raise ErrorUsuario("Petición incorrecta.")
    if not idiomas_:
        raise ErrorUsuario("Elige al menos un idioma para los subtítulos.")
    t = {"id": uuid.uuid4().hex, "archivo": a["id"], "pista": pista, "habla": habla, "idiomas": idiomas_, "calidad": d["calidad"],
         "dentro": bool(d.get("dentro"))}
    trabajos[t["id"]] = t
    encolar(t)
    return jsonify(publico(t)), 201


def encolar(t):
    t.update(estado="cola", fase=None, porcentaje=None, restante=None, texto=None, error=None, hablado=None, hechos=[], segundos=None,
             cancelar=False, creado=time.monotonic(), turno=uuid.uuid4().hex)
    pool.submit(hacer, t, t["turno"])


@app.post("/api/trabajos/<id>/reintentar")
def reintentar(id):
    t = buscar(id)
    with cerrojo:
        if t["estado"] in ("error", "cancelado"):
            encolar(t)
    return jsonify(publico(t))


@app.post("/api/trabajos/<id>/cancelar")
def cancelar(id):
    t = buscar(id)
    t["cancelar"] = True
    if t["estado"] == "cola":
        t["estado"] = "cancelado"
    return "", 204


@app.delete("/api/trabajos/<id>")
def quitar(id):
    """Lo quita de la vista. Los subtítulos hechos se quedan donde están."""
    with cerrojo:
        if buscar(id)["estado"] not in ACTIVOS:
            del trabajos[id]
    return "", 204


@app.post("/api/trabajos/<id>/ver")
def ver(id):
    """Abre la película con tu reproductor; el .srt lo coge él, que está al lado."""
    t = buscar(id)
    a = archivos[t["archivo"]]
    ruta = next((h for h in t["hechos"] if h.endswith(".mkv")), t["hechos"][0] if a["subido"] and t["hechos"] else a["ruta"])
    if not os.path.isfile(ruta):
        raise ErrorUsuario("El archivo ya no está: lo has movido o borrado.")
    lanzar(ruta)
    return "", 204


@app.post("/api/trabajos/<id>/carpeta")
def carpeta(id):
    ruta = next((h for h in buscar(id)["hechos"] if os.path.isfile(h)), None)
    if not ruta:
        raise ErrorUsuario("Los subtítulos ya no están: los has movido o borrado.")
    if sys.platform == "win32":
        subprocess.Popen(f'explorer /select,"{ruta}"')   # explorer no entiende la ruta entre comillas de otra forma
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", ruta])
    else:
        lanzar(os.path.dirname(ruta))
    return "", 204


def lanzar(ruta):
    try:
        if sys.platform == "win32":
            os.startfile(ruta)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", ruta], stderr=subprocess.DEVNULL)
    except OSError:
        raise ErrorUsuario(f"No tienes ningún programa que abra esto. Está en {ruta}")


# ---------- ventana ----------

class Puente:
    """Lo que la página puede pedirle a la ventana."""

    def elegir(self):
        import webview
        tipos = ("Vídeo y audio (*.mkv;*.mp4;*.avi;*.mov;*.m4v;*.webm;*.wmv;*.flv;*.mpg;*.mpeg;*.ts;*.m2ts;*.ogv;*.3gp;*.mp3;*.m4a;*.wav;*.flac;*.ogg;*.opus;*.aac)",
                 "Todos los archivos (*.*)")
        return registrar_varios(ventana.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True, file_types=tipos) or [])


def abrir_ventana(url):
    """La app en su propia ventana. False si en este ordenador no se puede."""
    global ventana
    try:
        import webview
        from webview.dom import DOMEventHandler
    except ImportError:
        return False

    def soltado(e):
        rutas = [f.get("pywebviewFullPath") for f in e["dataTransfer"].get("files", [])]
        r = registrar_varios([x for x in rutas if x])
        if not r and rutas:
            r = [{"error": "No he podido ver dónde está ese archivo. Usa el botón."}]
        ventana.evaluate_js(f"recibir({json.dumps(r)})")

    def cargada():
        ventana.dom.document.events.drop += DOMEventHandler(soltado, prevent_default=True)

    ancho, alto, x, y = 1240, 860, None, None
    if sys.platform == "win32":
        import ctypes
        pantalla = [ctypes.windll.user32.GetSystemMetrics(i) for i in (0, 1)]
        ancho, alto = min(ancho, pantalla[0] - 40), min(alto, pantalla[1] - 80)
        x, y = (pantalla[0] - ancho) // 2, max(0, (pantalla[1] - 48 - alto) // 2)   # centrada, sin contar la barra de tareas

    try:
        ventana = webview.create_window("Atomic Sub", url, js_api=Puente(), width=ancho, height=alto, x=x, y=y, min_size=(420, 560), background_color="#000000")
        ventana.events.loaded += cargada
        if sys.platform == "win32":
            ventana.events.shown += titulo_negro
        webview.start(private_mode=False, storage_path=str(modelos.DATOS / "ventana"))   # hasta que se cierra
        return True
    except Exception as e:   # sin WebView2, sin GTK…: queda el navegador
        print(f"Sin ventana propia ({e}); uso el navegador.", file=sys.stderr)
        ventana = None
        return False


def traer_delante():
    if not ventana:   # aún se está abriendo
        return
    ventana.show()
    if sys.platform != "win32":
        return ventana.restore()
    import ctypes
    h = ctypes.c_void_p(ventana.native.Handle.ToInt64())
    if ctypes.windll.user32.IsIconic(h):   # solo si está minimizada: a una maximizada le cambiaría el tamaño
        ctypes.windll.user32.ShowWindow(h, 9)
    ctypes.windll.user32.SetForegroundWindow(h)


def titulo_negro():
    """La barra de título, del color de la app. Lo que no conozca Windows 10 lo ignora."""
    import ctypes
    try:
        h = ctypes.c_void_p(ventana.native.Handle.ToInt64())
        for atributo, valor in ((20, 1), (35, 0x000000), (36, 0xEDEDED)):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(h, atributo, ctypes.byref(ctypes.c_int(valor)), 4)
    except Exception as e:   # es un retoque: sin él se vive
        print(f"Ventana sin retocar: {e}", file=sys.stderr)


def crear_servidor(puerto):
    """OSError si el puerto ya está cogido. En Windows hay que pedirlo en exclusiva: si no, deja que dos copias lo compartan."""
    from waitress import create_server
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, getattr(socket, "SO_EXCLUSIVEADDRUSE", socket.SO_REUSEADDR), 1)
    try:
        s.bind(("127.0.0.1", puerto))
    except OSError:
        s.close()
        raise
    return create_server(app, sockets=[s], threads=8, max_request_body_size=1 << 40)


def ya_abierta(url):
    try:
        with urllib.request.urlopen(url + "/api/estado", timeout=5) as r:
            return b"atomic-sub" in r.read(200_000)
    except OSError:
        return False


def avisar_a_la_otra(url, ruta, datos=None):
    pet = urllib.request.Request(url + ruta, json.dumps(datos or {}).encode(), {"X-Atomic": "sub", "Content-Type": "application/json"})
    urllib.request.urlopen(pet, timeout=60).close()


def main():
    global en_navegador
    p = argparse.ArgumentParser(description="Subtitula películas escuchándolas")
    p.add_argument("archivos", nargs="*", help="películas para subtitular")
    p.add_argument("--puerto", type=int, default=PUERTO)
    p.add_argument("--navegador", action="store_true", help="en el navegador en vez de en su ventana")
    p.add_argument("--sin-abrir", action="store_true", help="no abrir nada: solo el servidor")
    a = p.parse_args()
    url = f"http://localhost:{a.puerto}"

    try:
        servidor = crear_servidor(a.puerto)
    except OSError:
        if not ya_abierta(url):
            sys.exit(f"El puerto {a.puerto} lo usa otro programa. Prueba con --puerto 8776")
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(-1)   # si no, Windows no la deja ponerse delante
        try:
            if a.archivos:
                avisar_a_la_otra(url, "/api/abrir", {"rutas": [os.path.abspath(r) for r in a.archivos]})
            avisar_a_la_otra(url, "/api/mostrar")
        except OSError:
            webbrowser.open(url)
        return
    actualizar.al_abrir()
    pendiente = actualizar.lista()
    if not actualizar.INSTALADA and pendiente and not actualizar.agotada(pendiente) and actualizar.poner():   # se quedó pendiente: la última vez no se cerró bien
        servidor.close()
        return actualizar.reabrir()
    preparar_novedades()
    threading.Thread(target=vigilar, daemon=True).start()
    shutil.rmtree(TEMPORAL, ignore_errors=True)
    TEMPORAL.mkdir(parents=True, exist_ok=True)
    hilo = threading.Thread(target=servidor.run, daemon=True)
    hilo.start()
    if a.archivos:   # aparte: mirar los archivos no debe retrasar la ventana
        threading.Thread(target=lambda: entrantes.extend(registrar_varios(a.archivos)), daemon=True).start()
    en_navegador = a.sin_abrir or a.navegador
    print(f"\n  Atomic Sub en {url}\n  Cierra la ventana de la app (o Ctrl+C aquí) para salir\n", flush=True)
    try:
        if en_navegador or not abrir_ventana(url):
            en_navegador = True
            if not a.sin_abrir:
                webbrowser.open(url)
            if actualizar.INSTALADA:   # sin ventana ni consola no habría forma de cerrarla
                import ctypes
                aviso = threading.Thread(daemon=True, target=ctypes.windll.user32.MessageBoxW, args=(
                    None, "Atomic Sub está abierta en tu navegador.\n\nCierra este aviso cuando acabes y se cerrará.", "Atomic Sub", 0x40))
                aviso.start()
                while aviso.is_alive() and not reinicio.wait(1):
                    pass
            else:
                while hilo.is_alive() and not reinicio.wait(1):
                    pass
    except KeyboardInterrupt:
        pass
    for t in trabajos.values():
        t["cancelar"] = True
    pool.shutdown(cancel_futures=True)   # deja cerrar bien lo que esté a medias
    shutil.rmtree(TEMPORAL, ignore_errors=True)
    servidor.close()
    actualizar.al_cerrar(reinicio.is_set())


if __name__ == "__main__":
    main()
