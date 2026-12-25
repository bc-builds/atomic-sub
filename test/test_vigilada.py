import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import vigilada as v


class Vigilada(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.pelis = Path(d.name) / "pelis"
        self.pelis.mkdir()
        self.hora = 0
        for k, x in (("GUARDADA", Path(d.name) / "v.json"), ("QUIETO", 60)):
            self.addCleanup(setattr, v, k, getattr(v, k))
            setattr(v, k, x)
        self.addCleanup(setattr, v.time, "monotonic", v.time.monotonic)
        v.time.monotonic = lambda: self.hora

    def pon(self, nombre, texto="x", cuando=1000):
        r = self.pelis / nombre
        r.parent.mkdir(exist_ok=True)
        r.write_text(texto)
        os.utime(r, (cuando, cuando))
        return str(r)

    def pasa(self, ronda, s):
        ronda.nuevos()
        self.hora += s
        return ronda.nuevos()

    def test_ronda(self):
        self.pon("vieja.mkv", "ya estaba")
        ronda = v.Vigilada()
        ronda.poner(str(self.pelis), {"idiomas": ["es"]})
        self.assertEqual(self.pasa(ronda, 100), [])                         # lo que había no se toca
        for n in ("Otra (subtitulada).mkv", "sample.mkv", "leeme.txt", "bajando.mkv.part", ".oculta.mkv"):
            self.pon(n, n)
        nueva = self.pon("Serie/uno.mkv", "a medias")
        self.assertEqual(self.pasa(ronda, 59), [])                          # aún puede estar bajando
        self.pon("Serie/uno.mkv", "a medias y un poco más", 1050)
        self.assertEqual(self.pasa(ronda, 59), [])                          # ha crecido: vuelta a empezar
        self.assertEqual(self.pasa(ronda, 5), [nueva])
        ronda.visto(nueva)
        self.assertEqual(self.pasa(ronda, 100), [])
        os.rename(nueva, self.pelis / "con otro nombre.mkv")
        ronda = v.Vigilada()                                                # al volver a abrirla se acuerda
        self.assertEqual(ronda.opciones, {"idiomas": ["es"]})
        cerrada = self.pon("mientras estaba cerrada.mp4", "otra distinta")
        self.assertEqual(self.pasa(ronda, 61), [cerrada])

    def test_sin_disco(self):
        ronda = v.Vigilada()
        ronda.poner(str(self.pelis), {})
        self.pelis.rename(self.pelis.with_name("fuera"))
        self.assertFalse(ronda.esta())
        self.assertEqual(ronda.nuevos(), [])

    def test_ya_tiene(self):
        r = self.pon("Peli.mkv")
        idioma = lambda _: "en"
        self.assertFalse(v.ya_tiene(r, ["es"], idioma))
        self.pon("Peli.srt")
        self.assertFalse(v.ya_tiene(r, ["es"], idioma))
        self.assertTrue(v.ya_tiene(r, ["en"], idioma))
        self.pon("Peli.es.srt")
        self.assertTrue(v.ya_tiene(r, ["es"], idioma))
        self.assertFalse(v.ya_tiene(r, ["es", "ca"], idioma))


if __name__ == "__main__":
    unittest.main()
