"""Lo que la app aprende de ti: los nombres que salen en cada serie y las frases que le has corregido. Se queda en tu ordenador."""
import json
import re
import threading
import unicodedata

import modelos

ARCHIVO = modelos.DATOS / "aprendido.json"
MAX_NOMBRES = 40
_cerrojo = threading.RLock()

EPISODIO = re.compile(r"[\s._\-(\[]*(?:s\d{1,2}[\s._]*e\d|\d{1,2}x\d{2}|(?:19|20)\d\d(?!\d)|(?:cap[ií]tulo|episod[ei]o?|ep|cap|t|temporada|season)[\s._]*\d|-\s*\d{1,3}(?!\d)|\d{3,4}p).*$", re.I)


def llano(texto):
    """Sin acentos, mayúsculas ni signos, para comparar."""
    return re.sub(r"[\W_]", "", "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if not unicodedata.combining(c)))


def serie(archivo):
    """«Mi serie S01E02 [1080p].mkv» y «Mi.serie.1x03.mkv» son la misma."""
    base = re.sub(r"^\s*\[[^\]]*\]", "", re.sub(r"\.\w{2,4}$", "", archivo))
    return llano(EPISODIO.sub("", base)) or llano(base) or "?"


def _leer():
    try:
        d = json.loads(ARCHIVO.read_text(encoding="utf-8"))
        return {"nombres": dict(d["nombres"]), "frases": dict(d["frases"])}
    except (OSError, ValueError, KeyError, TypeError):
        return {"nombres": {}, "frases": {}}


def _escribir(d):
    medio = ARCHIVO.with_suffix(".tmp")
    medio.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    medio.replace(ARCHIVO)


# ---------- nombres ----------

def limpiar(nombres):
    salen = {}
    for n in nombres:
        n = " ".join(re.sub(r"[^\w\s'’.-]", " ", n).split())[:40]
        if len(llano(n)) > 2:
            salen.setdefault(llano(n), n)
    return list(salen.values())[:MAX_NOMBRES]


def nombres(archivo):
    with _cerrojo:
        return _leer()["nombres"].get(serie(archivo), [])


def poner_nombres(archivo, lista):
    with _cerrojo:
        d = _leer()
        d["nombres"].pop(serie(archivo), None)
        if lista := limpiar(lista):
            d["nombres"][serie(archivo)] = lista
        _escribir(d)


def nombres_nuevos(antes, texto):
    """Los nombres propios que has puesto tú: con mayúscula sin empezar frase, y que antes no estaban."""
    habia = {llano(p) for p in antes.split()}
    salen, actual, empieza = [], [], True
    for p in texto.split():
        limpio = p.strip("\"'“”‘’«»()[]¿?¡!.,;:…-–—")
        nuevo = not empieza and limpio[:1].isupper() and not limpio.isupper() and len(llano(limpio)) > 2 and llano(limpio) not in habia
        if nuevo:
            actual.append(limpio)
        if actual and (not nuevo or p[-1:] in ".,;:!?…"):
            salen.append(" ".join(actual))
            actual = []
        empieza = p[-1:] in ".!?…:" or p in ("-", "–", "—")
    return limpiar([*salen, " ".join(actual)])


# ---------- frases ----------

def _clave(de, a, frase):
    return f"{de}|{a}|{' '.join(re.findall(r'[^\W_]+|[?!]', frase.lower()))}"


def apuntar_frase(de, a, frase, texto):
    with _cerrojo:
        d = _leer()
        k = _clave(de, a, frase)
        veces = d["frases"].get(k, [None, 0])
        d["frases"].pop(k, None)
        d["frases"][k] = [texto, veces[1] + 1 if veces[0] == texto else 1]
        d["frases"] = dict(list(d["frases"].items())[-5000:])
        _escribir(d)


def frases_sabidas(de, a):
    """Función que da tu traducción de una frase, o None. Las muy cortas («Right.») cambian con la escena: hacen falta dos veces iguales."""
    with _cerrojo:
        d = _leer()["frases"]

    def sabida(frase):
        v = d.get(_clave(de, a, frase))
        return v[0] if v and (v[1] > 1 or len(frase.split()) > 3) else None
    return sabida
