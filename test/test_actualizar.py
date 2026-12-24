"""Versiones nuevas: que baje solo lo que toca, que tire lo que no cuadra y que no insista."""
import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import actualizar  # noqa: E402


class Actualizar(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)
        (self.d / "app").mkdir()
        self.version("0.2.9")
        for k, v in {"AQUI": self.d / "app", "NUEVA": self.d / "nueva", "APUNTES": self.d / "a.txt", "LISTA": (self.d / "l.json").as_uri()}.items():
            p = mock.patch.object(actualizar, k, v)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(actualizar.modelos, "DATOS", self.d)
        p.start()
        self.addCleanup(p.stop)
        self.dicho = io.StringIO()
        p = contextlib.redirect_stdout(self.dicho)
        p.__enter__()
        self.addCleanup(p.__exit__, None, None, None)

    def version(self, v):
        (self.d / "app" / "version.txt").write_text(v)

    def publicar(self, v, suma=None):
        with zipfile.ZipFile(self.d / "v.zip", "w") as z:
            z.writestr("atomic-sub/app.py", "nueva")
            z.writestr("atomic-sub/version.txt", v)
        suma = suma or hashlib.sha256((self.d / "v.zip").read_bytes()).hexdigest()
        (self.d / "l.json").write_text(json.dumps({"tag_name": "v" + v, "assets": [
            {"name": "v.zip", "digest": "sha256:" + suma, "browser_download_url": (self.d / "v.zip").as_uri()}]}))

    def test_compara_por_numeros(self):
        self.publicar("0.2.10")
        self.assertTrue(actualizar.buscar())
        self.assertEqual(actualizar.lista(), "0.2.10")
        self.version("0.2.10")
        self.publicar("0.2.9")
        actualizar.buscar()
        self.assertIsNone(actualizar.lista())
        self.assertIn("Tengo la 0.2.9; la última publicada es la 0.2.10", self.dicho.getvalue())

    def test_si_no_coincide_la_tira_y_no_insiste(self):
        self.publicar("0.3.0", "0" * 64)
        for _ in range(3):
            actualizar.buscar()
            self.assertIsNone(actualizar.lista())
            self.assertEqual(list(self.d.glob(".nueva-*")), [])
        self.assertEqual(actualizar.intentos("0.3.0"), 2)
        self.assertIn("no insisto", self.dicho.getvalue())
        self.publicar("0.3.1")   # la siguiente sí
        actualizar.buscar()
        self.assertEqual(actualizar.lista(), "0.3.1")

    def test_sin_internet_vuelve_pronto(self):
        self.assertFalse(actualizar.buscar())
        self.assertEqual(actualizar.intentos("0.3.0"), 0)

    def test_se_pone_al_cerrar(self):
        self.publicar("0.3.0")
        actualizar.buscar()
        actualizar.al_cerrar(False)
        self.assertEqual(actualizar.instalada(), "0.3.0")

    def test_apagando_windows_no_se_pone(self):
        self.publicar("0.3.0")
        actualizar.buscar()
        with mock.patch.object(actualizar, "apagando", return_value=True):
            actualizar.al_cerrar(False)
        self.assertEqual((actualizar.instalada(), actualizar.intentos("0.3.0")), ("0.2.9", 0))

    def test_dos_fallos_al_ponerla_y_no_insiste(self):
        self.publicar("0.3.0")
        actualizar.buscar()
        with mock.patch.object(actualizar.shutil, "copyfile", side_effect=OSError("bloqueado")) as copiar:
            for _ in range(4):
                actualizar.al_cerrar(False)
        self.assertEqual((copiar.call_count, actualizar.instalada()), (2, "0.2.9"))


if __name__ == "__main__":
    unittest.main()
