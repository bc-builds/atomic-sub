import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app


class Fondo(unittest.TestCase):
    def test_resumen(self):
        app.archivos.update({n: {"nombre": n} for n in ("a.mkv", "b.mkv")})
        self.addCleanup(app.archivos.clear)
        t = lambda n, e: {"archivo": n, "estado": e}
        self.assertEqual(app.resumen([t("a.mkv", "listo")]), ("Subtítulos listos", "«a.mkv»"))
        self.assertEqual(app.resumen([t("a.mkv", "listo"), t("b.mkv", "listo")])[1], "2 vídeos")
        self.assertEqual(app.resumen([t("a.mkv", "listo"), t("b.mkv", "error")])[1], "«a.mkv» / Con «b.mkv» no he podido.")
        self.assertEqual(app.resumen([t("b.mkv", "error")])[0], "Algo no ha salido")

    def test_solo_en_la_instalada(self):
        self.assertFalse(app.bandeja.HAY)
        r = app.app.test_client().get("/api/estado").json
        self.assertEqual((r["hayFondo"], r["escondida"]), (False, False))


if __name__ == "__main__":
    unittest.main()
