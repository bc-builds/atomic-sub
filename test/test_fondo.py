import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bandeja


class Fondo(unittest.TestCase):
    def test_resumen(self):
        self.assertEqual(bandeja.resumen(["a.mkv"], []), ("Subtítulos listos", "«a.mkv»"))
        self.assertEqual(bandeja.resumen(["a.mkv", "b.mkv"], [])[1], "2 vídeos")
        self.assertEqual(bandeja.resumen(["a.mkv"], ["b.mkv"])[1], "«a.mkv» / Con «b.mkv» no he podido.")
        self.assertEqual(bandeja.resumen([], ["b.mkv"])[0], "Algo no ha salido")

    def test_solo_en_la_instalada(self):
        self.assertFalse(bandeja.HAY)


if __name__ == "__main__":
    unittest.main()
