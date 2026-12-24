import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("ATOMIC_SUB_DATOS", tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).parent.parent))
import aprender as a
import subtitulos as s


class Aprender(unittest.TestCase):
    def setUp(self):
        a.ARCHIVO = Path(tempfile.mkdtemp()) / "aprendido.json"

    def test_serie(self):
        for x in ("Mi serie S01E02 [1080p].mkv", "Mi.serie.1x03.mkv", "[Grupo] Mi serie - 04.mkv", "mi_serie_s2e1_final.mp4"):
            self.assertEqual(a.serie(x), "miserie", x)
        self.assertNotEqual(a.serie("Otra S01E02.mkv"), a.serie("Mi serie S01E02.mkv"))
        self.assertEqual(a.serie("Dune (2021).mkv"), "dune")
        self.assertNotEqual(a.serie("1917.mkv"), "?")

    def test_nombres(self):
        a.poner_nombres("Mi serie S01E01.mkv", [" Uthappa ", "uthappa", "x", "Lakkha <Singh>"])
        self.assertEqual(a.nombres("Mi serie S01E09.mkv"), ["Uthappa", "Lakkha Singh"])
        a.poner_nombres("Mi serie S01E01.mkv", [])
        self.assertEqual(a.nombres("Mi serie S01E09.mkv"), [])
        a.ARCHIVO.write_text("roto")
        self.assertEqual(a.nombres("Mi serie S01E09.mkv"), [])

    def test_nombres_nuevos(self):
        self.assertEqual(a.nombres_nuevos("Luego la casina cantó.", "Luego Lakkha Singh, el jefe, cantó con Ana."), ["Lakkha Singh", "Ana"])
        self.assertEqual(a.nombres_nuevos("No lo se.", "Vale. Entonces no. ¿Qué? ¡Vete YA!"), [])
        self.assertEqual(a.nombres_nuevos("Vi a Ana.", "Ayer vi a Ana."), [])

    def test_frases(self):
        a.apuntar_frase("en", "es", "You had me at hello.", "Me ganaste con el hola.")
        self.assertEqual(a.frases_sabidas("en", "es")("you had me at hello"), "Me ganaste con el hola.")
        self.assertIsNone(a.frases_sabidas("en", "fr")("You had me at hello."))
        a.apuntar_frase("en", "es", "Right.", "Derecha.")
        self.assertIsNone(a.frases_sabidas("en", "es")("Right."))
        a.apuntar_frase("en", "es", "Right.", "Derecha.")
        self.assertEqual(a.frases_sabidas("en", "es")("Right."), "Derecha.")
        self.assertIsNone(a.frases_sabidas("en", "es")("Right?"))

    def test_solo_nombres(self):
        f = [s.Palabra(i, i + 1, x, .4) for i, x in enumerate([" Robin", " Ujapa,", " made", " it."])]
        otra = [s.Palabra(i, i + 1, x, .5) for i, x in enumerate([" Robin", " Uthappa", " baked", " it."])]
        r = s.solo_nombres(f, otra, ["uthappa"], a.llano)
        self.assertEqual((s.unir(r), r[1].ini, r[1].fin), ("Robin Uthappa, made it.", 1, 2))
        self.assertEqual(s.unir(s.solo_nombres(f, [], ["uthappa"], a.llano)), "Robin Ujapa, made it.")
        self.assertEqual(s.unir(s.solo_nombres(f, otra, ["hank"], a.llano)), "Robin Ujapa, made it.")


if __name__ == "__main__":
    unittest.main()
