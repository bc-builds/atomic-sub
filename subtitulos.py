"""De palabras con su tiempo a subtítulos que se leen bien: frases enteras, dos líneas como mucho y tiempo para leerlas."""
import math
import re
from dataclasses import dataclass
from difflib import SequenceMatcher

LINEA = 42            # letras por línea; en chino, japonés y coreano, la mitad
MAX_SEG = 7.0         # lo que aguanta un subtítulo en pantalla
MIN_SEG = 1.0
LECTURA = 17          # letras por segundo que se leen sin agobio
HUECO = 0.08          # respiro entre un subtítulo y el siguiente
PAUSA = 1.0           # un silencio así separa frases aunque no haya punto
MAX_FRASE, MAX_FRASE_SEG = 300, 20.0

FIN = re.compile(r"""[.?!…。？！]+["'”’»)\]」』]*$""")
COMA = re.compile(r"""[,;:、，；：—–]["'”’»)\]]*$""")
ABREVIATURA = re.compile(r"(?:^|\s)(?:mrs?|ms|dr|dra|sr|sra|srta|st|jr|prof|vs|etc|m|mme|mlle|hr|\w)\.$", re.I)
ANCHO = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
# Lo que Whisper se inventa en los silencios y los créditos: lo aprendió de subtítulos de internet
INVENTOS = re.compile(
    r"amara\.org|subt[ií]tulos (?:realizados|creados|por)|sous-titr\w+ (?:réalisé|par|société)|untertitel (?:im auftrag|von|der)|"
    r"sottotitoli (?:creati|a cura)|legendas pela|subtitles by|captions? by|opensubtitles|"
    r"^\W*(?:thanks?(?: you)?(?: so much)? for watching|gracias por ver el v[ií]deo|ご視聴ありがとうございました|字幕由.*|시청해 ?주셔서 감사합니다)\W*$", re.I)


@dataclass
class Palabra:
    ini: float
    fin: float
    texto: str   # con su espacio delante, si lo lleva
    seg: float = 1.0   # lo segura que está de haberla oído bien, de 0 a 1


@dataclass
class Sub:
    ini: float
    fin: float
    texto: str


def unir(palabras):
    return re.sub(r"\s+", " ", "".join(p.texto for p in palabras)).strip()


def seguridad(palabras):
    return sum(p.seg for p in palabras) / max(len(palabras), 1)


def nombre_dudoso(palabras, menos=.5):
    """¿Hay un nombre propio (con mayúscula, sin empezar frase) que no se ha oído claro?"""
    return any(re.match(r"\W*[^\W\d_]", p.texto) and p.texto.strip("\"'“‘«¿¡-– ")[:1].isupper() and len(p.texto.strip()) > 2 and p.seg < menos
               and not FIN.search(antes.texto) for antes, p in zip(palabras, palabras[1:]))


def en_bucle(texto):
    """Whisper y el traductor, cuando se pierden, repiten lo mismo una y otra vez."""
    t = re.findall(r"\w+", texto.lower())
    tres = list(zip(t, t[1:], t[2:]))
    return any(a == b == c == d for a, b, c, d in zip(t, t[1:], t[2:], t[3:])) or (len(tres) > 5 and len(set(tres)) < len(tres) * .6) \
        or bool(re.search(r"(.{2,12}?)\1{4,}", texto))


def faltas(origen, traducido):
    """Cuántas cosas huelen mal en una traducción: números cambiados, frases de más o de menos, bucles, trozos perdidos…"""
    cifras = lambda x: sorted(re.findall(r"\d+", re.sub(r"(?<=\d)[.,\s](?=\d{3}\b)", "", x)))
    trozos = lambda x: len(re.findall(r"[.?!…。？！]+(?=\s|$|[\"”’»)])", ABREVIATURA.sub(" ", x))) or 1
    a, b = len(origen), len(traducido)
    denso = bool(ANCHO.search(origen))
    return (not re.search(r"\w", traducido)) * 5 + (not set(cifras(origen)) <= set(cifras(traducido))) * 2 + (trozos(traducido) > trozos(origen)) * 2 + (trozos(traducido) < trozos(origen)) \
        + (en_bucle(traducido) and not en_bucle(origen)) * 3 + (b > (7 if denso else 2.2) * a + 15) + (a > 25 and b < a * (.8 if denso else .4)) \
        + (origen == traducido and len(origen.split()) > 3)


def pulir(texto, idioma, origen=""):
    """Los descuidos del traductor con los signos: espacios antes del punto, «¿» y «¡» que faltan, la mayúscula del principio."""
    if idioma != "fr":   # en francés, el espacio antes de «?» y «!» va
        texto = re.sub(r"(?<=\w) +(?=[,.;:?!](?:\s|$))", "", texto)
    texto = re.sub(r"(?<=\d) ?: (?=\d\d\b)|(?<=\d) :(?=\d\d\b)", ":", texto)
    if idioma == "es":
        def abrir(m):
            f, signo = m[1], "¿" if "?" in m[2] else "¡"
            if re.search("[¿¡]", f) or not re.search(r"\w", f):
                return m[0]
            # desde la última frase acabada; dónde se abre a mitad de una no se puede saber, y al principio siempre vale
            i = max((x.end() for x in re.finditer(r"[.…]+(?=\s)", f) if not ABREVIATURA.search(f[:x.end()])), default=0)
            i += re.match(r"\W*", f[i:]).end()
            return f"{f[:i]}{signo}{f[i:]}{m[2]}"
        texto = re.sub(r"([^?!]*)([?!]+)(?!\w)", abrir, texto)
    if (m := re.match(r"\W*(\w)", texto)) and m[1].islower() and (o := re.match(r"\W*(\w)", origen)) and o[1].isupper() and "…" not in texto[:m.start(1)] and "..." not in texto[:m.start(1)]:
        texto = texto[:m.start(1)] + m[1].upper() + texto[m.end(1):]
    return texto


def ratos_flojos(palabras, dura, todos=False, rato=120):
    """[(ini, fin)] de lo que conviene escuchar otra vez, cortando en silencios. Medido: con un 3 % de palabras muy dudosas
    ya mejora siempre; con menos, casi nunca (la excepción: música floja que se come sílabas sin que se note en las dudas)."""
    cortes, huecos = [0.0], sorted({(b.ini - a.fin, (a.fin + b.ini) / 2) for a, b in zip(palabras, palabras[1:]) if b.ini - a.fin > .3}, reverse=True)
    while dura - cortes[-1] > rato * 1.5:
        ideal = cortes[-1] + rato
        cortes.append(round(next((m for _, m in huecos if abs(m - ideal) < rato / 3), ideal), 2))
    salen = []
    for a, b in zip(cortes, [*cortes[1:], round(max(dura, palabras[-1].fin if palabras else 0), 2)]):
        segs = [p.seg for p in palabras if a <= (p.ini + p.fin) / 2 < b]
        mal = sum(s < .5 for s in segs)
        if todos or (mal >= 2 and mal >= len(segs) * .03):
            if salen and salen[-1][1] == a and b - salen[-1][0] <= 600:
                salen[-1] = salen[-1][0], b
            else:
                salen.append((a, b))
    return salen


def la_mejor(una, otra, ventaja=.5):
    """De dos escuchas de lo mismo, en cada rato la más segura. En la duda, la primera."""
    ratos, salen = [], []
    for ini, fin in sorted((p.ini, p.fin) for p in una + otra):
        if ratos and ini - ratos[-1][1] < .3:
            ratos[-1][1] = max(ratos[-1][1], fin)
        else:
            ratos.append([ini, fin])
    vale = lambda ps: -math.inf if en_bucle(unir(ps)) else sum(p.seg - .45 for p in ps)
    i = j = 0
    una, otra = (sorted(ps, key=lambda p: p.ini + p.fin) for ps in (una, otra))
    for _, fin in ratos:
        a, b = i, j
        while i < len(una) and (una[i].ini + una[i].fin) / 2 <= fin:
            i += 1
        while j < len(otra) and (otra[j].ini + otra[j].fin) / 2 <= fin:
            j += 1
        A, B = una[a:i], otra[b:j]
        salen += B if vale(B) > vale(A) + ventaja else A
    return salen


def linea_max(texto):
    return LINEA // 2 if len(ANCHO.findall(texto)) > len(texto) / 3 else LINEA


def _gusto(antes):
    """Lo bien que queda cortar después de este texto: tras un punto o una coma sí; dejando colgado un «de la» o un «Sr.», no."""
    antes = antes.rstrip()
    if ABREVIATURA.search(antes):
        return -1
    if FIN.search(antes):
        return 1.2
    if COMA.search(antes):
        return .8
    return -.5 if re.search(r"(?:^|\s)[^\W\d]{1,3}$", antes) and not ANCHO.search(antes[-1:]) else 0


def _mejor_corte(ps, medio=.5):
    """Dónde partir una lista de palabras: cerca del medio (o de donde se diga), y mejor tras una coma o en una pausa."""
    largos = [len(p.texto) for p in ps]
    total, llevo, mejor, nota = sum(largos), 0, 1, -math.inf
    for i in range(1, len(ps)):
        llevo += largos[i - 1]
        n = -abs(llevo / total - medio) * 4 + _gusto(ps[i - 1].texto) + min(ps[i].ini - ps[i - 1].fin, 1)
        if n > nota:
            mejor, nota = i, n
    return mejor


def recolocar(tramo, antes):
    """Al quitar los silencios para escuchar, a veces la primera palabra de una frase se queda al otro lado del silencio, pegada a la frase de
    antes. Se nota: abre tramo, no hay respiro con lo anterior (que acaba en «antes») y el hueco viene justo detrás. Se lleva con las suyas."""
    for k in (1, 2):
        if antes is None or len(tramo) <= k or tramo[0].ini - antes > .5 or (k == 2 and not ANCHO.search(unir(tramo[:2]))):   # en japonés y chino van a trocitos
            break
        hueco = tramo[k].ini - tramo[k - 1].fin
        if hueco > .7 and not FIN.search(tramo[k - 1].texto) and not COMA.search(tramo[k - 1].texto):
            fin, salen = tramo[k].ini, []
            for p in reversed(tramo[:k]):
                ini = max(fin - min(p.fin - p.ini, .5), antes)
                salen.insert(0, Palabra(round(ini, 2), round(fin, 2), p.texto, p.seg))
                fin = ini
            return salen + tramo[k:]
    return tramo


def frases(palabras):
    """Agrupa las palabras en frases: es lo que se le da al traductor, que con trozos sueltos se pierde."""
    salen, actual = [], []

    def cerrar(ps):
        if len(ps) > 1 and (len(unir(ps)) > MAX_FRASE or ps[-1].fin - ps[0].ini > MAX_FRASE_SEG):
            c = _mejor_corte(ps)
            cerrar(ps[:c])
            cerrar(ps[c:])
        elif re.search(r"\w", unir(ps)) and not INVENTOS.search(unir(ps)):
            salen.append(ps)

    for p in palabras:
        if actual and p.ini - actual[-1].fin > PAUSA:
            cerrar(actual)
            actual = []
        actual.append(p)
        if FIN.search(p.texto) and not ABREVIATURA.search(unir(actual)):
            cerrar(actual)
            actual = []
    if actual:
        cerrar(actual)
    return salen


def repartir(texto, ini, fin):
    """Reparte una frase traducida, palabra a palabra, por el tiempo que duraba la original."""
    trozos = re.findall(r"\s*\S+", texto)
    total, llevo, salen = max(sum(map(len, trozos)), 1), 0, []
    for t in trozos:
        a = ini + (fin - ini) * llevo / total
        llevo += len(t)
        salen.append(Palabra(a, ini + (fin - ini) * llevo / total, t))
    return salen


def montar(lista_frases):
    """Convierte frases en subtítulos con sus tiempos definitivos."""
    subs = []

    def partir(ps):
        t = unir(ps)
        if len(ps) > 1 and (len(t) > 2 * linea_max(t) or ps[-1].fin - ps[0].ini > MAX_SEG):
            c = _mejor_corte(ps)
            partir(ps[:c])
            partir(ps[c:])
        elif t:
            subs.append(Sub(ps[0].ini, ps[-1].fin, t))

    for f in lista_frases:
        partir(f)
    subs.sort(key=lambda s: s.ini)

    # los muy cortos y pegados van juntos, para que no parpadeen
    juntos = []
    for s in subs:
        a = juntos[-1] if juntos else None
        if a and s.ini - a.fin < .4 and s.fin - a.ini <= MAX_SEG and min(a.fin - a.ini, s.fin - s.ini) < 1.2 \
                and len(a.texto) + len(s.texto) < 2 * linea_max(a.texto + s.texto):
            a.texto += ("" if ANCHO.match(s.texto) else " ") + s.texto
            a.fin = max(a.fin, s.fin)
        else:
            juntos.append(s)

    # tiempo para leer, sin pisar al siguiente
    for i, s in enumerate(juntos):
        quiere = s.ini + min(max(MIN_SEG, len(s.texto) / LECTURA * LINEA / linea_max(s.texto)), MAX_SEG)
        tope = juntos[i + 1].ini - HUECO if i + 1 < len(juntos) else math.inf
        s.fin = max(min(max(s.fin, quiere), tope), s.ini + .2)
    return juntos


def montar_juntos(listas):
    """{idioma: frases} a {idioma: subtítulos}, todos con los mismos cortes y tiempos, para verlos a la vez. El primero es el original: manda él."""
    idiomas, subs = list(listas), []

    def partir(van):
        textos, uno = [unir(ps) for ps in van], van[0]
        ini, fin = uno[0].ini, uno[-1].fin
        obliga = fin - ini > MAX_SEG or any(len(t) > 2 * linea_max(t) for t in textos)
        if min(map(len, van)) > 1 and (obliga or any(len(t) > linea_max(t) for t in textos)):
            c = _mejor_corte(uno)
            parte = sum(len(p.texto) for p in uno[:c]) / sum(len(p.texto) for p in uno)
            cortes = [c, *(_mejor_corte(ps, parte) for ps in van[1:])]
            # en una línea se lee mejor, pero solo si los dos tienen ahí una pausa: si no, a cada uno le tocaría un trozo de otra cosa
            if obliga or (min(uno[c - 1].fin - ini, fin - uno[c].ini) > 1.2 and all(COMA.search(ps[k - 1].texto) or FIN.search(ps[k - 1].texto) for ps, k in zip(van, cortes))):
                partir([ps[:k] for ps, k in zip(van, cortes)])
                partir([ps[k:] for ps, k in zip(van, cortes)])
                return
        subs.append([ini, fin, textos])

    for van in zip(*listas.values()):
        partir(van)
    subs.sort(key=lambda s: s[0])
    juntos = []
    for s in subs:
        a = juntos[-1] if juntos else None
        if a and s[0] - a[1] < .4 and s[1] - a[0] <= MAX_SEG and min(a[1] - a[0], s[1] - s[0]) < 1.2 \
                and all(len(x) + len(y) < linea_max(x + y) * 1.5 for x, y in zip(a[2], s[2])):
            a[2] = [x + ("" if ANCHO.match(y) else " ") + y for x, y in zip(a[2], s[2])]
            a[1] = max(a[1], s[1])
        else:
            juntos.append(s)
    for i, s in enumerate(juntos):   # hay el doble que leer
        quiere = s[0] + min(max(MIN_SEG, sum(len(t) / LECTURA * LINEA / linea_max(t) for t in s[2][:2])), MAX_SEG)
        s[1] = max(min(max(s[1], quiere), juntos[i + 1][0] - HUECO if i + 1 < len(juntos) else math.inf), s[0] + .2)
    return {idioma: [Sub(s[0], s[1], s[2][k]) for s in juntos] for k, idioma in enumerate(idiomas)}


def dos_a_la_vez(originales, traducidos):
    """Un solo subtítulo con los dos: el original arriba, en cursiva, y la traducción debajo. Aunque no estén cortados igual."""
    suyos, sueltos = [[] for _ in traducidos], []
    desde = 0
    for o in originales:
        t = "\n".join(filter(None, (x.strip() for x in ETIQUETAS.sub("", o.texto).split("\n"))))
        while desde < len(traducidos) and traducidos[desde].fin < o.ini - MAX_SEG:
            desde += 1
        cerca = range(desde, len(traducidos))
        mejor, cuanto = None, .05
        for i in cerca:
            if traducidos[i].ini > o.fin:
                break
            junto = min(o.fin, traducidos[i].fin) - max(o.ini, traducidos[i].ini)
            if junto > cuanto:
                mejor, cuanto = i, junto
        if mejor is not None:
            suyos[mejor].append(t)
        elif re.search(r"\w", RUIDOS.sub("", t)):
            sueltos.append(Sub(o.ini, o.fin, _cursiva(t)))
    salen = [Sub(s.ini, s.fin, (_cursiva(plano([Sub(0, 0, x) for x in ts]) if len(ts) > 1 else ts[0]) + "\n" if ts else "") + en_lineas(s.texto)) for s, ts in zip(traducidos, suyos)]
    return sorted(salen + sueltos, key=lambda s: s.ini)


def _cursiva(texto):
    texto = en_lineas(texto)
    return texto if ANCHO.search(texto) else f"<i>{texto}</i>"   # inclinadas, las letras japonesas no hay quien las lea


def en_lineas(texto):
    """Una línea, o dos parecidas de largo."""
    m = linea_max(texto)
    if "\n" in texto:   # ya viene partido de casa
        return texto
    if texto.startswith("- ") and texto.count(" - ") == 1:   # hablan dos: cada uno en su línea
        return texto.replace(" - ", "\n- ")
    if len(texto) <= m:
        return texto
    cortes = [x.end() for x in re.finditer(r"\s+", texto)] or list(range(1, len(texto)))
    cortes = [i for i in cortes if max(len(texto[:i].strip()), len(texto[i:])) <= m] or cortes
    c = min(cortes, key=lambda i: max(len(texto[:i].strip()), len(texto[i:])) - 5 * _gusto(texto[:i]))
    return texto[:c].strip() + "\n" + texto[c:].strip()


def solo_nombres(frase, otra, nombres, llano):
    """La misma frase, cambiando solo lo que en la otra escucha es uno de esos nombres y se le parece."""
    a, b, cambios = [llano(p.texto) for p in frase], [llano(p.texto) for p in otra], []
    parecido = lambda x, y: SequenceMatcher(None, "".join(x), "".join(y)).ratio()
    for que, a1, a2, b1, b2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        i = b1
        while que == "replace" and i < b2:
            j = i
            while j < b2 and len(b[j]) > 2 and b[j] in nombres:
                j += 1
            if j > i:   # b[i:j] es el nombre: a ver qué palabras de antes eran eso
                sitios = [(parecido(a[x:y], b[i:j]), x, y) for x in range(a1, a2) for y in range(x + 1, min(a2, x + j - i + 1) + 1)]
                nota, x, y = max(sitios)
                if nota >= .45 and a[x:y] != b[i:j]:
                    cambios.append((x, y, i, j))
                    a1 = y
                if a1 >= a2:
                    break
            i = max(j, i + 1)
    salen, va = [], 0
    for x, y, i, j in cambios:   # con los tiempos de siempre y los signos que llevara alrededor
        texto = re.sub(r"^\W+|\W+$", "", "".join(p.texto for p in otra[i:j]))
        delante, detras = re.match(r"\W*", frase[x].texto)[0], re.search(r"[^\w\s]*$", frase[y - 1].texto)[0]
        seg = max(seguridad(frase[x:y]), seguridad(otra[i:j]))
        nuevas = repartir(delante + texto + detras, frase[x].ini, frase[y - 1].fin)
        for p in nuevas:
            p.seg = seg
        salen += frase[va:x] + nuevas
        va = y
    return salen + frase[va:]


# ---------- los que ya trae la película ----------

TIEMPO = re.compile(r"(\d+):(\d\d):(\d\d)[,.](\d{3})\s*-->\s*(\d+):(\d\d):(\d\d)[,.](\d{3})[^\n]*\n?")
ETIQUETAS = re.compile(r"</?(?:[bius]|font|c|v|ruby|rt|lang)\b[^>\n]*>|\{\\[^}\n]*\}", re.I)
DIBUJO = re.compile(r"^\s*m\s+-?[\d.]+\s+-?[\d.]+\s+[lbmnsc]\b", re.I)   # los .ass también dibujan carteles
RUIDOS = re.compile(r"\[[^\]]*\]|（[^）]*）|\([^a-záéíóúñü)]*\)|^\s*[-–—]?\s*\([^)]*\)\s*$|[♪♫]+")
QUIEN = re.compile(r"^((?:[-–—]\s*)?)[A-ZÁÉÍÓÚÑÜ][A-ZÁÉÍÓÚÑÜ0-9 .'#&-]{1,24}:(?=\s|$)")


def leer(texto):
    """Un .srt tal cual está."""
    trozos, salen = TIEMPO.split(texto.replace("\r", "")), []
    for i in range(1, len(trozos), 9):
        h = [int(n) for n in trozos[i:i + 8]]
        ini, fin = (h[j] * 3600 + h[j + 1] * 60 + h[j + 2] + h[j + 3] / 1000 for j in (0, 4))
        cuerpo = re.sub(r"\n\s*\d+\s*$", "", trozos[i + 8]) if i + 9 < len(trozos) else trozos[i + 8]
        salen.append(Sub(ini, fin, cuerpo.strip()))
    return salen


def de_srt(texto):
    """Lee un .srt ajeno: sin etiquetas ni dibujos, y sin las capas repetidas de los .ass."""
    salen = []
    for s in leer(texto):
        lineas = [re.sub(r"\s+", " ", x.replace("\\h", " ")).strip() for x in ETIQUETAS.sub("", s.texto).split("\n")]
        t = "\n".join(x for x in lineas if x and not DIBUJO.match(x))
        if t and s.fin > s.ini:
            salen.append(Sub(s.ini, s.fin, t))
    salen.sort(key=lambda s: s.ini)
    limpios = []
    for s in salen:
        igual = next((x for x in limpios[-4:] if x.texto == s.texto and s.ini <= x.fin + .05), None)
        if igual:
            igual.fin = max(igual.fin, s.fin)
        else:
            limpios.append(s)
    return limpios


def frases_de_subs(subs):
    """Junta otra vez las frases que estaban partidas en varios subtítulos, para traducirlas enteras. Fuera ruidos y nombres de quien habla."""
    partes = []
    for s in subs:
        voces = []
        for x in s.texto.split("\n"):
            x = QUIEN.sub(r"\1", RUIDOS.sub("", x)).strip()
            if not re.search(r"\w", x):
                continue
            x = re.sub(r"^[-–—]\s*", "- ", x)
            if voces and not x.startswith("- "):
                voces[-1] += ("" if ANCHO.search(x[:1]) else " ") + x
            else:
                voces.append(x)
        total, llevo = sum(map(len, voces)), 0
        for v in voces:
            a = s.ini + (s.fin - s.ini) * llevo / total
            llevo += len(v)
            partes.append((a, s.ini + (s.fin - s.ini) * llevo / total, v))
    # en chino o japonés no suelen llevar puntos: ahí cada subtítulo va por su cuenta
    con_puntos = sum(bool(FIN.search(v)) for _, _, v in partes) > len(partes) * .2
    grupos = []
    for a, b, v in partes:
        ps = repartir(v, a, b)
        if not ANCHO.search(v[:1]):
            ps[0].texto = " " + ps[0].texto
        if grupos and con_puntos and not v.startswith("- "):
            grupos[-1] += ps
        else:
            grupos.append(ps)
    return [f for g in grupos for f in frases(g)]


# ---------- corregir los hechos ----------

def en_rato(subs, ini, fin):
    """Cuáles salen en pantalla en ese rato, por su posición."""
    return [i for i, s in enumerate(subs) if s.ini < max(fin, ini + .2) - .05 and s.fin > ini + .05]


def plano(subs):
    """El texto seguido, como se corrige: las líneas y los cortes ya los pone el programa."""
    return re.sub(r"\s+", lambda m: "" if "\n" in m[0] and ANCHO.match(m.string[m.start() - 1:]) and ANCHO.match(m.string[m.end():]) else " ",
                  "\n".join(s.texto for s in subs)).strip()


def corregir(subs, ini, fin, antes, texto):
    """Los mismos subtítulos con ese rato cambiado, o None si ahí ya no pone lo que se estaba corrigiendo."""
    van = en_rato(subs, ini, fin)
    if not van or plano([subs[i] for i in van]) != antes:
        return None
    a, b = van[0], van[-1]
    texto = " ".join(texto.replace("-->", "→").split())   # esa flecha, en un .srt, es de los tiempos
    nuevos = [Sub(subs[a].ini, subs[b].fin, texto)] if texto else []
    if len(texto) > 2 * linea_max(texto) or (a < b and texto):
        nuevos = montar([repartir(texto, subs[a].ini, subs[b].fin)])
        nuevos[-1].fin = max(subs[b].fin, nuevos[-1].ini + .2)
    return subs[:a] + nuevos + subs[b + 1:]


def _hora(s):
    ms = round(max(s, 0) * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def a_srt(subs):
    return "\n".join(f"{i}\n{_hora(s.ini)} --> {_hora(s.fin)}\n{en_lineas(s.texto)}\n" for i, s in enumerate(subs, 1))
