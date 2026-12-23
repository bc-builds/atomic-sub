"""Los idiomas: cómo los llama Whisper, cómo se dicen, y cómo los llaman el traductor (NLLB) y los archivos de vídeo."""

# código de Whisper: (nombre, código de NLLB, códigos de tres letras que traen los vídeos)
IDIOMAS = {
    "es": ("Español", "spa_Latn", "spa"), "ca": ("Catalán", "cat_Latn", "cat"),
    "en": ("Inglés", "eng_Latn", "eng"), "fr": ("Francés", "fra_Latn", "fre fra"),
    "it": ("Italiano", "ita_Latn", "ita"), "pt": ("Portugués", "por_Latn", "por"),
    "de": ("Alemán", "deu_Latn", "ger deu"), "ja": ("Japonés", "jpn_Jpan", "jpn"),
    "ko": ("Coreano", "kor_Hang", "kor"), "zh": ("Chino", "zho_Hans", "chi zho cmn"),
    "yue": ("Cantonés", "yue_Hant", "yue"), "ru": ("Ruso", "rus_Cyrl", "rus"),
    "gl": ("Gallego", "glg_Latn", "glg"), "eu": ("Euskera", "eus_Latn", "baq eus"),
    "ar": ("Árabe", "arb_Arab", "ara"), "hi": ("Hindi", "hin_Deva", "hin"),
    "tr": ("Turco", "tur_Latn", "tur"), "pl": ("Polaco", "pol_Latn", "pol"),
    "nl": ("Neerlandés", "nld_Latn", "dut nld"), "sv": ("Sueco", "swe_Latn", "swe"),
    "da": ("Danés", "dan_Latn", "dan"), "no": ("Noruego", "nob_Latn", "nor nob"),
    "fi": ("Finés", "fin_Latn", "fin"), "is": ("Islandés", "isl_Latn", "ice isl"),
    "cs": ("Checo", "ces_Latn", "cze ces"), "sk": ("Eslovaco", "slk_Latn", "slo slk"),
    "hu": ("Húngaro", "hun_Latn", "hun"), "ro": ("Rumano", "ron_Latn", "rum ron"),
    "bg": ("Búlgaro", "bul_Cyrl", "bul"), "uk": ("Ucraniano", "ukr_Cyrl", "ukr"),
    "sr": ("Serbio", "srp_Cyrl", "srp scc"), "hr": ("Croata", "hrv_Latn", "hrv scr"),
    "bs": ("Bosnio", "bos_Latn", "bos"), "sl": ("Esloveno", "slv_Latn", "slv"),
    "el": ("Griego", "ell_Grek", "gre ell"), "sq": ("Albanés", "als_Latn", "alb sqi"),
    "et": ("Estonio", "est_Latn", "est"), "lv": ("Letón", "lvs_Latn", "lav"),
    "lt": ("Lituano", "lit_Latn", "lit"), "he": ("Hebreo", "heb_Hebr", "heb"),
    "fa": ("Persa", "pes_Arab", "per fas"), "ur": ("Urdu", "urd_Arab", "urd"),
    "bn": ("Bengalí", "ben_Beng", "ben"), "ta": ("Tamil", "tam_Taml", "tam"),
    "te": ("Telugu", "tel_Telu", "tel"), "ml": ("Malayalam", "mal_Mlym", "mal"),
    "mr": ("Maratí", "mar_Deva", "mar"), "th": ("Tailandés", "tha_Thai", "tha"),
    "vi": ("Vietnamita", "vie_Latn", "vie"), "id": ("Indonesio", "ind_Latn", "ind"),
    "ms": ("Malayo", "zsm_Latn", "may msa"), "tl": ("Tagalo", "tgl_Latn", "tgl fil"),
    "ka": ("Georgiano", "kat_Geor", "geo kat"), "hy": ("Armenio", "hye_Armn", "arm hye"),
    "sw": ("Suajili", "swh_Latn", "swa"), "af": ("Afrikáans", "afr_Latn", "afr"),
}
A_TRADUCIR = ["es", "ca", "en", "fr", "it", "pt", "de"]  # a los que se ofrece traducir
_POR_TRES = {tres: c for c, (_, _, t) in IDIOMAS.items() for tres in t.split()}


def nombre(codigo):
    return IDIOMAS[codigo][0] if codigo in IDIOMAS else codigo


def tres_letras(codigo):
    return IDIOMAS[codigo][2].split()[0] if codigo in IDIOMAS else "und"


def de_etiqueta(etiqueta):
    """La etiqueta de una pista («jpn», «es-ES»…) en código de Whisper, o None."""
    e = (etiqueta or "").lower().replace("_", "-").split("-")[0]
    return e if e in IDIOMAS else _POR_TRES.get(e)
