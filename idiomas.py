"""Los idiomas: cómo los llaman Whisper y el traductor, cómo se dicen, y cómo los llaman los archivos de vídeo."""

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
