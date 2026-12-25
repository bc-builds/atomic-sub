"""Los idiomas: cómo los llaman Whisper y el traductor, cómo se dicen, y cómo los llaman los archivos de vídeo."""

import re

# código de Whisper: (nombre, códigos de tres letras que traen los vídeos)
IDIOMAS = {
    "es": ("Español", "spa"), "ca": ("Catalán", "cat"),
    "en": ("Inglés", "eng"), "fr": ("Francés", "fre fra"),
    "it": ("Italiano", "ita"), "pt": ("Portugués", "por"),
    "de": ("Alemán", "ger deu"), "ja": ("Japonés", "jpn"),
    "ko": ("Coreano", "kor"), "zh": ("Chino", "chi zho cmn"),
    "yue": ("Cantonés", "yue"), "ru": ("Ruso", "rus"),
    "gl": ("Gallego", "glg"), "eu": ("Euskera", "baq eus"),
    "ar": ("Árabe", "ara"), "hi": ("Hindi", "hin"),
    "tr": ("Turco", "tur"), "pl": ("Polaco", "pol"),
    "nl": ("Neerlandés", "dut nld"), "sv": ("Sueco", "swe"),
    "da": ("Danés", "dan"), "no": ("Noruego", "nor nob"),
    "fi": ("Finés", "fin"), "is": ("Islandés", "ice isl"),
    "cs": ("Checo", "cze ces"), "sk": ("Eslovaco", "slo slk"),
    "hu": ("Húngaro", "hun"), "ro": ("Rumano", "rum ron"),
    "bg": ("Búlgaro", "bul"), "uk": ("Ucraniano", "ukr"),
    "sr": ("Serbio", "srp scc"), "hr": ("Croata", "hrv scr"),
    "bs": ("Bosnio", "bos"), "sl": ("Esloveno", "slv"),
    "el": ("Griego", "gre ell"), "sq": ("Albanés", "alb sqi"),
    "et": ("Estonio", "est"), "lv": ("Letón", "lav"),
    "lt": ("Lituano", "lit"), "he": ("Hebreo", "heb"),
    "fa": ("Persa", "per fas"), "ur": ("Urdu", "urd"),
    "bn": ("Bengalí", "ben"), "ta": ("Tamil", "tam"),
    "te": ("Telugu", "tel"), "ml": ("Malayalam", "mal"),
    "mr": ("Maratí", "mar"), "th": ("Tailandés", "tha"),
    "vi": ("Vietnamita", "vie"), "id": ("Indonesio", "ind"),
    "ms": ("Malayo", "may msa"), "tl": ("Tagalo", "tgl fil"),
    "ka": ("Georgiano", "geo kat"), "hy": ("Armenio", "arm hye"),
    "sw": ("Suajili", "swa"), "af": ("Afrikáans", "afr"),
}
A_TRADUCIR = ["es", "ca", "en", "fr", "it", "pt", "de"]  # a los que se ofrece traducir
_POR_TRES = {tres: c for c, (_, t) in IDIOMAS.items() for tres in t.split()}


def nombre(codigo):
    return IDIOMAS[codigo][0] if codigo in IDIOMAS else codigo


def tres_letras(codigo):
    return IDIOMAS[codigo][1].split()[0] if codigo in IDIOMAS else "und"


def de_etiqueta(etiqueta):
    """La etiqueta de una pista («jpn», «es-ES»…) en código de Whisper, o None."""
    e = (etiqueta or "").lower().replace("_", "-").split("-")[0]
    return e if e in IDIOMAS else _POR_TRES.get(e)


_ESCRITURA = [("ja", r"[ぁ-んァ-ヶ]"), ("ko", r"[가-힣]"), ("zh", r"[一-龥]"), ("uk", r"[іїєґ]"), ("ru", r"[а-яё]"), ("el", r"[α-ω]"), ("ar", r"[ء-ي]"), ("he", r"[א-ת]"), ("th", r"[ก-ฮ]"), ("hi", r"[क-ह]")]
_CORRIENTES = {
    "es": "que de no la el es y en lo un por qué una te los se con para mi está si me pero", "ca": "que de no la el és i en ho un per què una et els es amb a més està si em però això",
    "en": "you the to it is of and that in what this for me are have don't i'm was he not", "fr": "je de est pas le vous la tu que un il et les ce ça une en des pour c'est",
    "it": "non che di è la il un per sono mi una ho cosa ti si lo ma con questo hai", "pt": "que não de o é um você para uma eu se está com me do mas isso por os em",
    "de": "ich sie das ist du nicht die und es der wir was zu ein er in mir mit ja wie", "nl": "ik je het de dat is een niet en wat van we ze op te zijn er maar heb me",
    "pl": "nie to się w na i że jest z co jak do tak mnie ale o jestem mam ty czy", "sv": "jag det är du inte att en och har vi på i för han vad med som den",
    "ro": "nu să o că e ce în de și am a la mai cu un eu te pe este din", "tr": "bir bu ne ve için çok ben sen değil mi da de var o ama evet hayır"}


def adivinar(texto):
    """En qué idioma está escrito, o None si no está claro."""
    texto = texto.lower()
    letras = len(re.findall(r"[^\W\d_]", texto)) or 1
    for idioma, cuales in _ESCRITURA:
        if len(re.findall(cuales, texto)) > letras * (.02 if idioma == "uk" else .15):
            return idioma
    palabras = re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)?", texto)
    notas = sorted(((sum(p in set(c.split()) for p in palabras), i) for i, c in _CORRIENTES.items()), reverse=True)
    return notas[0][1] if notas[0][0] > max(len(palabras) * .15, 5) and notas[0][0] > notas[1][0] * 1.15 else None
