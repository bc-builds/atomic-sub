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

from flask import Flask, Response, abort, jsonify, request, send_file

import actualizar
import aprender
import bandeja
import atomicplayer
import modelos
import motor
import subtitulos
import vigilada
from idiomas import A_TRADUCIR, IDIOMAS, nombre
from motor import Cancelado, ErrorUsuario

PUERTO = 8775
DESCARGAS = Path(os.environ.get("ATOMIC_SUB_CARPETA", Path.home() / "Downloads" / "Atomic Sub"))
TEMPORAL = modelos.DATOS / "temporal"
REGISTRO = modelos.DATOS / "registro.txt"   # donde escribe la versión instalada, que no tiene consola
COLA = modelos.DATOS / "trabajos.json"       # lo pendiente y lo hecho, para seguir al volver a abrir
VISTAS = modelos.DATOS / "novedades.txt"     # hasta qué novedad se ha enseñado
CALIDADES = ["rapida", "buena", "maxima"]
ACTIVOS = ("cola", "marcha")
RECUERDA = 30                              # trabajos acabados que se guardan en la lista
CAIDAS = 3                                 # si la app se cae tantas veces con el mismo, no vuelve a empezarlo sola

app = Flask(__name__, static_folder="static", static_url_path="/static")
pool = ThreadPoolExecutor(max_workers=1)   # de uno en uno: cada uno ya usa toda la máquina
archivos: dict[str, dict] = {}             # lo que has soltado. La página solo maneja su id, nunca la ruta
trabajos: dict[str, dict] = {}
sueltos: dict[str, dict] = {}              # los subtítulos que has soltado, a la espera de su película
cerrojo = threading.RLock()
corrigiendo = threading.Lock()
ventana = None
novedades: list[str] = []                  # lo que ha cambiado desde la última vez, hasta que se enseña
en_navegador = False                       # sin ventana propia
ronda = vigilada.Vigilada()                # la carpeta vigilada
icono: "bandeja.Bandeja | None" = None     # junto al reloj, si sigue en segundo plano
escondida = threading.Event()              # la ventana está cerrada, pero la app sigue
cambio = threading.Event()                 # la acaban de cambiar: que mire ya
entrantes: list[dict] = []                 # lo que llega de fuera (clic derecho en el Explorador) y la página aún no ha recogido
cerrando = threading.Event()               # se deja todo en pausa
cerrar_ya = threading.Event()              # ya se ha preguntado: que se cierre
reinicio = threading.Event()               # han pedido reabrirla con la versión nueva


# ---------- archivos ----------

def registrar(ruta, subido=False):
    ruta = os.path.abspath(ruta)
    if os.path.isdir(ruta):
        raise ErrorUsuario("Es una carpeta: suelta los vídeos de dentro.")
    if os.path.splitext(ruta)[1].lower() in motor.SUELTOS:
        subs, idioma = motor.leer_suelto(ruta)
        s = {"id": uuid.uuid4().hex, "nombre": os.path.basename(ruta), "idioma": idioma}
        motor.escribir_srt(TEMPORAL / f"{s['id']}.srt", subs)   # copia: que se pueda mover o borrar el suyo
        sueltos[s["id"]] = s
        return {**s, "suelto": True}
    a = {"id": uuid.uuid4().hex, "ruta": ruta, "nombre": os.path.basename(ruta), "subido": subido,
         "bytes": os.path.getsize(ruta), **motor.mirar(ruta)}
    if a["video"]:
        f = TEMPORAL / f"{a['id']}.jpg"
        a["foto"] = motor.foto(ruta, a["duracion"], f)
    archivos[a["id"]] = a
    return ficha(a)


def ficha(a):
    return {**{k: a.get(k) for k in ("id", "nombre", "bytes", "duracion", "pistas", "elegida", "subs", "sub", "video", "foto")},
            "nombres": aprender.nombres(a["nombre"])}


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

GUARDA = ("id", "archivo", "pista", "sub", "habla", "idiomas", "calidad", "dentro", "estado", "error", "hablado", "traia", "hechos", "segundos", "caidas", "dudas", "nombres", "limpia", "suelto", "cuadre", "dos")


def hay_activos():
    with cerrojo:
        return any(t["estado"] in ACTIVOS for t in trabajos.values())


def guardar():
    with cerrojo:
        acabados = [t["id"] for t in trabajos.values() if t["estado"] not in ACTIVOS]
        van = [{**{k: t[k] for k in GUARDA}, "a": archivos[t["archivo"]]} for t in trabajos.values() if t["id"] not in acabados[:-RECUERDA]]
        try:
            medio = COLA.with_suffix(".tmp")
            medio.write_text(json.dumps(van, ensure_ascii=False), encoding="utf-8")
            medio.replace(COLA)
        except OSError as e:
            print(f"No he podido guardar la lista: {e!r}", flush=True)


def recuperar():
    """Vuelve a poner la lista de la última vez. Lo que quedó a medias sigue solo."""
    try:
        for d in json.loads(COLA.read_text(encoding="utf-8")):
            t = {"dudas": [], "nombres": [], "suelto": None, "cuadre": None, "dos": False, **{k: d[k] for k in GUARDA if k in d}, "fase": None, "porcentaje": None, "restante": None, "texto": None, "cancelar": False, "turno": ""}
            if not isinstance(t.get("limpia"), str):   # de cuando era una casilla
                t["limpia"] = "si" if t.get("limpia") else "auto"
            archivos[d["a"]["id"]] = d["a"]
            trabajos[t["id"]] = t
    except (OSError, ValueError, KeyError, TypeError) as e:
        if not isinstance(e, FileNotFoundError):
            print(f"No he podido recuperar la lista: {e!r}", flush=True)
    for t in list(trabajos.values()):
        if t["estado"] == "marcha":   # al cerrar bien se queda en «cola»: esto es que se cayó o se apagó de golpe
            t["caidas"] += 1
        if t["estado"] in ACTIVOS:
            if t["caidas"] < CAIDAS:
                encolar(t)
            else:
                t.update(estado="error", error="Se ha cerrado de golpe varias veces con esta. Dale a Reintentar si quieres probar otra vez.")


def limpiar_temporal():
    """Deja solo las fotos de la lista y las copias de lo que está pendiente."""
    queda = {f"{t['archivo']}.jpg" for t in trabajos.values()}
    queda |= {Path(archivos[t["archivo"]]["ruta"]).parent.name for t in trabajos.values() if t["estado"] in ACTIVOS and archivos[t["archivo"]]["subido"]}
    queda |= {f"{t['id']}.srt" for t in trabajos.values() if t["suelto"]}
    con_dudas = {t["id"] for t in trabajos.values() if t["dudas"]}
    TEMPORAL.mkdir(parents=True, exist_ok=True)
    for f in TEMPORAL.iterdir():
        if f.name in queda or (f.suffix == ".srt" and f.name.split(".")[0] in con_dudas):
            continue
        if f.is_dir():
            shutil.rmtree(f, ignore_errors=True)
        else:
            f.unlink(missing_ok=True)


def hacer(t, turno):
    if t["turno"] != turno or t["cancelar"]:   # cancelado mientras esperaba en la cola
        return
    a = archivos[t["archivo"]]
    ultimo = {"fase": None, "ini": 0.0, "pct": 0.0}

    def seguir():
        if t["cancelar"] or cerrando.is_set():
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
        guardar()
        avisar("preparando", None, None)
        hablado, traia, hechos, dudas = motor.subtitular(a["ruta"], a, t, donde_guardar(a), avisar, seguir)
        t.update(hablado=hablado, traia=traia, hechos=hechos, dudas=dudas, caidas=0, estado="listo", segundos=round(time.monotonic() - t["creado"]))
    except Cancelado:
        t["estado"] = "cancelado" if t["cancelar"] else "cola"   # al cerrar se queda en pausa
    except Exception as e:   # pase lo que pase, la cola sigue
        t.update(estado="error", error=explicar(e))
    finally:
        t.update(porcentaje=None, restante=None, texto=None)
        guardar()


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
    return {**{k: t[k] for k in ("id", "archivo", "estado", "fase", "porcentaje", "restante", "texto", "error", "segundos", "traia", "dudas", "cuadre")},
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
    r.headers["Content-Security-Policy"] = "default-src 'none'; script-src 'self' 'unsafe-inline' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; media-src blob:"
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
        app="atomic-sub", player=atomicplayer.programa() is not None, version=actualizar.instalada(), archivos=len(archivos), grafica=motor.hay_grafica(), faltaGrafica=motor.falta_nvidia(), novedades=novedades, vigilada=ficha_vigilada(),
        hayFondo=bandeja.HAY and not en_navegador, escondida=escondida.is_set(),
        calidades=[{"id": c, "bytes": modelos.MODELOS[c][1], "bajado": modelos.bajado(c)} for c in CALIDADES],
        voz={"bytes": modelos.MODELOS["voz"][1], "bajado": modelos.bajado("voz")},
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
    if hay_activos():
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


@app.post("/api/cerrar")
def cerrar():
    if not ventana:
        abort(404)
    cerrar_ya.set()
    threading.Timer(.2, ventana.destroy).start()
    return "", 204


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
    pista, sub, habla, idiomas_ = d.get("pista"), d.get("sub"), d.get("habla") or None, d.get("idiomas")
    if not isinstance(pista, int) or not 0 <= pista < len(a["pistas"]) or d.get("calidad") not in CALIDADES \
            or (sub is not None and (not isinstance(sub, int) or not 0 <= sub < len(a["subs"]) or not a["subs"][sub]["texto"])) \
            or (habla and habla not in IDIOMAS) or not isinstance(idiomas_, list) or not set(idiomas_) <= {"original", *A_TRADUCIR}:
        raise ErrorUsuario("Petición incorrecta.")
    if not idiomas_:
        raise ErrorUsuario("Elige al menos un idioma para los subtítulos.")
    suelto = sueltos.get(d["suelto"]) if isinstance(d.get("suelto"), str) else None
    if d.get("suelto") and not suelto:
        raise ErrorUsuario("Ese archivo de subtítulos ya no está. Suéltalo otra vez.")
    if suelto and not (suelto["idioma"] or habla):
        raise ErrorUsuario("Dime en qué idioma están esos subtítulos.")
    if not suelto and sub is not None and not (a["subs"][sub]["idioma"] or habla):
        raise ErrorUsuario("Dime en qué idioma están los subtítulos que trae.")
    t = {"id": uuid.uuid4().hex, "archivo": a["id"], "pista": pista, "sub": sub, "habla": habla, "idiomas": idiomas_, "calidad": d["calidad"], "limpia": d["limpia"] if d.get("limpia") in ("si", "no") else "auto",
         "dentro": bool(d.get("dentro")), "suelto": suelto, "dos": bool(d.get("dos"))}
    if suelto:
        shutil.copyfile(TEMPORAL / f"{suelto['id']}.srt", TEMPORAL / f"{t['id']}.srt")
    t["caidas"] = 0
    if isinstance(d.get("nombres"), str):   # lo que hay en la casilla manda: también para quitar los que sobren
        aprender.poner_nombres(a["nombre"], re.split(r"[,;\n]", d["nombres"][:2000]))
    apuntar(t, a)
    return jsonify(publico(t)), 201


def apuntar(t, a):
    t["nombres"] = aprender.nombres(a["nombre"])
    encolar(t)
    with cerrojo:
        trabajos[t["id"]] = t
    guardar()


# ---------- la carpeta vigilada ----------

def ficha_vigilada():
    return {"carpeta": ronda.carpeta, "nombre": ronda.carpeta and (Path(ronda.carpeta).name or ronda.carpeta), "esta": ronda.esta(), **ronda.opciones}


@app.post("/api/vigilada")
def poner_vigilada():
    d = request.get_json()
    carpeta, idiomas_ = str(d.get("carpeta") or "").strip().strip('"'), d.get("idiomas")
    if carpeta:
        if d.get("calidad") not in CALIDADES or not isinstance(idiomas_, list) or not set(idiomas_) <= {"original", *A_TRADUCIR}:
            raise ErrorUsuario("Petición incorrecta.")
        if not idiomas_:
            raise ErrorUsuario("Elige al menos un idioma para los subtítulos.")
        if not os.path.isabs(carpeta) or not os.path.isdir(carpeta):
            raise ErrorUsuario("No encuentro esa carpeta.")
        carpeta = os.path.abspath(carpeta)
        if Path(carpeta) in (Path.home(), Path(Path.home().anchor)):
            raise ErrorUsuario("Ahí hay de todo. Elige una carpeta que sea solo de películas.")
    fondo = bool(carpeta and d.get("fondo")) and bandeja.HAY and not en_navegador
    if fondo or ronda.opciones.get("fondo"):
        try:
            bandeja.arrancar_con_windows(fondo)
            poner_icono(fondo)
        except Exception:
            traceback.print_exc()
            if fondo and not icono:
                try:
                    bandeja.arrancar_con_windows(False)
                except OSError:
                    pass
            raise ErrorUsuario("Windows no me deja quedarme en segundo plano. Prueba sin esa casilla.")
    with cerrojo:
        ronda.poner(carpeta or None, {"idiomas": idiomas_, "calidad": d["calidad"], "dentro": bool(d.get("dentro")), "dos": bool(d.get("dos")), "fondo": fondo} if carpeta else {})
    cambio.set()
    return jsonify(ficha_vigilada())


def hacer_la_ronda():
    while True:
        antes = time.monotonic()
        try:
            for ruta in ronda.nuevos():
                recibir_nuevo(ruta)
        except Exception:   # que un archivo raro no la pare para siempre
            traceback.print_exc()
        cambio.wait(max(10, 20 * (time.monotonic() - antes)))   # con una carpeta enorme, más de tarde en tarde
        cambio.clear()


def recibir_nuevo(ruta):
    todas = dict(ronda.opciones)
    o = {k: v for k, v in todas.items() if k != "fondo"}
    try:
        if any(archivos[t["archivo"]]["ruta"] == ruta for t in list(trabajos.values())) or vigilada.ya_tiene(ruta, o["idiomas"], lambda r: motor.leer_suelto(r)[1]):
            return ronda.visto(ruta)
        a = archivos[registrar(ruta)["id"]]
    except (ErrorUsuario, OSError) as e:   # dañado o sin sonido. Si cambia, se vuelve a mirar
        print(f"De la carpeta vigilada, «{os.path.basename(ruta)}» no vale: {e}", flush=True)
        return ronda.visto(ruta)
    with cerrojo:
        if ronda.opciones != todas:   # justo la han cambiado o quitado
            return
        ronda.visto(ruta)
        if any("(Atomic Sub)" in s["titulo"] for s in a["subs"]):   # una copia mía con otro nombre
            return
        sub, pista = a["sub"], a["pistas"][a["elegida"]]
        if sub is not None and "original" in o["idiomas"] and a["subs"][sub]["idioma"] != pista["idioma"]:
            sub = None   # para tener lo que dicen de verdad hay que escucharla
        apuntar({"id": uuid.uuid4().hex, "archivo": a["id"], "pista": a["elegida"], "sub": sub, "habla": None, **o, "limpia": "auto", "suelto": None, "caidas": 0}, a)
        entrantes.append({"trabajo": True})
    print(f"De la carpeta vigilada: «{a['nombre']}»", flush=True)


def encolar(t):
    t.update(estado="cola", fase=None, porcentaje=None, restante=None, texto=None, error=None, hablado=None, traia=False, cuadre=None, dudas=[], hechos=[], segundos=None,
             cancelar=False, creado=time.monotonic(), turno=uuid.uuid4().hex)
    pool.submit(hacer, t, t["turno"])


@app.post("/api/trabajos/<id>/reintentar")
def reintentar(id):
    t = buscar(id)
    with cerrojo:
        if t["estado"] in ("error", "cancelado"):
            t["caidas"] = 0
            encolar(t)
            guardar()
    return jsonify(publico(t))


@app.post("/api/trabajos/<id>/cancelar")
def cancelar(id):
    t = buscar(id)
    t["cancelar"] = True
    if t["estado"] == "cola":
        t["estado"] = "cancelado"
        guardar()
    return "", 204


@app.delete("/api/trabajos/<id>")
def quitar(id):
    """Lo quita de la vista. Los subtítulos hechos se quedan donde están."""
    with cerrojo:
        if buscar(id)["estado"] not in ACTIVOS:
            del trabajos[id]
            guardar()
    return "", 204


def pelicula(id, solo_video=False):
    t = buscar(id)
    a = archivos[t["archivo"]]
    ruta = next((h for h in t["hechos"] if h.endswith(".mkv")), t["hechos"][0] if a["subido"] and t["hechos"] and not solo_video else a["ruta"])
    if not os.path.isfile(ruta):
        raise ErrorUsuario("El archivo ya no está: lo has movido o borrado.")
    return ruta


@app.post("/api/trabajos/<id>/ver")
def ver(id):
    """Abre la película con tu reproductor; el .srt lo coge él, que está al lado."""
    lanzar(pelicula(id))
    return "", 204


@app.post("/api/trabajos/<id>/player")
def en_player(id):
    try:
        atomicplayer.abrir(str(pelicula(id, solo_video=True)))
    except OSError:
        raise ErrorUsuario("No he podido abrir Atomic Player. ¿Sigue instalado?")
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


# ---------- corregir las dudas ----------

def srts_de(t):
    """{idioma: .srt}. Si van dentro del vídeo o con dos idiomas a la vez, las copias que se guardaron al hacerlo."""
    if t["dos"] and not all(os.path.isfile(h) for h in t["hechos"]):
        return {}
    rutas = not t["dos"] and [Path(h) for h in t["hechos"] if h.endswith(".srt")] or sorted(TEMPORAL.glob(f"{t['id']}.*.srt"))
    return {r.name.split(".")[-2]: r for r in rutas if r.is_file()}


@app.get("/api/trabajos/<id>/dudas")
def ver_dudas(id):
    """Cada duda con lo que pone ahora mismo en los archivos. Si dos caen en el mismo subtítulo, van juntas."""
    t = buscar(id)
    srts = {i: motor.leer_srt(r) for i, r in srts_de(t).items()}
    juntas = []
    for d in t["dudas"]:
        van = {i: subtitulos.en_rato(subs, d["t"], d.get("fin", d["t"])) for i, subs in srts.items()}
        g = juntas[-1] if juntas else None
        if g and any(set(van[i]) & set(g["van"][i]) for i in van):
            g["ds"].append(d)
            g["van"] = {i: sorted({*g["van"][i], *van[i]}) for i in van}
        else:
            juntas.append({"ds": [d], "van": van})
    salen = []
    for g in juntas:
        ds, textos = g["ds"], []
        for i, van in g["van"].items():
            if van:
                suyos = srts[i][van[0]:van[-1] + 1]
                textos.append({"idioma": i, "nombre": nombre(i), "ini": suyos[0].ini, "fin": suyos[-1].fin, "texto": subtitulos.plano(suyos)})
        salen.append({"ts": [d["t"] for d in ds], "ini": min([ds[0]["t"], *(x["ini"] for x in textos)]), "fin": max([ds[-1].get("fin", ds[-1]["t"] + 3), *(x["fin"] for x in textos)]),
                      "texto": " ".join(d["texto"] for d in ds),
                      "original": None if t["hablado"] in srts else " ".join(filter(None, (d.get("original") for d in ds))) or None, "textos": textos})
    return jsonify(salen)


@app.get("/api/trabajos/<id>/oir")
def oir(id):
    t = buscar(id)
    a = archivos[t["archivo"]]
    ini, fin = request.args.get("ini", type=float), request.args.get("fin", type=float)
    if ini is None or fin is None or not 0 <= ini < fin < 1e6:
        raise ErrorUsuario("Petición incorrecta.")
    ruta = next((r for r in (a["ruta"], *t["hechos"]) if not r.endswith(".srt") and os.path.isfile(r)), None)
    if not ruta:
        raise ErrorUsuario("No puedo ponerte el sonido: la película ya no está donde estaba.")
    return Response(motor.trozo(ruta, t["pista"], ini - .6, min(fin, ini + 30) + .6), mimetype="audio/wav")


@app.post("/api/trabajos/<id>/dudas")
def corregir_dudas(id):
    """«cambios»: lo corregido, que va al archivo. «vistas»: las que ya no hace falta mirar."""
    t, d = buscar(id), request.get_json()
    cambios, vistas = d.get("cambios"), d.get("vistas")
    if t["estado"] != "listo" or not isinstance(cambios, list) or not isinstance(vistas, list) or not all(
            isinstance(c, dict) and all(isinstance(c.get(k), str) for k in ("idioma", "antes", "texto"))
            and all(isinstance(c.get(k), (int, float)) for k in ("ini", "fin")) for c in cambios):
        raise ErrorUsuario("Petición incorrecta.")
    with corrigiendo:
        rutas, nuevos = srts_de(t), {}
        for c in cambios:
            i = c["idioma"]
            if i not in rutas:
                raise ErrorUsuario("Los subtítulos ya no están: los has movido o borrado.")
            nuevos[i] = subtitulos.corregir(nuevos[i] if i in nuevos else motor.leer_srt(rutas[i]), c["ini"], c["fin"], c["antes"], c["texto"][:2000])
            if nuevos[i] is None:
                raise ErrorUsuario("El archivo ha cambiado mientras tanto. Cierra esto y vuelve a abrir las dudas.")
        try:
            guardar_corregidos(t, rutas, nuevos)
        except PermissionError:
            raise ErrorUsuario("No me deja guardarlo. Si lo tienes abierto en el reproductor, ciérralo y vuelve a darle.")
        aprendidos = aprender_de(t, cambios)
        t["dudas"] = [x for x in t["dudas"] if x["t"] not in vistas]
        guardar()
    return jsonify({**publico(t), "aprendidos": aprendidos})


def aprender_de(t, cambios):
    """Se queda con los nombres y las traducciones que has corregido. Devuelve los nombres, para decirlo."""
    archivo = archivos[t["archivo"]]["nombre"]
    nuevos = []
    try:
        for c in cambios:
            texto = " ".join(c["texto"].split())
            nuevos += aprender.nombres_nuevos(c["antes"], texto)
            # la frase entera y sola en su subtítulo: si no, no se sabe qué trozo traduce a cuál
            d = next((d for d in t["dudas"] if d.get("original") and d["texto"] == c["antes"] and len(d["original"]) < 300), None)
            if d and texto and c["idioma"] != t["hablado"]:
                aprender.apuntar_frase(t["hablado"], c["idioma"], d["original"], texto)
        tenia = aprender.nombres(archivo)
        nuevos = [n for n in aprender.limpiar(nuevos) if aprender.llano(n) not in map(aprender.llano, tenia)]
        if nuevos:
            aprender.poner_nombres(archivo, nuevos + tenia)
    except OSError as e:   # lo corregido ya está guardado: por esto no se falla
        print(f"No he podido apuntar lo aprendido: {e!r}", flush=True)
        return []
    return nuevos


def guardar_corregidos(t, rutas, nuevos):
    if not nuevos:
        return
    peli, dos = next((Path(h) for h in t["hechos"] if h.endswith(".mkv")), None), t["dos"]
    orden = motor.que_salen(t["idiomas"], t["hablado"], dos)
    listas = {i: nuevos.get(i) or motor.leer_srt(r) for i, r in rutas.items()}
    cambian = [i for i in orden if i in nuevos or (dos and t["hablado"] in nuevos)]
    if not peli:
        archivos_ = {Path(h).name.split(".")[-2]: Path(h) for h in t["hechos"]}
        for i in cambian:
            motor.escribir_srt(archivos_[i], motor.componer(listas, t["hablado"], i, dos))
    elif not peli.is_file():
        raise ErrorUsuario("El vídeo ya no está: lo has movido o borrado.")
    else:
        meter_corregidos(t, peli, {i: motor.componer(listas, t["hablado"], i, dos) for i in orden})
    if peli or dos:
        for i, subs in nuevos.items():
            motor.escribir_srt(rutas[i], subs)


def meter_corregidos(t, peli, van):
    """Rehace la copia de la película, y solo si sale entera la cambia por la de antes."""
    def seguir():
        if cerrando.is_set():
            raise ErrorUsuario("Se está cerrando.")
    medias = {i: TEMPORAL / f"{uuid.uuid4().hex}.srt" for i in van}
    copia = motor.hueco(peli.parent, f"{peli.stem} (corrigiendo)", ".mkv")
    try:
        for i, r in medias.items():
            motor.escribir_srt(r, van[i])
        motor.meter_dentro(peli, list(medias.items()), copia, seguir, cambia=len(van))
        copia.replace(peli)
    finally:
        for r in (copia, *medias.values()):
            r.unlink(missing_ok=True)


def lanzar(ruta):
    try:
        if sys.platform == "win32":
            os.startfile(ruta)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", ruta], stderr=subprocess.DEVNULL)
    except OSError:
        raise ErrorUsuario(f"No tienes ningún programa que abra esto. Está en {ruta}")


# ---------- en segundo plano ----------

OCIO = float(os.environ.get("ATOMIC_SUB_OCIO", 600))   # escondida y sin nada que hacer tanto rato: puede ponerse la versión nueva


def poner_icono(si):
    global icono
    if si and not icono:
        icono = bandeja.Bandeja(ventana, lambda: aparte(traer_delante), lambda: aparte(salir))
    elif not si and icono:
        icono.quitar()
        icono = None


def aparte(hacer):
    threading.Thread(target=hacer, daemon=True).start()


def esconder():
    """Se cierra la ventana, pero sigue vigilando."""
    escondida.set()
    ventana.hide()
    bandeja.sin_molestar(True)
    contada = modelos.DATOS / "escondida.txt"   # la explicación, solo la primera vez
    if not contada.exists():
        contada.write_text("", encoding="utf-8")
        icono.decir("Sigo aquí, vigilando", "Estoy junto al reloj. Para cerrarme del todo: clic derecho y «Salir».")


def salir():
    if hay_activos():
        traer_delante()
        ventana.evaluate_js("preguntarCierre()")
    else:
        cerrar_ya.set()
        ventana.destroy()


def seguir_escondida():
    """Avisa de lo que va acabando y, como nunca se cierra, busca un rato muerto para ponerse la versión nueva."""
    antes, ocio = {t["id"]: t["estado"] for t in list(trabajos.values())}, time.monotonic()
    while True:
        time.sleep(2)
        try:
            ahora = {t["id"]: t["estado"] for t in list(trabajos.values())}
            libre = not any(e in ACTIVOS for e in ahora.values())
            if not (icono and escondida.is_set()):
                antes, ocio = ahora, time.monotonic()
                continue
            if not libre:   # se cuenta todo junto al final: una temporada entera serían diez avisos
                ocio = time.monotonic()
                antes = {i: e if e in ACTIVOS else antes.get(i, "cola") for i, e in ahora.items()}
                continue
            acabadas = [trabajos[i] for i, e in ahora.items() if i in trabajos and e != antes.get(i, "cola") and e in ("listo", "error")]
            antes = ahora
            if acabadas:
                icono.decir(*resumen(acabadas))
            n = actualizar.lista()
            if n and not actualizar.agotada(n) and time.monotonic() - ocio > OCIO and not hay_activos():
                reinicio.set()
                ventana.destroy()
                return
        except Exception:
            traceback.print_exc()
            time.sleep(60)


def resumen(acabadas):
    bien = [archivos[t["archivo"]]["nombre"] for t in acabadas if t["estado"] == "listo"]
    mal = [archivos[t["archivo"]]["nombre"] for t in acabadas if t["estado"] == "error"]
    falla = f"Con {'«' + mal[0] + '»' if len(mal) == 1 else f'{len(mal)} vídeos'} no he podido." if mal else ""
    if not bien:
        return "Algo no ha salido", falla + " Ábreme y te digo por qué."
    return "Subtítulos listos", " ".join(filter(None, [f"«{bien[0]}»" if len(bien) == 1 else f"{len(bien)} vídeos", "/ " + falla if falla else ""]))


# ---------- ventana ----------

class Puente:
    """Lo que la página puede pedirle a la ventana."""

    def elegir_carpeta(self):
        import webview
        return (ventana.create_file_dialog(webview.FileDialog.FOLDER) or [None])[0]

    def elegir(self, subs=False):
        import webview
        tipos = ("Vídeo, audio y subtítulos (*.mkv;*.mp4;*.avi;*.mov;*.m4v;*.webm;*.wmv;*.flv;*.mpg;*.mpeg;*.ts;*.m2ts;*.ogv;*.3gp;*.mp3;*.m4a;*.wav;*.flac;*.ogg;*.opus;*.aac;*.srt;*.ass;*.ssa;*.vtt)",
                 "Todos los archivos (*.*)")
        if subs:
            tipos = ("Subtítulos (*.srt;*.ass;*.ssa;*.vtt)",)
        return registrar_varios(ventana.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True, file_types=tipos) or [])


def abrir_ventana(url):
    """La app en su propia ventana, o solo su icono si está escondida. False si en este ordenador no se puede."""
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

    def al_cerrar():
        """Con trabajo a medias, primero pregunta la página. False: no se cierra."""
        if cerrar_ya.is_set() or reinicio.is_set() or actualizar.apagando() or not (icono or hay_activos()):
            if icono:
                icono.quitar()
            return True
        if icono:
            aparte(esconder)   # el hilo de la ventana está esperando esta respuesta
            return False

        def preguntar():   # aparte: el hilo de la ventana está esperando esta respuesta
            try:
                traer_delante()
                ventana.evaluate_js("preguntarCierre()")
            except Exception:   # la página no contesta: se cierra igual, que no se pierde nada
                traceback.print_exc()
                cerrar_ya.set()
                ventana.destroy()
        threading.Thread(target=preguntar, daemon=True).start()
        return False

    def con_icono():
        try:
            poner_icono(True)
        except Exception:   # sin icono no habría forma de encontrarla
            traceback.print_exc()
            traer_delante()

    ancho, alto, x, y = 1240, 860, None, None
    if sys.platform == "win32":
        import ctypes
        pantalla = [ctypes.windll.user32.GetSystemMetrics(i) for i in (0, 1)]
        ancho, alto = min(ancho, pantalla[0] - 40), min(alto, pantalla[1] - 80)
        x, y = (pantalla[0] - ancho) // 2, max(0, (pantalla[1] - 48 - alto) // 2)   # centrada, sin contar la barra de tareas

    try:
        ventana = webview.create_window("Atomic Sub", url, js_api=Puente(), width=ancho, height=alto, x=x, y=y, min_size=(420, 560), background_color="#000000", hidden=escondida.is_set())
        ventana.events.loaded += cargada
        ventana.events.closing += al_cerrar
        if bandeja.HAY and ronda.opciones.get("fondo"):
            ventana.events.before_show += con_icono
        if bandeja.HAY:
            aparte(seguir_escondida)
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
    if escondida.is_set():
        escondida.clear()
        bandeja.sin_molestar(False)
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
    p.add_argument("--escondida", action="store_true", help="solo el icono junto al reloj: así arranca con Windows")
    a = p.parse_args()
    if a.escondida:
        if not (bandeja.HAY and ronda.opciones.get("fondo")):   # ya no toca
            return bandeja.arrancar_con_windows(False) if bandeja.HAY else None
        escondida.set()
        bandeja.sin_molestar(True)
    url = f"http://localhost:{a.puerto}"

    try:
        servidor = crear_servidor(a.puerto)
    except OSError:
        if not ya_abierta(url):
            sys.exit(0 if a.escondida else f"El puerto {a.puerto} lo usa otro programa. Prueba con --puerto 8776")
        if a.escondida:
            return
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
    recuperar()
    limpiar_temporal()
    hilo = threading.Thread(target=servidor.run, daemon=True)
    hilo.start()
    threading.Thread(target=hacer_la_ronda, daemon=True).start()
    if a.archivos:   # aparte: mirar los archivos no debe retrasar la ventana
        threading.Thread(target=lambda: entrantes.extend(registrar_varios(a.archivos)), daemon=True).start()
    en_navegador = a.sin_abrir or a.navegador
    print(f"\n  Atomic Sub en {url}\n  Cierra la ventana de la app (o Ctrl+C aquí) para salir\n", flush=True)
    try:
        if en_navegador or not abrir_ventana(url):
            en_navegador = True
            if a.escondida and not a.archivos:   # nadie la ha llamado: no es momento de abrir el navegador
                os._exit(0)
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
    cerrando.set()
    pool.shutdown(wait=False, cancel_futures=True)
    fin = time.monotonic() + 3   # lo que toca archivos para enseguida; escuchar puede tardar, y ya va apuntado
    while (a_medias := [t for t in trabajos.values() if t["estado"] == "marcha"]) and time.monotonic() < fin:
        time.sleep(.1)
    for t in a_medias:
        t["estado"] = "cola"
    if a_medias and (apuntar := motor.apuntar_ya):
        try:
            apuntar()
        except OSError as e:
            print(f"No he podido apuntar por dónde iba: {e!r}", flush=True)
    guardar()
    limpiar_temporal()
    servidor.close()
    actualizar.al_cerrar(reinicio.is_set(), escondida.is_set())
    if a_medias:
        sys.stdout.flush()
        os._exit(0)   # si no, Python esperaría a que acabe el trozo que está escuchando


if __name__ == "__main__":
    main()
