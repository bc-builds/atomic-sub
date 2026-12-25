"""Poner en hora unos subtítulos ajenos: compara cuándo salen con cuándo habla alguien. No entiende lo que dicen, así que da igual el idioma."""
from dataclasses import dataclass

import numpy as np

import subtitulos
from subtitulos import Sub

PASO = 512 / 16000    # lo que dura cada medida del detector de voz
GRUESO = 2            # el primer tanteo, de dos en dos
LEJOS = 600           # lo más que puede saltar entre un tramo y otro, en segundos
SALTO = 5.0           # lo que cuesta un salto: unos segundos de voz mal puesta. Así una frase rara no lo mueve
HUECO = 3.0           # del silencio entre subtítulos, cuánto se mira
MEDIO = .1            # con música el detector duda: a partir de esto ya cuenta como voz
VALE = .045           # con menos acierto que esto, no son de esa película: los que sí, de .06 para arriba; los ajenos, hasta .03
MINIMO = 6             # y además, estos segundos de ventaja: con cuatro frases sueltas cualquier cosa parece encajar
YA_ESTABAN = .3        # más cerca que esto no se afina: si ya iban así, no se tocan
# hechos para una copia que va a otra velocidad: cine a 24 o 23,976 y tele europea a 25
RITMOS = [1.0, 24 / 23.976, 23.976 / 24, 25 / 23.976, 23.976 / 25, 25 / 24, 24 / 25]


@dataclass
class Cuadre:
    subs: list      # ya en su sitio
    ritmo: float
    tramos: list    # [(desde qué subtítulo, segundos que se ha movido)]
    acierto: float  # cuánto mejor encaja que unos que no son de esa película: 0 es pura casualidad
    ventaja: float  # lo mismo, en segundos

    @property
    def vale(self):
        return self.acierto >= VALE and self.ventaja >= MINIMO


def _claro(voz, medio=MEDIO):
    """De -0,5 (silencio) a 0,5 (hablan)."""
    p = np.clip(voz.astype(np.float32), 1e-4, 1 - 1e-4)
    return np.clip(np.log(p / (1 - p)) - np.log(medio / (1 - medio)), -2, 2) / 4


def _en(suma, t):
    """La voz acumulada hasta ese segundo. Fuera de la película, como si fuera silencio."""
    x = t / PASO
    return np.interp(x, np.arange(len(suma)), suma) - .5 * PASO * (np.minimum(x, 0) + np.maximum(x - len(suma) + 1, 0))


def _con_voz(subs):
    return [i for i, s in enumerate(subs) if s.fin > s.ini and any(c.isalnum() for c in subtitulos.RUIDOS.sub("", subtitulos.ETIQUETAS.sub("", s.texto)))]


def _camino(ini, fin, suma, centro):
    """La mejor manera de colocarlos en orden: (puntos, retraso de cada uno). «suma»: la voz acumulada."""
    n, paso = len(ini), PASO * GRUESO
    retrasos = centro + np.arange(-int(LEJOS / paso), int(LEJOS / paso) + 1) * paso
    en = lambda t: _en(suma, t)
    mejor = np.zeros(len(retrasos), np.float32)
    viene, salta = [], []
    for i in range(n):
        if i:
            # uno no puede empezar antes de que acabe el anterior: al saltar atrás, como mucho lo que haya de hueco
            hasta = np.minimum(np.arange(len(retrasos)) + int(max(ini[i] - fin[i - 1], 0) / paso), len(retrasos) - 1)
            tope = np.maximum.accumulate(mejor)
            quien = np.maximum.accumulate(np.where(mejor >= tope, np.arange(len(retrasos)), 0))
            otro = tope[hasta] - SALTO
            salta.append(np.packbits(otro > mejor))
            viene.append(quien[hasta].astype(np.uint16))
            mejor = np.maximum(mejor, otro)
        a, b = en(ini[i] + retrasos), en(fin[i] + retrasos)
        c = en(min(ini[i + 1] if i + 1 < n else np.inf, fin[i] + HUECO) + retrasos)
        mejor = mejor + (b - a - (c - b)).astype(np.float32)
    j = int(np.argmax(mejor))
    puntos, camino = float(mejor[j]), [j]
    for i in range(n - 2, -1, -1):
        if salta[i][j >> 3] >> (7 - (j & 7)) & 1:
            j = int(viene[i][j])
        camino.append(j)
    return puntos, retrasos[camino[::-1]]


def _centro(ini, fin, voz):
    """(puntos, retraso) del que mejor va para todos a la vez."""
    n = max(len(voz), int(fin.max() / PASO) + 2)
    marca = np.zeros(n + 1)
    np.add.at(marca, (ini / PASO).astype(int), 1)
    np.add.at(marca, (fin / PASO).astype(int), -1)
    marca = (np.cumsum(marca)[:n] > 0).astype(np.float32)
    largo = 1 << (2 * n - 1).bit_length()
    c = np.fft.irfft(np.fft.rfft(voz, largo) * np.conj(np.fft.rfft(marca - marca.mean(), largo)), largo)
    j = int(np.argmax(c))
    return float(c[j]), (j if j < largo // 2 else j - largo) * PASO


def _afinar(ini, fin, sig, suma, retraso):
    """El retraso de un tramo, a la centésima."""
    en = lambda t: _en(suma, t)
    prueba = retraso + np.arange(-20, 21) * .01
    puntos = [np.sum(2 * en(fin + d) - en(ini + d) - en(sig + d)) for d in prueba]
    return float(prueba[int(np.argmax(puntos))])


def cuadrar(subs, voz, seguir=lambda: None):
    """«voz»: lo seguro que está de que alguien habla, cada PASO. Devuelve un Cuadre, o None si no hay de dónde sacarlo."""
    van = _con_voz(subs)
    if len(van) < 3 or not len(voz):
        return None
    voz = _claro(voz)
    suma = np.concatenate([[0], np.cumsum(voz)]) * PASO
    ini, fin = np.array([subs[i].ini for i in van]), np.array([subs[i].fin for i in van])
    fin = np.maximum(np.minimum(fin, np.append(ini[1:], 1e9)), ini + .05)
    hechos, centros = [], {r: _centro(ini * r, fin * r, voz) for r in RITMOS}
    for r in {1.0, *sorted(RITMOS, key=lambda r: -centros[r][0])[:3]}:   # las demás velocidades, ni probarlas
        seguir()
        puntos, camino = _camino(ini * r, fin * r, suma, centros[r][1])
        hechos.append((puntos - (0 if r == 1 else SALTO), r, camino))
    puntos, r, camino = max(hechos, key=lambda x: x[0])
    seguir()
    # los mismos del revés no pueden encajar: lo que saquen es pura casualidad
    fondo = fin.max() * r
    azar = _camino(fondo - fin[::-1] * r, fondo - ini[::-1] * r, suma, _centro(fondo - fin[::-1] * r, fondo - ini[::-1] * r, voz)[1])[0]
    tramos, corte = [], [0, *(np.flatnonzero(np.diff(camino)) + 1), len(van)]
    sig = np.minimum(np.append(ini[1:], 1e9) * r, fin * r + HUECO)
    for a, b in zip(corte, corte[1:]):
        tramos.append((van[a] if a else 0, _afinar(ini[a:b] * r, fin[a:b] * r, sig[a:b], suma, camino[a])))
    salen, t = [], 0
    for i, s in enumerate(subs):
        while t + 1 < len(tramos) and i >= tramos[t + 1][0]:
            t += 1
        salen.append(Sub(s.ini * r + tramos[t][1], s.fin * r + tramos[t][1], s.texto))
    return Cuadre(salen, r, tramos, (puntos - azar) / float((fin - ini).sum() * r), puntos - azar)


def contar(c):
    """Lo que les pasaba, para decirlo."""
    if c.ritmo == 1 and all(abs(d) < YA_ESTABAN for _, d in c.tramos):
        return "ya iban en hora"
    if len(c.tramos) > 1:
        dicho = f"puestos en hora en {len(c.tramos)} tramos"
    elif c.ritmo != 1:
        return "iban a otra velocidad"
    else:
        d = c.tramos[0][1]
        s = f"{abs(d):.1f}".replace(".", ",") if abs(d) < 60 else f"{int(abs(d) // 60)} min {int(abs(d) % 60)}"
        return f"iban {s} s {'adelantados' if d > 0 else 'atrasados'}"
    return dicho + (" y a otra velocidad" if c.ritmo != 1 else "")
