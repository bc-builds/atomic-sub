import sys
import unittest
from pathlib import Path

try:
    import numpy as np
except ImportError:   # en la prueba del zip aún no está instalado
    raise unittest.SkipTest("sin numpy")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cuadrar as c
from subtitulos import Sub


def peli(n=200, semilla=1):
    """Frases al tuntún y la voz que les toca."""
    g = np.random.default_rng(semilla)
    subs, t = [], 20.0
    for i in range(n):
        t += g.uniform(.3, 6)
        subs.append(Sub(t, t + g.uniform(1, 4), f"frase {i}"))
        t = subs[-1].fin
    voz = np.zeros(int((t + 30) / c.PASO))
    for s in subs:
        voz[int(s.ini / c.PASO):int(s.fin / c.PASO)] = g.choice([.05, .9], p=[.3, .7])   # tres de cada diez no se oyen
    return subs, voz


class Cuadrar(unittest.TestCase):
    def bien(self, malos, buenos, voz):
        r = c.cuadrar(malos, voz)
        self.assertTrue(r.vale)
        fallos = sum(abs(a.ini - b.ini) > .3 for a, b in zip(r.subs, buenos))
        self.assertLessEqual(fallos, 4)
        self.assertEqual([s.texto for s in r.subs], [s.texto for s in malos])
        return c.contar(r)

    def test_desfase(self):
        subs, voz = peli()
        self.assertEqual(self.bien(subs, subs, voz), "ya iban en hora")
        self.assertRegex(self.bien([Sub(s.ini - 7.5, s.fin - 7.5, s.texto) for s in subs], subs, voz), r"^iban 7,[45] s adelantados$")
        self.assertRegex(self.bien([Sub(s.ini + 95, s.fin + 95, s.texto) for s in subs], subs, voz), r"^iban 1 min 3[45] s atrasados$")

    def test_velocidad(self):
        subs, voz = peli()
        k = 23.976 / 25
        self.assertEqual(self.bien([Sub(s.ini * k + 4, s.fin * k + 4, s.texto) for s in subs], subs, voz), "iban a otra velocidad")

    def test_escena_de_mas(self):
        subs, voz = peli()
        malos = [Sub(s.ini - 40 * (i > 90), s.fin - 40 * (i > 90), s.texto) for i, s in enumerate(subs) if not 80 < i <= 90]
        self.assertEqual(self.bien(malos, [s for i, s in enumerate(subs) if not 80 < i <= 90], voz), "puestos en hora en 2 tramos")

    def test_ajenos(self):
        for i in range(2, 6):
            self.assertFalse(c.cuadrar(peli(semilla=i)[0], peli()[1]).vale)
        self.assertIsNone(c.cuadrar([Sub(1, 2, "[música]")] * 9, peli()[1]))


if __name__ == "__main__":
    unittest.main()
