"""El trabajo de verdad: mirar el archivo, escuchar (Whisper), traducir (MADLAD-400) y guardar los subtítulos."""
import ctypes
import gc
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
import wave
from difflib import SequenceMatcher
from pathlib import Path

import av
import ctranslate2
import imageio_ffmpeg
import numpy as np

import aprender
import cuadrar
import modelos
import subtitulos
import voz
from idiomas import IDIOMAS, adivinar, de_etiqueta, nombre, tres_letras
from subtitulos import Palabra

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
RITMO = 16000
TEXTO = {"subrip", "srt", "ass", "ssa", "mov_text", "webvtt", "text"}   # los demás (Blu-ray, DVD) son imágenes
OIDOS = modelos.DATOS / "oido"   # lo ya escuchado: pedir otro idioma después no obliga a escuchar otra vez


class ErrorUsuario(Exception):
    pass


class NadieHabla(ErrorUsuario):
    pass


class Cancelado(Exception):
    pass


# ---------- mirar el archivo ----------

def mirar(ruta):
    """Duración y pistas de audio, con la que parece la original marcada."""
    try:
        with av.open(Path(ruta)) as c:
            pistas = []
            for n, s in enumerate(c.streams.audio):
                titulo = (s.metadata.get("title") or "").strip()
                d = s.disposition
                pistas.append({
                    "n": n, "idioma": de_etiqueta(s.metadata.get("language")), "titulo": titulo[:60],
                    "canales": s.codec_context.channels, "defecto": bool(d & type(d).default),
                    "original": bool(d & type(d).original) or bool(re.search(r"\b(original|v\.?o)\b", titulo, re.I)),
                    "comentario": bool(d & type(d).comment) or bool(re.search(r"comment|comentario|descripti", titulo, re.I)),
                })
            subs = []
            for n, s in enumerate(c.streams.subtitles):
                titulo = (s.metadata.get("title") or "").strip()
                d = s.disposition
                subs.append({
                    "n": n, "idioma": de_etiqueta(s.metadata.get("language")), "titulo": titulo[:60],
                    "texto": (s.codec_context.name if s.codec_context else "") in TEXTO,
                    "parcial": bool(d & type(d).forced) or bool(re.search(r"forced|forzad|signs|songs|letreros|comment|comentario", titulo, re.I)),
                    "sordos": bool(d & type(d).hearing_impaired) or bool(re.search(r"\bsdh\b|\bcc\b|sordos", titulo, re.I)),
                })
            video = any(not s.disposition & type(s.disposition).attached_pic for s in c.streams.video)
            duracion = (c.duration or 0) / 1e6
    except (av.error.FFmpegError, OSError, ValueError) as e:
        raise ErrorUsuario("No puedo abrir este archivo. ¿Seguro que es un vídeo o un audio?") from e
    if not pistas:
        raise ErrorUsuario("Este archivo no tiene sonido, así que no hay nada que escuchar.")
    # la original: la que lo dice; si no, la primera que no esté doblada al español
    elegida = min(pistas, key=lambda p: (p["comentario"], not p["original"], p["idioma"] == "es", not p["defecto"], p["n"]))
    return {"duracion": duracion, "pistas": pistas, "elegida": elegida["n"], "subs": subs, "sub": elegir_sub(subs, elegida["idioma"]), "video": video}


def elegir_sub(subs, audio):
    """De los que trae, el mejor para traducir: en el idioma que hablan; si no, en inglés. None si no hay ninguno entero y en texto."""
    valen = [s for s in subs if s["texto"] and not s["parcial"] and s["idioma"]]
    return min(valen, key=lambda s: (s["idioma"] != audio, s["idioma"] != "en", s["sordos"], s["n"]))["n"] if valen else None


def foto(ruta, duracion, destino):
    r = subprocess.run([FFMPEG, "-v", "error", "-y", "-ss", f"{duracion * .2:.1f}", "-i", str(ruta), "-frames:v", "1", "-an",
                        "-vf", "scale=720:-2", str(destino)], stdin=subprocess.DEVNULL, capture_output=True, creationflags=SIN_VENTANA)
    return r.returncode == 0 and Path(destino).is_file()


def _tuberia(ruta, pista, filtro, canales, ritmo, seguir, desde=0, dura=None):
    """El sonido de esa pista, a trozos, según lo va sacando ffmpeg."""
    p = subprocess.Popen([FFMPEG, "-v", "error", *(["-ss", f"{desde:.2f}"] if desde else []), "-i", str(ruta), "-map", f"0:a:{pista}",
                          # si el sonido empieza más tarde que la imagen o tiene cortes, silencio: si no, los subtítulos irían adelantados
                          "-af", ",".join([*filtro, "aresample=async=1:first_pts=0"]), *(["-t", f"{dura:.2f}"] if dura else []), "-ac", str(canales), "-ar", str(ritmo), "-f", "s16le", "-"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=SIN_VENTANA)
    try:
        while trozo := p.stdout.read(1 << 20):
            seguir()
            yield trozo
    finally:   # también si se deja a medias
        p.stdout.close()
        if p.poll() is None and sys.exc_info()[0]:
            p.kill()
        p.wait()


def sacar_audio(ruta, pista, canales, seguir):
    """El audio de esa pista en mono a 16 kHz. En 5.1 y 7.1 las voces van en el canal central: se le da prioridad."""
    def con(*filtro):
        todo = bytearray()
        for trozo in _tuberia(ruta, pista, filtro, 1, RITMO, seguir):
            todo += trozo
        return np.frombuffer(bytes(todo), np.int16).astype(np.float32) / 32768
    audio = con("pan=mono|c0=0.6*FC+0.2*FL+0.2*FR") if canales >= 6 else np.empty(0)
    if not len(audio):   # distribución rara de canales, o estéreo de toda la vida
        audio = con()
    if len(audio) < RITMO // 2:
        raise ErrorUsuario("No he podido sacar el sonido de este archivo. Puede que esté dañado.")
    pico = float(np.abs(audio).max())
    return audio / pico * .95 if 0 < pico < .5 else audio   # muy bajito: se sube


def cuando_hablan(ruta, pista, canales, dura, avisar, seguir):
    """Lo seguro que está de que alguien habla, cada cuadrar.PASO segundos. Una película, en medio minuto."""
    from faster_whisper.vad import get_vad_model
    detector, tanda = get_vad_model(), 512 * 2 * 9375   # de cinco en cinco minutos

    def con(*filtro):
        junto, salen = bytearray(), []
        for trozo in _tuberia(ruta, pista, filtro, 1, RITMO, seguir):
            junto += trozo
            while len(junto) >= tanda:
                salen.append(detector(np.frombuffer(bytes(junto[:tanda]), np.int16).astype(np.float32) / 32768).ravel())
                del junto[:tanda]
                avisar("cuadrando", min(100 * len(salen) * tanda / 2 / RITMO / max(dura, 1), 100), None)
        junto += bytes(-len(junto) % 1024)
        return np.concatenate([*salen, detector(np.frombuffer(bytes(junto), np.int16).astype(np.float32) / 32768).ravel()]) if len(junto) > 1024 or salen else np.empty(0)
    avisar("cuadrando", 0, None)
    voz_ = con("pan=mono|c0=0.6*FC+0.2*FL+0.2*FR") if canales >= 6 else np.empty(0)
    voz_ = voz_ if len(voz_) else con()
    if not len(voz_):
        raise ErrorUsuario("No he podido sacar el sonido de este archivo. Puede que esté dañado.")
    return voz_


def sacar_voz(ruta, pista, canales, carpeta, ini, dura, avisar, seguir):
    """Como sacar_audio, pero solo la voz de ese rato: sin la música ni el ruido. Lee, separa y tira según va, que en estéreo una peli son gigas."""
    separa = voz.Separador(carpeta / modelos.MODELOS["voz"][2][0], HILOS)
    a_ritmo = av.AudioResampler("flt", "mono", RITMO)

    def con(*filtro):
        viene, junto, hecho, salen = _tuberia(ruta, pista, filtro, 2, voz.RITMO, seguir, ini, dura), bytearray(), 0, []

        def leer(n):
            while len(junto) < n * 4 and (t := next(viene, None)):
                junto.extend(t)
            x = np.frombuffer(bytes(junto[:n * 4]), np.int16)
            del junto[:n * 4]
            return x[:len(x) // 2 * 2].reshape(-1, 2).T.astype(np.float32) / 32768
        try:
            for x in separa.pasar(leer):
                seguir()
                f = av.AudioFrame.from_ndarray(np.ascontiguousarray(x.T.reshape(1, -1)), "flt", "stereo")
                f.sample_rate = voz.RITMO
                salen += [g.to_ndarray().ravel() for g in a_ritmo.resample(f)]
                hecho += x.shape[1]
                avisar(min(hecho / voz.RITMO / max(dura, 1), 1))
        finally:   # si se cancela, que no se quede ffmpeg esperando
            viene.close()
        return salen
    salen = con("pan=stereo|c0=0.6*FC+0.4*FL|c1=0.6*FC+0.4*FR") if canales >= 6 else []
    salen = salen or con()
    audio = np.concatenate([*salen, *(g.to_ndarray().ravel() for g in a_ritmo.resample(None))]) if salen else np.empty(0, np.float32)
    pico = float(np.abs(audio).max()) if len(audio) else 0
    return audio / pico * .95 if 0 < pico < .5 else audio


def sacar_subs(ruta, n, duracion, seguir):
    """Los subtítulos de esa pista, o None si no hay o son cuatro carteles sueltos."""
    p = subprocess.Popen([FFMPEG, "-v", "error", "-i", str(ruta), "-map", f"0:s:{n}", "-f", "srt", "-"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=SIN_VENTANA)
    try:
        while True:
            try:
                dicho, _ = p.communicate(timeout=.5)
                break
            except subprocess.TimeoutExpired:   # recorre el archivo entero: con uno de varios GB tarda
                seguir()
    except BaseException:
        p.kill()
        p.wait()
        raise
    subs = subtitulos.de_srt(dicho.decode("utf-8", "replace"))
    return None if not subs or (duracion > 600 and len(subs) < duracion / 60 * 2) else subs


# ---------- gráfica o procesador ----------

NVIDIA = modelos.DATOS / "nvidia"   # las librerías que pide la gráfica: 1,2 GB que solo se bajan si hay una
PIDE_NVIDIA = Path(__file__).resolve().parent / "requisitos-nvidia.txt"


def _preparar_nvidia():
    """Nadie busca las librerías ahí: se le enseñan al motor."""
    for base in (NVIDIA / "nvidia" / "cublas", NVIDIA / "nvidia" / "cudnn"):
        if sys.platform == "win32" and (base / "bin").is_dir():
            os.add_dll_directory(str(base / "bin"))
            os.environ["PATH"] = f"{base / 'bin'}{os.pathsep}{os.environ['PATH']}"
        elif sys.platform != "win32":
            for so in sorted((base / "lib").glob("*.so.*")):
                try:
                    ctypes.CDLL(str(so), mode=ctypes.RTLD_GLOBAL)
                except OSError:
                    pass



_preparar_nvidia()
HILOS = max(min(os.cpu_count() or 4, 4), (os.cpu_count() or 4) // 2)
_sin_grafica = False


def hay_grafica():
    try:
        return not _sin_grafica and ctranslate2.get_cuda_device_count() > 0
    except RuntimeError:
        return False


def falta_nvidia():
    if not hay_grafica():
        return False
    try:
        return (NVIDIA / "listo.txt").read_bytes() != PIDE_NVIDIA.read_bytes()
    except OSError:
        return True


def traer_nvidia(seguir):
    """Con pip, en su carpeta. Si no se puede, esta vez va con el procesador y a la próxima se vuelve a intentar."""
    python = Path(sys.executable).with_name("python.exe") if sys.platform == "win32" else sys.executable
    p = subprocess.Popen([str(python), "-m", "pip", "install", "-q", "--disable-pip-version-check", "--no-deps", "--upgrade", "--target", str(NVIDIA),
                          "-r", str(PIDE_NVIDIA)], stdin=subprocess.DEVNULL, creationflags=SIN_VENTANA)
    try:
        while p.poll() is None:
            seguir()
            time.sleep(.3)
    except BaseException:
        p.kill()
        p.wait()
        raise
    if p.returncode == 0:
        (NVIDIA / "listo.txt").write_bytes(PIDE_NVIDIA.read_bytes())
        _preparar_nvidia()


def preparar_grafica(avisar, seguir):
    if falta_nvidia():
        avisar("grafica", None, None)
        traer_nvidia(seguir)


def _maneras():
    if hay_grafica():
        puede = ctranslate2.get_supported_compute_types("cuda")
        yield from (("cuda", t) for t in ("int8_float16", "int8_float32", "int8") if t in puede)
    yield "cpu", "int8"


def _cargar(crear, probar):
    """Prueba con la gráfica y, si no puede (faltan librerías, no cabe…), con el procesador."""
    global _sin_grafica
    fallo = None
    for donde, tipo in _maneras():
        try:
            m = crear(donde, tipo)
            probar(m)
            return m
        except (RuntimeError, ValueError, OSError) as e:
            fallo = e
            print(f"{donde} {tipo}: {e}", file=sys.stderr)
            if donde == "cuda" and "memory" not in str(e).lower():
                _sin_grafica = True
    raise fallo


# ---------- escuchar ----------

def _clave(ruta, pista, habla, calidad):
    s = os.stat(ruta)
    return hashlib.sha256(f"{Path(ruta).resolve()}|{s.st_size}|{s.st_mtime_ns}|{pista}|{habla}|{calidad}|3".encode()).hexdigest()[:32]


# Medido con frases reales y ruido encima: por debajo de .5 casi todas están mal; de .5 a .7, una de cada cuatro; por encima de .8, ninguna
INVENTADO, DUDOSO = .45, .7


def repasar(m, audio, idioma, palabras, avisar, seguir):
    """Segunda escucha, solo de lo que hace falta y aislado del resto: donde hay voz y no salió texto, y donde salió con dudas."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    dura = len(audio) / RITMO
    zonas = []
    for v in get_speech_timestamps(audio, VadOptions(threshold=.35, min_silence_duration_ms=400, speech_pad_ms=200)):
        va, fin = v["start"] / RITMO, v["end"] / RITMO
        for p in [p for p in palabras if p.fin > va and p.ini < fin] + [Palabra(fin, fin, "")]:
            if p.ini - va > 1.2:
                zonas.append([va, p.ini])
            va = max(va, p.fin)
    zonas += [[f[0].ini, f[-1].fin] for f in subtitulos.frases(palabras) if subtitulos.seguridad(f) < DUDOSO]
    juntas = []
    for a, b in sorted(zonas):
        if juntas and a - juntas[-1][1] < .5:
            juntas[-1][1] = max(b, juntas[-1][1])
        else:
            juntas.append([a, b])
    # con tope, para que una película ruidosa no tarde el doble: primero lo más largo
    juntas = sorted(sorted(juntas, key=lambda z: z[0] - z[1])[:max(10, int(dura / 60))])
    for i, (a, b) in enumerate(juntas):
        seguir()
        avisar("repasando", 100 * i / len(juntas), None)
        de = max(a - .4, 0)
        trozos, _ = m.transcribe(audio[int(de * RITMO):int((b + .4) * RITMO)], language=idioma, beam_size=5, word_timestamps=True,
                                 vad_filter=False, condition_on_previous_text=False)
        dentro = lambda p: a - .1 <= (p.ini + p.fin) / 2 <= b + .1
        nuevas = [Palabra(round(de + float(p.start), 2), round(de + float(min(p.end, p.start + 2)), 2), p.word, round(float(p.probability), 2))
                  for t in trozos for p in t.words or [] if p.word.strip()]
        nuevas, viejas = [p for p in nuevas if dentro(p)], [p for p in palabras if dentro(p)]
        texto = subtitulos.unir(nuevas)
        pide = subtitulos.seguridad(viejas) + .08 if viejas else .6
        if len(texto) > 5 and subtitulos.seguridad(nuevas) >= pide and not subtitulos.en_bucle(texto) and not subtitulos.INVENTOS.search(texto) \
                and sum(p.seg - INVENTADO for p in nuevas) > sum(p.seg - INVENTADO for p in viejas):
            palabras = sorted([p for p in palabras if not dentro(p)] + nuevas, key=lambda p: p.ini)
    return palabras


apuntar_ya = None   # mientras escucha: deja apuntado por dónde va, para cuando hay que cerrar sin esperar


def escuchar(ruta, pista, canales, habla, calidad, avisar, seguir, nombres=(), limpia="no"):
    """(idioma, frases). avisar(fase, porcentaje, texto) cuenta cómo va. «nombres»: los propios que se sabe que salen. «limpia»: si se separa la voz de la música, «si», «no» o «auto», donde haga falta."""
    cargado = []
    try:
        idioma, frases = _escuchar(ruta, pista, canales, habla, calidad, avisar, seguir, cargado)
    except NadieHabla:
        if limpia == "no":
            raise
        idioma, frases = habla, []
    if limpia != "no":
        try:
            idioma, frases = _sin_musica(ruta, pista, canales, habla, calidad, limpia == "si", idioma, frases, avisar, seguir, cargado)
        except Cancelado:
            raise
        except Exception as e:   # sin conexión, sin memoria…: en automático es un extra, y lo ya escuchado vale
            if limpia == "si" or not frases:
                raise
            traceback.print_exception(e)
    if not frases:
        raise NadieHabla("No oigo a nadie hablar en ese audio.")
    if not nombres or not any(_suenan(f, nombres) for f in frases):
        return idioma, frases
    if len(cargado) < 2:   # ya se había escuchado otro día, o se ha quitado de la memoria
        carpeta = modelos.traer(calidad, lambda p: avisar("bajando", p, None), seguir)
        avisar("preparando", None, None)
        preparar_grafica(avisar, seguir)
        cargado[:] = cargado[0] if cargado else _cargar_oido(carpeta), sacar_audio(ruta, pista, canales, seguir)
    return idioma, oir_nombres(*cargado, idioma, frases, nombres, avisar, seguir)


def _sin_musica(ruta, pista, canales, habla, calidad, siempre, idioma, frases, avisar, seguir, cargado):
    """Los ratos que no se han oído claros («siempre»: todos) se escuchan otra vez con la voz separada, y de cada cosa se queda la escucha más
    segura. Medido con música de verdad encima: de 25 fallos por cada 100 palabras a 20. Donde se oía bien no cambia nada: por eso no se toca."""
    palabras = [p for f in frases for p in f]
    dura = mirar(ruta)["duracion"] or (palabras[-1].fin + 30 if palabras else 0)
    ratos = subtitulos.ratos_flojos(palabras, dura, siempre or not palabras)
    total, hecho = sum(b - a for a, b in ratos), 0
    for a, b in ratos:
        seguir()
        pct = lambda parte: avisar("limpiando", 100 * (hecho + (b - a) * parte) / total, None)
        pct(0)
        guardado = OIDOS / (_clave(ruta, pista, habla, f"{calidad}|voz|{a:.2f}|{b:.2f}") + ".json")   # si se corta, no se repite
        try:
            d = json.loads(guardado.read_text(encoding="utf-8"))
            suyo, otra = d["idioma"], [Palabra(*p) for p in d["palabras"]]
        except (OSError, ValueError, KeyError, TypeError):
            carpeta = modelos.traer("voz", lambda p: avisar("bajando", p, None), seguir)
            oido = modelos.traer(calidad, lambda p: avisar("bajando", p, None), seguir)
            del cargado[1:]   # el audio entero, fuera de la memoria
            audio = sacar_voz(ruta, pista, canales, carpeta, a, b - a, lambda p: pct(p * .6), seguir)
            if not cargado:
                preparar_grafica(avisar, seguir)
                cargado.append(_cargar_oido(oido))
            suyo, otra = idioma, []
            if len(audio) > RITMO // 2:
                trozos, info = _transcribir(cargado[0], audio, idioma)
                suyo = info.language
                for t in trozos:
                    seguir()
                    otra += _palabras(t, 0, otra)
                    pct(.6 + .3 * min(float(t.end) / (b - a), 1))
                otra = repasar(cargado[0], audio, suyo, otra, lambda _, p, __: pct(.9 + p / 1000), seguir) if otra else otra
            otra = [Palabra(round(p.ini + a, 2), round(p.fin + a, 2), p.texto, p.seg) for p in otra]
            guardado.write_text(json.dumps({"idioma": suyo, "palabras": [[p.ini, p.fin, p.texto, p.seg] for p in otra]}, ensure_ascii=False), encoding="utf-8")
        hecho += b - a
        if otra:
            idioma = idioma or suyo
            dentro = lambda p: a <= (p.ini + p.fin) / 2 < b
            palabras = sorted([p for p in palabras if not dentro(p)] + subtitulos.la_mejor([p for p in palabras if dentro(p)], otra), key=lambda p: p.ini)
    return idioma, [f for f in subtitulos.frases(palabras) if subtitulos.seguridad(f) >= INVENTADO] if ratos else frases


def _suenan(frase, nombres):
    """[(parecido, nombre)] de los que podrían estar mal oídos en esta frase."""
    salen = []
    llanos = [aprender.llano(p.texto) for p in frase]
    for x in nombres:
        q, k, mejor = aprender.llano(x), len(x.split()), 0
        for i in range(len(frase)):
            for j in range(i + max(1, k - 1), min(len(frase), i + k + 1) + 1):
                t = "".join(llanos[i:j])
                if t == q:   # este ya está bien
                    mejor = 0
                    break
                if abs(len(t) - len(q)) <= max(len(q) * .6, 2):
                    r = SequenceMatcher(None, t, q).ratio()
                    if r >= .75 or (r >= .55 and min(p.seg for p in frase[i:j]) < .6):
                        mejor = max(mejor, r)
            else:
                continue
            break
        if mejor:
            salen.append((mejor, x))
    return salen


def oir_nombres(m, audio, idioma, frases, nombres, avisar, seguir):
    """Vuelve a oír, diciéndole los nombres, solo las frases donde algo se les parece. Y de ahí coge el nombre y nada más:
    si se le dicen desde el principio acierta los nombres, pero a veces se salta frases enteras (medido)."""
    van = sorted(((max(r for r, _ in s), i, s) for i, f in enumerate(frases) if (s := _suenan(f, nombres))), reverse=True)
    van = van[:max(20, int(len(audio) / RITMO / 60))]
    frases = list(frases)
    for n, (_, i, suenan) in enumerate(van):
        seguir()
        avisar("nombres", 100 * n / len(van), None)
        f = frases[i]
        de, a = max(f[0].ini - .4, 0), f[-1].fin + .4
        trozos, _ = m.transcribe(audio[int(de * RITMO):int(a * RITMO)], language=idioma, beam_size=5, word_timestamps=True, vad_filter=False,
                                 condition_on_previous_text=False, temperature=0, hotwords=", ".join(x for _, x in suenan))
        otra = [Palabra(round(de + float(p.start), 2), round(de + float(p.end), 2), p.word, round(float(p.probability), 2))
                for t in trozos for p in t.words or [] if p.word.strip()]
        frases[i] = subtitulos.solo_nombres(f, otra, [aprender.llano(y) for _, x in suenan for y in x.split()], aprender.llano)
    return frases


def _cargar_oido(carpeta):
    from faster_whisper import WhisperModel
    return _cargar(lambda d, t: WhisperModel(str(carpeta), device=d, compute_type=t, cpu_threads=HILOS, local_files_only=True),
                   lambda m: m.detect_language(np.zeros(RITMO, np.float32)))


def _transcribir(m, audio, idioma):
    return m.transcribe(
        audio, language=idioma, beam_size=5, word_timestamps=True,
        vad_filter=True, vad_parameters={"min_silence_duration_ms": 700},
        # sin arrastrar el texto anterior: en películas evita que se quede repitiendo la misma frase
        condition_on_previous_text=False, hallucination_silence_threshold=2,
        # el principio suele ser música y logos: para saber el idioma se escuchan varios trozos con voz
        language_detection_segments=8, language_detection_threshold=.8)


def _palabras(t, desde, antes):
    tramo = []
    for p in t.words or []:
        if p.word.strip():
            ini, fin = desde + float(p.start), desde + float(p.end)
            tramo.append(Palabra(round(ini, 2), round(min(fin, ini + 2), 2), p.word, round(float(p.probability), 2)))
    return subtitulos.recolocar(tramo, antes[-1].fin if antes else None)


def _escuchar(ruta, pista, canales, habla, calidad, avisar, seguir, cargado):
    global apuntar_ya
    guardado = OIDOS / (_clave(ruta, pista, habla, calidad) + ".json")
    try:
        d = json.loads(guardado.read_text(encoding="utf-8"))
        return d["idioma"], [[Palabra(*p) for p in f] for f in d["frases"]]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    medio = guardado.with_suffix(".medio")   # hasta dónde se llegó, si se quedó a medias
    try:
        d = json.loads(medio.read_text(encoding="utf-8"))
        idioma, desde, palabras = d["idioma"], float(d["hasta"]), [Palabra(*p) for p in d["palabras"]]
    except (OSError, ValueError, KeyError, TypeError):
        idioma, desde, palabras = habla, 0.0, []
    preparar_grafica(avisar, seguir)
    carpeta = modelos.traer(calidad, lambda p: avisar("bajando", p, None), seguir)
    avisar("preparando", None, None)
    audio = sacar_audio(ruta, pista, canales, seguir)
    seguir()

    m = _cargar_oido(carpeta)
    seguir()
    dura, hasta, visto = len(audio) / RITMO, desde, time.monotonic()
    trozos, info = ((), None) if idioma and dura - desde < .5 else _transcribir(m, audio[int(desde * RITMO):], idioma)
    OIDOS.mkdir(parents=True, exist_ok=True)

    def apuntar():
        if hasta <= desde:
            return
        nuevo = medio.with_suffix(".tmp")
        nuevo.write_text(json.dumps({"idioma": idioma, "hasta": hasta, "palabras": [[p.ini, p.fin, p.texto, p.seg] for p in palabras]},
                                    ensure_ascii=False), encoding="utf-8")
        nuevo.replace(medio)

    idioma = info.language if info else idioma
    avisar("escuchando", 100 * desde / dura, None)
    apuntar_ya = apuntar
    try:
        for t in trozos:
            seguir()
            palabras += _palabras(t, desde, palabras)
            hasta = desde + float(t.end)
            avisar("escuchando", min(100 * hasta / dura, 100), t.text.strip())
            if time.monotonic() - visto > 5:
                visto = time.monotonic()
                apuntar()
        hasta = dura
        apuntar()
        palabras = repasar(m, audio, idioma, palabras, avisar, seguir)
    except Cancelado:
        apuntar()
        raise
    finally:
        apuntar_ya = None
    cargado[:] = m, audio
    # con menos seguridad que esto casi siempre es inventado: mejor un hueco que una mentira
    frases = [f for f in subtitulos.frases(palabras) if subtitulos.seguridad(f) >= INVENTADO]
    if not frases:
        raise NadieHabla("No oigo a nadie hablar en ese audio.")
    guardado.write_text(json.dumps({"idioma": idioma, "frases": [[[p.ini, p.fin, p.texto, p.seg] for p in f] for f in frases]},
                                   ensure_ascii=False), encoding="utf-8")
    medio.unlink(missing_ok=True)
    return idioma, frases


# ---------- traducir ----------

TANDA = 16


def traducir(frases, de, idiomas_, avisar, seguir):
    """({idioma: frases traducidas, con los tiempos de las originales}, las que no han quedado bien ni a la cuarta)"""
    preparar_grafica(avisar, seguir)
    carpeta = modelos.traer("traductor", lambda p: avisar("bajando", p, None), seguir)
    avisar("traduciendo", 0, None)
    from tokenizers import Tokenizer
    sp = Tokenizer.from_file(str(carpeta / "tokenizer.json"))
    t = _cargar(lambda d, tipo: ctranslate2.Translator(str(carpeta), device=d, compute_type=tipo, intra_threads=HILOS),
                lambda t: t.translate_batch([sp.encode("<2es> Hi").tokens]))
    textos = [subtitulos.unir(f) for f in frases]
    unicos = list(dict.fromkeys(x.removeprefix("- ") for x in textos))   # el guion de los diálogos se le quita y se le vuelve a poner
    orden = sorted(unicos, key=len)          # los parecidos de largo juntos: va bastante más rápido
    salen, malas, total, hecho = {}, set(), len(unicos) * len(idiomas_), 0
    for a in idiomas_:
        hechas, sabida = {}, aprender.frases_sabidas(de, a)
        for i in range(0, len(orden), TANDA):
            seguir()
            tanda = orden[i:i + TANDA]
            trozos = [sp.encode(f"<2{a}> {x}").tokens for x in tanda]
            # a las frases cortas no se les premia lo largo, que les añade cosas; a las demás sí, que si no se come trozos
            premio = 0 if max(map(len, trozos)) <= 12 else 1
            rs = t.translate_batch(trozos, beam_size=4, num_hypotheses=4, length_penalty=premio, max_decoding_length=min(max(map(len, trozos)) * 2 + 10, 250))
            for x, r in zip(tanda, rs):
                # de las cuatro mejores, la primera que no huela mal
                opciones = [re.sub(r"^[-–—]\s*", "", sp.decode([sp.token_to_id(p) for p in h], skip_special_tokens=True).strip()) for h in r.hypotheses]
                hechas[x] = min(opciones, key=lambda o: subtitulos.faltas(x, o)) or x
                if suya := sabida(x):   # así lo dejaste tú la última vez
                    hechas[x] = suya
                    continue
                if subtitulos.faltas(x, hechas[x]) > 1:
                    malas.add(x)
                hechas[x] = subtitulos.pulir(hechas[x], a, x)
            hecho += len(tanda)
            avisar("traduciendo", 100 * hecho / total, hechas[tanda[-1]])
        salen[a] = [subtitulos.repartir("- " * x.startswith("- ") + hechas[x.removeprefix("- ")], f[0].ini, f[-1].fin) for x, f in zip(textos, frases)]
    return salen, [i for i, x in enumerate(textos) if x.removeprefix("- ") in malas]


def dudas(frases, malas, traducidas):
    """[{t, texto, por}]: lo que conviene mirar, con su segundo. «texto» es lo que va a salir en pantalla."""
    salen = []
    for i, (f, g) in enumerate(zip(frases, traducidas)):
        por = "oido" if subtitulos.seguridad(f) < DUDOSO or subtitulos.nombre_dudoso(f) else "traduccion" if i in malas else None
        if por:
            salen.append({"t": f[0].ini, "fin": f[-1].fin, "texto": subtitulos.unir(g)[:200], "por": por,
                          "original": None if g is f else subtitulos.unir(f)[:300]})
    return salen[:300]


# ---------- corregir ----------

def trozo(ruta, pista, ini, fin):
    """Ese rato de la película, en .wav, para oírlo."""
    p = subprocess.run([FFMPEG, "-v", "error", "-ss", f"{max(ini, 0):.2f}", "-t", f"{fin - max(ini, 0):.2f}", "-i", str(ruta), "-map", f"0:a:{pista}",
                        "-ac", "1", "-ar", "24000", "-f", "s16le", "-"], stdin=subprocess.DEVNULL, capture_output=True, creationflags=SIN_VENTANA, timeout=60)
    if p.returncode or len(p.stdout) < 1000:
        raise ErrorUsuario("No he podido sacar el sonido de ese trozo.")
    sale = io.BytesIO()   # la cabecera la pone Python: ffmpeg, sin archivo, no sabe lo que va a durar
    with wave.open(sale, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(p.stdout)
    return sale.getvalue()


SUELTOS = {".srt", ".ass", ".ssa", ".vtt"}
# lo que más sale en cada idioma: así se nota con qué alfabeto se guardó un archivo viejo
ALFABETOS = [("cp932", "のいてにたなはをかるとしよ"), ("gb18030", "的我是你了不在有他这"), ("big5", "的我是你了不在有他這"), ("cp949", "이다는을에가지고하어"), ("cp1251", "оеаинтслвр"), ("cp1253", "αοειτνσρκ")]


def _descifrar(crudo):
    for alfabeto in ("utf-8-sig", *(["utf-16"] if crudo[:2] in (b"\xff\xfe", b"\xfe\xff") else [])):
        try:
            return crudo.decode(alfabeto)
        except UnicodeDecodeError:
            pass
    mejor, texto = .2, crudo.decode("cp1252", errors="replace")   # el de casi toda Europa
    for alfabeto, corrientes in ALFABETOS:
        try:
            t = crudo.decode(alfabeto)
        except UnicodeDecodeError:
            continue
        raras = [c for c in t if ord(c) > 127]
        nota = sum(c in corrientes for c in raras) / max(len(raras), 1)
        if len(raras) > len(t) * .1 and nota > mejor:
            mejor, texto = nota, t
    return texto


def leer_suelto(ruta):
    """(subtítulos, idioma o None) de un archivo que te has bajado."""
    ruta = Path(ruta)
    if ruta.stat().st_size > 20_000_000:
        raise ErrorUsuario("Es demasiado grande para ser unos subtítulos.")
    texto = _descifrar(ruta.read_bytes())
    if ruta.suffix.lower() != ".srt":
        p = subprocess.run([FFMPEG, "-v", "error", "-f", "webvtt" if ruta.suffix.lower() == ".vtt" else "ass", "-i", "pipe:0", "-f", "srt", "-"],
                           input=texto.encode("utf-8"), capture_output=True, creationflags=SIN_VENTANA, timeout=60)
        subs = subtitulos.de_srt(p.stdout.decode("utf-8", "replace"))
    else:
        subs = [s for s in sorted(subtitulos.leer(texto), key=lambda s: s.ini) if s.texto and s.fin > s.ini]
    if len(subs) < 3:
        raise ErrorUsuario("No encuentro subtítulos en ese archivo.")
    marca = re.split(r"[._\-\s\[\]()]+", ruta.stem.rstrip("])"))[-1]
    return subs, adivinar(" ".join(s.texto for s in subs)) or de_etiqueta(marca if len(marca) < 4 else None)


def leer_srt(ruta):
    crudo = Path(ruta).read_bytes()
    try:
        return subtitulos.leer(crudo.decode("utf-8-sig"))
    except UnicodeDecodeError:   # guardado con un editor viejo
        return subtitulos.leer(crudo.decode("cp1252", errors="replace"))


def escribir_srt(ruta, subs):
    """De golpe: si algo falla a mitad, se queda el de antes."""
    medio = Path(f"{ruta}.parte")
    try:
        medio.write_text(subtitulos.a_srt(subs), encoding="utf-8-sig", newline="\r\n")
        medio.replace(ruta)
    finally:
        medio.unlink(missing_ok=True)


# ---------- guardar ----------

def hueco(carpeta, base, fin):
    """Un nombre que no exista todavía, para no pisar nunca nada."""
    for i in range(1, 1000):
        r = Path(carpeta) / f"{base}{f' ({i})' if i > 1 else ''}{fin}"
        try:
            r.open("x").close()
            return r
        except FileExistsError:
            continue
    raise ErrorUsuario("Hay demasiados archivos con ese nombre.")


def meter_dentro(ruta, srts, destino, seguir, cambia=0):
    """Copia la película a un .mkv con los subtítulos dentro. No recomprime nada: la imagen queda igual. «cambia»: cuántos de los suyos deja fuera."""
    with av.open(Path(ruta)) as c:
        antiguos = [s.codec_context.name if s.codec_context else "" for s in c.streams.subtitles][cambia:]
    orden = [FFMPEG, "-v", "error", "-y", "-fflags", "+genpts", "-i", str(ruta)]
    for _, s in srts:
        orden += ["-i", str(s)]
    orden += ["-map", "0:V?", "-map", "0:a"]
    for i in range(len(srts)):
        orden += ["-map", str(i + 1)]
    orden += ["-map", "0:s?", *(x for i in range(cambia) for x in ("-map", f"-0:s:{i}")), "-map", "0:t?", "-c", "copy"]
    for i, (idioma, _) in enumerate(srts):
        orden += [f"-c:s:{i}", "srt", f"-metadata:s:s:{i}", f"language={tres_letras(idioma)}",
                  f"-metadata:s:s:{i}", f"title={nombre(idioma)} (Atomic Sub)", f"-disposition:s:{i}", "default" if i == 0 else "0"]
    for j, codec in enumerate(antiguos):
        k = len(srts) + j
        orden += [f"-disposition:s:{k}", "0"]
        if codec in ("mov_text", "webvtt"):   # estos no caben tal cual en un mkv
            orden += [f"-c:s:{k}", "srt"]
    p = subprocess.Popen([*orden, "-f", "matroska", str(destino)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.PIPE, creationflags=SIN_VENTANA)
    try:
        while True:
            try:
                _, dicho = p.communicate(timeout=.5)
                break
            except subprocess.TimeoutExpired:
                seguir()
    except BaseException:
        p.kill()
        p.wait()
        raise
    if p.returncode:
        dicho = dicho.decode(errors="replace")
        print(dicho, file=sys.stderr)
        raise ErrorUsuario("No queda sitio en el disco para la copia." if "No space left" in dicho else "No he podido meter los subtítulos dentro del vídeo.")


def que_salen(idiomas_, hablado, dos):
    """Los idiomas de los archivos. Con los dos a la vez, el original ya va en los demás."""
    salen = list(dict.fromkeys(hablado if i == "original" else i for i in idiomas_))
    return [i for i in salen if i != hablado] or salen if dos else salen


def componer(listas, hablado, idioma, dos):
    """Lo que va al archivo de ese idioma."""
    return subtitulos.dos_a_la_vez(listas[hablado], listas[idioma]) if dos and idioma != hablado else listas[idioma]


def de_los_que_trae(ruta, elegido, idioma, subs, duracion, idiomas_, avisar, seguir, dos=False):
    """(idioma, {idioma: subtítulos}, dudas) sin escuchar nada, o None si esa pista no sirve."""
    avisar("sacando", None, None)
    base = sacar_subs(ruta, elegido, duracion, seguir)
    if not base:
        return None
    return _traducir_subs(base, ruta, idioma, subs, duracion, idiomas_, avisar, seguir, dos)


def poner_en_hora(ruta, srt, a, t, avisar, seguir):
    """Lo mismo, con unos que te has bajado: primero se cuadran con lo que se oye."""
    pista = a["pistas"][t["pista"]]
    subs = leer_srt(srt)
    c = cuadrar.cuadrar(subs, cuando_hablan(ruta, t["pista"], pista["canales"], a["duracion"], avisar, seguir), seguir)
    if not c or not c.vale:
        raise ErrorUsuario("Esos subtítulos no cuadran con lo que se oye. Puede que sean de otra película o de una versión muy distinta.")
    print(f"Cuadrados: ritmo {c.ritmo:.4f}, acierto {c.acierto:.2f}, tramos {[(i, round(d, 2)) for i, d in c.tramos]}", flush=True)
    t["cuadre"] = cuadrar.contar(c)
    base = subs if t["cuadre"] == "ya iban en hora" else [s for s in c.subs if s.fin > .1]
    return _traducir_subs(base, ruta, t["suelto"]["idioma"] or t["habla"], [], a["duracion"], t["idiomas"], avisar, seguir, t.get("dos"))


def _traducir_subs(base, ruta, idioma, subs, duracion, idiomas_, avisar, seguir, dos=False):
    pedidos = que_salen(idiomas_, idioma, dos)
    listas = {idioma: base}
    for i in pedidos:   # si ya viene hecho en ese idioma, mejor que traducirlo
        n = None if i in listas else elegir_sub([s for s in subs if s["idioma"] == i], i)
        if n is not None and (hechos := sacar_subs(ruta, n, duracion, seguir)):
            listas[i] = hechos
    dudosas = []
    if faltan := [i for i in pedidos if i not in listas]:
        frases = subtitulos.frases_de_subs(subtitulos.de_srt(subtitulos.a_srt(base)))
        if not frases:
            return None
        hechas, malas = traducir(frases, idioma, faltan, avisar, seguir)
        listas.update(subtitulos.montar_juntos({idioma: frases, **hechas}) if dos else {i: subtitulos.montar(f) for i, f in hechas.items()})
        dudosas = dudas(frases, malas, hechas[faltan[0]])
    return idioma, listas, dudosas


def subtitular(ruta, a, t, carpeta, avisar, seguir):
    """Todo el recorrido. Devuelve (idioma de partida, si sale de los subtítulos que traía, archivos, dudas). t["idiomas"] lleva códigos y «original»."""
    idiomas_, dentro, dos = t["idiomas"], t["dentro"] and a["video"], t.get("dos", False)
    ruta = Path(ruta)
    if not ruta.is_file():
        raise ErrorUsuario("El archivo ya no está donde estaba.")
    suelto = modelos.DATOS / "temporal" / f"{t['id']}.srt" if t.get("suelto") else None
    trae = poner_en_hora(ruta, suelto, a, t, avisar, seguir) if suelto else t["sub"] is not None and de_los_que_trae(ruta, t["sub"], a["subs"][t["sub"]]["idioma"] or t["habla"], a["subs"], a["duracion"],
                                                    idiomas_, avisar, seguir, t.get("dos"))
    if trae:
        hablado, listas, dudosas = trae
    else:
        # si los que traía no valen, el idioma que se dijo era el de ellos, no el del audio
        hablado, frases = escuchar(ruta, t["pista"], a["pistas"][t["pista"]]["canales"], t["habla"] if t["sub"] is None else None, t["calidad"], avisar, seguir, t.get("nombres") or (), t.get("limpia", "no"))
        gc.collect()   # el oído, fuera de la memoria antes de traer al traductor
        faltan = [i for i in dict.fromkeys(idiomas_) if i not in ("original", hablado)]
        hechas, malas = traducir(frases, hablado, faltan, avisar, seguir) if faltan else ({}, [])
        listas = subtitulos.montar_juntos({hablado: frases, **hechas}) if dos and hechas else {i: subtitulos.montar(f) for i, f in {hablado: frases, **hechas}.items()}
        dudosas = dudas(frases, malas, hechas[faltan[0]] if faltan else frases)
    pedidos = que_salen(idiomas_, hablado, dos)
    avisar("guardando", None, None)
    hechos = []
    try:
        for i in pedidos:
            # si el que no cuadraba está al lado, que se distingan
            r = hueco(carpeta, ruta.stem + " (cuadrado)" * bool(suelto and (Path(carpeta) / f"{ruta.stem}.{i}.srt").exists()), f".{i}.srt")
            hechos.append((i, r))
            # con BOM: si no, algunas teles y reproductores viejos destrozan los acentos
            r.write_text(subtitulos.a_srt(componer(listas, hablado, i, dos)), encoding="utf-8-sig", newline="\r\n")
        if dudosas and (dentro or dos):   # para corregirlas: cada idioma por su lado, y sin tener que sacarlos del vídeo
            for i in {*pedidos, *([hablado] if dos else [])}:
                escribir_srt(modelos.DATOS / "temporal" / f"{t['id']}.{i}.srt", listas[i])
        if not dentro:
            return hablado, bool(trae), [str(r) for _, r in hechos], dudosas
        peli = hueco(carpeta, f"{ruta.stem} (subtitulada)", ".mkv")
        try:
            meter_dentro(ruta, hechos, peli, seguir)
        except BaseException:
            peli.unlink(missing_ok=True)
            raise
        for _, r in hechos:
            r.unlink()
        return hablado, bool(trae), [str(peli)], dudosas
    except BaseException:
        for _, r in hechos:
            r.unlink(missing_ok=True)
        raise
