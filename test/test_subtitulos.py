"""Las reglas de los subtítulos, sin modelos. Se pasa con: .venv/bin/python -m unittest discover test"""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import subtitulos as s
from subtitulos import Palabra, Sub


def palabras(texto, ini=0.0, ritmo=.3):
    salen = []
    for t in texto.split():
        salen.append(Palabra(ini, ini + ritmo, " " + t))
        ini += ritmo
    return salen


class Pruebas(unittest.TestCase):
    def test_frases(self):
        f = s.frases(palabras("I saw Mr. Smith today. Did you? No."))
        self.assertEqual([s.unir(x) for x in f], ["I saw Mr. Smith today.", "Did you?", "No."])

    def test_una_pausa_separa(self):
        self.assertEqual(len(s.frases(palabras("espera un momento") + palabras("ya está aquí", 5))), 2)

    def test_fuera_inventos(self):
        self.assertEqual(s.frases(palabras("Subtítulos realizados por la comunidad de Amara.org")), [])
        self.assertEqual(s.frases(palabras("Thanks for watching!")), [])
        self.assertEqual(len(s.frases(palabras("Thanks for watching my kids tonight."))), 1)

    def test_legibles_y_sin_pisarse(self):
        texto = ("Cuando llegamos al pueblo, ya no quedaba nadie, porque todos se habían ido la noche anterior sin avisar a nadie, "
                 "y nos tocó dormir en el coche. Vale. Sí. ¿Y qué hicisteis después? ") * 6
        subs = s.montar(s.frases(palabras(texto, ritmo=.22)))
        for a, b in zip(subs, subs[1:]):
            self.assertLessEqual(a.fin, b.ini)
        for x in subs:
            self.assertGreater(x.fin, x.ini)
            self.assertLessEqual(x.fin - x.ini, s.MAX_SEG + .01)
            lineas = s.en_lineas(x.texto).split("\n")
            self.assertLessEqual(len(lineas), 2)
            self.assertLessEqual(max(map(len, lineas)), 50)
        self.assertEqual(" ".join(x.texto for x in subs), re.sub(r"\s+", " ", texto).strip())   # no se pierde nada

    def test_japones_sin_espacios(self):
        ps = [Palabra(i * .2, i * .2 + .2, c) for i, c in enumerate("昨日の夜はとても寒かったので私たちは家に帰って温かいお茶を飲みながら映画を見ました。")]
        subs = s.montar(s.frases(ps))
        self.assertTrue(all(max(map(len, s.en_lineas(x.texto).split("\n"))) <= 24 for x in subs))
        self.assertNotIn(" ", "".join(x.texto for x in subs))

    def test_no_corta_tras_un_tratamiento(self):
        subs = s.montar(s.frases(palabras("and I feel bound to tell you right now my dear Mr. Otis that the ghost has been seen by several living members")))
        self.assertFalse([x.texto for x in subs if x.texto.endswith("Mr.") or "Mr.\n" in s.en_lineas(x.texto)])

    def test_repartir_y_srt(self):
        r = s.repartir("Hola a todos", 10, 12)
        self.assertEqual((r[0].ini, r[-1].fin), (10, 12))
        self.assertEqual(s.a_srt(s.montar([r])), "1\n00:00:10,000 --> 00:00:12,000\nHola a todos\n")

    def test_lee_los_que_trae(self):
        subs = s.de_srt("1\r\n00:00:01,000 --> 00:00:03,000 X1:1\r\n<i>I never thought</i>\r\n\r\n2\r\n00:00:03,100 --> 00:00:05,000\r\n{\\an8}you'd come.\r\n\r\n"
                        "3\n00:00:06,000 --> 00:00:08,000\n- JOHN: Why?\n- Because.\n\n4\n00:00:09,000 --> 00:00:10,000\n[DOOR SLAMS]\n\n"
                        "5\n00:00:11,000 --> 00:00:12,000\nIn 1984\n\n6\n00:00:11,000 --> 00:00:12,000\nIn 1984\n\n7\n00:00:20,000 --> 00:00:21,000\nm 0 0 l 10 0 10 10\n")
        self.assertEqual([x.texto for x in subs], ["I never thought", "you'd come.", "- JOHN: Why?\n- Because.", "[DOOR SLAMS]", "In 1984"])
        f = s.frases_de_subs(subs)
        self.assertEqual([s.unir(x) for x in f], ["I never thought you'd come.", "- Why?", "- Because.", "In 1984"])
        self.assertEqual((f[0][0].ini, f[0][-1].fin), (1, 5))
        self.assertEqual(s.en_lineas("- ¿Por qué? - Porque sí."), "- ¿Por qué?\n- Porque sí.")

    def test_sin_puntos_cada_uno_por_su_cuenta(self):
        subs = [s.Sub(i * 2, i * 2 + 1.9, t) for i, t in enumerate(["你在哪里", "我在家", "等我一下"])]
        self.assertEqual([s.unir(x) for x in s.frases_de_subs(subs)], ["你在哪里", "我在家", "等我一下"])

    def test_huele_las_malas_traducciones(self):
        self.assertEqual(s.faltas("What are you doing here?", "¿Qué haces aquí?"), 0)
        self.assertGreater(s.faltas("What are you doing here?", "¿Qué haces aquí? No sé."), 1)
        self.assertGreater(s.faltas("It cost 1,500 dollars.", "Costó 1.600 dólares."), 1)
        self.assertEqual(s.faltas("It cost 1,500 dollars.", "Costó 1.500 dólares."), 0)
        self.assertEqual(s.faltas("Mr. Otis is here.", "El Sr. Otis está aquí."), 0)
        self.assertEqual(s.faltas("何をしているの?", "¿Qué estás haciendo?"), 0)
        self.assertGreater(s.faltas("I told you no.", "Te dije que no, que no, que no, que no, que no, que no."), 1)
        self.assertGreater(s.faltas("I forget. What?", "Me olvido."), s.faltas("I forget. What?", "Me olvido. ¿Qué?"))
        self.assertTrue(s.en_bucle("フォン・フォン・フォン・フォン・フォン"))
        self.assertFalse(s.en_bucle("No, no, no. I said no."))

    def test_corregir(self):
        subs = [s.Sub(1, 2, "Hola."), s.Sub(3, 5, "Vete a\ncasa."), s.Sub(5.1, 7, "Ahora mismo."), s.Sub(8, 9, "<i>Vale.</i>")]
        self.assertEqual(s.en_rato(subs, 3, 4.5), [1])
        self.assertEqual(s.plano(subs[1:3]), "Vete a casa. Ahora mismo.")
        self.assertEqual(s.plano([s.Sub(0, 1, "何を\nしている"), s.Sub(1, 2, "- Sí.\n- No.")]), "何をしている - Sí. - No.")
        uno = s.corregir(subs, 3, 5, "Vete a casa.", "Vuelve\na casa. ")
        self.assertEqual((uno[1].ini, uno[1].fin, uno[1].texto, len(uno)), (3, 5, "Vuelve a casa.", 4))
        self.assertEqual(uno[3], subs[3])
        self.assertEqual(s.leer(s.a_srt(uno))[3].texto, "<i>Vale.</i>")   # lo que no se toca queda igual
        largo = s.corregir(subs, 3, 7, "Vete a casa. Ahora mismo.", "Esto es una frase larguísima que ya no cabe, de ninguna manera, en un solo subtítulo de dos líneas, así que se parte.")
        self.assertGreater(len(largo), 3)
        self.assertEqual((largo[1].ini, largo[-2].fin), (3, 7))
        self.assertTrue(all(a.fin <= b.ini for a, b in zip(largo, largo[1:])))
        self.assertEqual(len(s.corregir(subs, 3, 5, "Vete a casa.", "  ")), 3)
        self.assertEqual(len(s.leer(s.a_srt(s.corregir(subs, 3, 5, "Vete a casa.", "a --> b\n\n7")))), 4)
        self.assertIsNone(s.corregir(subs, 3, 5, "Otra cosa.", "x"))

    def test_pulir(self):
        for mal, bien in {"Yo pagaría 2!": "¡Yo pagaría 2!", "Hola. Vienes?": "Hola. ¿Vienes?", "¿Será el Sr. Garrison?": "¿Será el Sr. Garrison?", "Sr. García, viene?": "¿Sr. García, viene?",
                          "¿Qué... qué es esto?": "¿Qué... qué es esto?", "Bueno, ¿vienes?": "Bueno, ¿vienes?", "- Va? - No!": "- ¿Va? - ¡No!", "¡Ni hablar?!": "¡Ni hablar?!", "?": "?",
                          "Llegó a Ellis , cambió .": "Llegó a Ellis, cambió.", "Son las 2 : 00 .": "Son las 2:00.", "la cosa es esa.": "La cosa es esa.", "...y luego": "...y luego"}.items():
            self.assertEqual(s.pulir(mal, "es", "X"), bien)
        self.assertEqual(s.pulir("Tu viens ?", "fr", "X"), "Tu viens ?")
        self.assertEqual(s.pulir("vale", "es", "ok"), "vale")

    def test_recolocar(self):
        tramo = [Palabra(10, 10.9, " The"), Palabra(14, 14.4, " Arabs"), Palabra(14.4, 15, " also")]
        bien = s.recolocar(tramo, 9.9)
        self.assertEqual([(p.ini, p.fin) for p in bien], [(13.5, 14), (14, 14.4), (14.4, 15)])
        self.assertEqual(s.recolocar(tramo, 8), tramo)        # con aire antes, está donde toca
        self.assertEqual(s.recolocar(tramo, None), tramo)
        for queda in (" Yes.", " However,"):                  # dicha y luego un silencio de verdad
            t = [Palabra(10, 10.9, queda), *tramo[1:]]
            self.assertEqual(s.recolocar(t, 9.9), t)
        dos = s.recolocar([Palabra(10, 10.2, "だ"), Palabra(10.2, 10.5, "って"), *tramo[1:]], 9.9)
        self.assertEqual([(p.ini, p.fin) for p in dos[:2]], [(13.5, 13.7), (13.7, 14)])

    def test_ratos_flojos(self):
        ps = [Palabra(i * .5 + i // 10, i * .5 + i // 10 + .4, " x", .9) for i in range(1000)]   # 10 min, con un respiro cada 10 palabras
        self.assertEqual(s.ratos_flojos(ps, 600), [])
        todo = s.ratos_flojos(ps, 600, True)
        self.assertEqual((todo[0][0], todo[-1][1]), (0, 600))
        for p in ps[400:420]:
            p.seg = .3
        (a, b), = s.ratos_flojos(ps, 600)
        self.assertTrue(a < ps[400].ini and b > ps[419].fin and 60 < b - a < 260)
        self.assertFalse(any(p.ini < x < p.fin for p in ps for x in (a, b)))   # nunca parte una palabra
        self.assertEqual(s.ratos_flojos([], 50, True), [(0, 50)])

    def test_dos_a_la_vez(self):
        en = [Palabra(i * .4, i * .4 + .35, " " + w) for i, w in enumerate("I never thought you would come back, but here you are, standing in my kitchen like nothing happened.".split())]
        es = s.repartir("Nunca pensé que volverías, pero aquí estás, de pie en mi cocina como si no hubiera pasado nada.", 0, en[-1].fin)
        l = s.montar_juntos({"en": [en], "es": [es]})
        self.assertEqual([(x.ini, x.fin) for x in l["en"]], [(x.ini, x.fin) for x in l["es"]])
        juntos = s.dos_a_la_vez(l["en"], l["es"])
        self.assertEqual(juntos[0].texto, "<i>I never thought you would come back,</i>\nNunca pensé que volverías,")
        self.assertTrue(all(x.texto.count("\n") <= 3 for x in juntos))
        # cortados distinto: cada original va con la traducción con la que más coincide, y los ruidos sobran
        raros = s.dos_a_la_vez([Sub(1, 2, "<i>Hi.</i>"), Sub(2.1, 4, "How are you?"), Sub(6, 7, "[door]"), Sub(8, 9, "Bye")], [Sub(1.2, 3.9, "Hola. ¿Qué tal?")])
        self.assertEqual([x.texto for x in raros], ["<i>Hi. How are you?</i>\nHola. ¿Qué tal?", "<i>Bye</i>"])
        self.assertEqual(s.dos_a_la_vez([Sub(1, 2, "本当に")], [Sub(1, 2, "¿Sí?")])[0].texto, "本当に\n¿Sí?")

    def test_la_mejor(self):
        def dicho(texto, ini, seg):
            return [Palabra(p.ini, p.fin, p.texto, seg) for p in palabras(texto, ini)]
        una = dicho("esto se oye bien", 0, .9) + dicho("esto fatal de verdad", 10, .5) + dicho("nada de bucles", 20, .6)
        otra = dicho("esto se oye bueno", 0, .92) + dicho("esto genial de verdad", 10, .9) + dicho("una sección de " * 5, 20, .9) + dicho("solo aquí", 30, .9)
        self.assertEqual(s.unir(s.la_mejor(una, otra)), "esto se oye bien esto genial de verdad nada de bucles solo aquí")
        self.assertEqual(s.la_mejor(una, []), una)
        self.assertEqual(s.la_mejor([], otra[:4]), otra[:4])


if __name__ == "__main__":
    unittest.main()
