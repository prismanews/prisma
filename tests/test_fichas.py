import os
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fichas import (ALTO, ANCHO, DESCRIPCION_SOCIAL, URL_IMAGEN_GENERAL,
                    escribir_fichas, etiqueta_enfoque, html_vista_previa,
                    nombre_ficha, nombre_vista_previa, partir_lineas,
                    png_ficha, svg_ficha, url_imagen_ficha,
                    url_vista_previa)

ITEMS = [
    {"medio": "El País", "titulo": "La vivienda sube otro mes",
     "hora": "09:00 · hace 2 horas", "enfoque": "progresista"},
    {"medio": "El Mundo", "titulo": "El precio de la vivienda se dispara",
     "hora": "11:30 · hace 1 hora", "enfoque": None},
]


def ficha(items=ITEMS, total=None, titular="Vivienda, precio y alquiler"):
    return svg_ficha(titular, items, "23/12/2026 21:30",
                     "https://prismanews.github.io/prisma/#historia-1",
                     total_medios=total)


class TestSvgFicha(unittest.TestCase):
    def test_formato_redes_y_diseno_oscar(self):
        svg = ficha()
        self.assertIn(f'width="{ANCHO}"', svg)
        self.assertIn(f'height="{ALTO}"', svg)
        self.assertEqual((ANCHO, ALTO), (1080, 1350))
        self.assertIn("PRISMA · COMPARADOR DE NARRATIVAS", svg)
        self.assertIn("Una misma noticia. Distintas formas de contarla.", svg)
        self.assertIn("Vivienda, precio y alquiler", svg)
        self.assertIn("EL PAÍS · 09:00 · hace 2 horas", svg)
        self.assertIn("23/12/2026 21:30", svg)
        self.assertIn("https://prismanews.github.io/prisma/#historia-1", svg)
        self.assertIn("No determina qué medio tiene razón", svg)
        self.assertIn("Más contexto · Menos ruido", svg)
        ET.fromstring(svg)  # XML válido

    def test_enfoque_solo_con_senal(self):
        svg = ficha()
        self.assertEqual(svg.count("Enfoque estimado:"), 1)
        self.assertIn("Enfoque estimado: progresista", svg)
        sin_senal = [dict(i, enfoque=None) for i in ITEMS]
        self.assertNotIn("Enfoque estimado:", ficha(sin_senal))

    def test_maximo_cuatro_medios_y_resto(self):
        items = [{"medio": f"Medio {i}", "titulo": f"Titular {i}",
                  "hora": "10:00", "enfoque": None} for i in range(7)]
        svg = ficha(items, total=7)
        for i in range(4):
            self.assertIn(f"MEDIO {i}", svg)
        self.assertNotIn("MEDIO 4", svg)
        self.assertIn("y 3 medios más", svg)
        self.assertIn("y 1 medio más", ficha(items, total=5))

    def test_escapa_xml(self):
        svg = ficha([{"medio": "A & B", "titulo": 'Dice <b>"hola"</b> & más',
                      "hora": "", "enfoque": None}],
                    titular="Tema <script> & comillas")
        self.assertNotIn("<script>", svg)
        self.assertIn("&lt;script&gt;", svg)
        self.assertIn("A &amp; B", svg)
        ET.fromstring(svg)

    def test_titulares_largos_no_se_salen(self):
        items = [{"medio": f"Medio {i}",
                  "titulo": "Un titular muy largo " * 8,
                  "hora": "20:20 · hace 1 hora",
                  "enfoque": "conservador"} for i in range(6)]
        svg = ficha(items, total=6, titular="Historia " * 12)
        ys = [int(y) for y in re.findall(r'<text x="\d+" y="(\d+)"', svg)]
        self.assertLessEqual(max(ys), ALTO - 40)
        self.assertIn("…", svg)


class TestEtiquetaEnfoque(unittest.TestCase):
    def test_solo_orientacion_estimada(self):
        self.assertEqual(etiqueta_enfoque({"posicion": 25}), "progresista")
        self.assertEqual(etiqueta_enfoque({"posicion": 78}), "conservador")
        self.assertIsNone(etiqueta_enfoque({"posicion": None}))
        self.assertIsNone(etiqueta_enfoque({"posicion": 50}))
        self.assertIsNone(etiqueta_enfoque(None))


class TestPartirLineas(unittest.TestCase):
    def test_parte_y_recorta(self):
        self.assertEqual(partir_lineas("uno dos tres", 7),
                         ["uno dos", "tres"])
        lineas = partir_lineas("palabra " * 20, 20, max_lineas=2)
        self.assertEqual(len(lineas), 2)
        self.assertTrue(lineas[-1].endswith("…"))


class TestEscribirFichas(unittest.TestCase):
    def test_limpia_antiguas_y_escribe(self):
        with tempfile.TemporaryDirectory() as tmp:
            directorio = os.path.join(tmp, "fichas")
            os.makedirs(directorio)
            with open(os.path.join(directorio, "historia-99.svg"), "w") as f:
                f.write("vieja")
            with open(os.path.join(directorio, "historia-98.png"), "wb") as f:
                f.write(b"vieja")
            with open(os.path.join(directorio, "notas.txt"), "w") as f:
                f.write("no tocar")
            png = png_ficha("Vivienda", ITEMS, "23/12/2026 21:30",
                            "https://prismanews.github.io/prisma/#historia-1")
            rutas = escribir_fichas(
                {nombre_ficha(1): png, nombre_ficha(2): png}, directorio)
            self.assertEqual(len(rutas), 2)
            self.assertFalse(os.path.exists(
                os.path.join(directorio, "historia-99.svg")))
            self.assertFalse(os.path.exists(
                os.path.join(directorio, "historia-98.png")))
            self.assertTrue(rutas[0].endswith(".png"))
            self.assertTrue(os.path.exists(
                os.path.join(directorio, "notas.txt")))
            with open(rutas[0], "rb") as f:
                self.assertTrue(f.read().startswith(b"\x89PNG"))


class TestIntegracionPortada(unittest.TestCase):
    def test_enlace_ficha_en_tarjeta(self):
        with open(os.path.join(os.path.dirname(__file__), "..",
                               "rss_prisma.py"), encoding="utf-8") as f:
            codigo = f.read()
        self.assertIn("ficha", codigo)
        self.assertIn("escribir_fichas(fichas)", codigo)
        self.assertIn("etiqueta_enfoque(f)", codigo)
        # El botón abre vista previa, no descarga directa.
        self.assertIn("nombre_vista_previa(i + 1)", codigo)
        self.assertNotIn('nombre_ficha(i + 1)}" download', codigo)
        # WhatsApp/X apuntan a la vista previa pública; copiar
        # enlace copia la historia completa en portada.
        self.assertIn("url_compartir = url_vista_previa(i + 1)", codigo)
        self.assertIn("wa.me/?text={texto_compartir}%20{url_compartir}", codigo)
        self.assertIn("intent/tweet?text={texto_compartir}&url={url_compartir}", codigo)
        self.assertIn("copiarEnlacePrisma(this, '{url_historia}')", codigo)



class TestPngFicha(unittest.TestCase):
    def test_png_dimensiones_y_nombre(self):
        import io
        from PIL import Image
        datos = png_ficha("Vivienda, precio y alquiler", ITEMS,
                          "23/12/2026 21:30",
                          "https://prismanews.github.io/prisma/#historia-1",
                          total_medios=7)
        self.assertTrue(datos.startswith(b"\x89PNG"))
        img = Image.open(io.BytesIO(datos))
        self.assertEqual(img.size, (1080, 1350))
        self.assertEqual(nombre_ficha(3), "historia-3.png")

    def test_png_titulares_largos(self):
        items = [{"medio": f"Medio {i}", "titulo": "Un titular muy largo " * 8,
                  "hora": "20:20 · hace 1 hora", "enfoque": "conservador"}
                 for i in range(6)]
        datos = png_ficha("Historia " * 12, items, "23/12/2026",
                          "https://prismanews.github.io/prisma/#historia-1",
                          total_medios=6)
        self.assertGreater(len(datos), 10000)



class TestVistaPrevia(unittest.TestCase):
    def test_vista_previa_con_descarga_y_compartir(self):
        html = html_vista_previa("Vivienda <b>precio</b>", 3,
                                 "https://prismanews.github.io/prisma/#historia-3")
        self.assertEqual(nombre_vista_previa(3), "historia-3.html")
        self.assertIn('<img class="ficha" src="historia-3.png"', html)
        self.assertIn('href="historia-3.png" download', html)
        self.assertIn("Descargar imagen PNG", html)
        self.assertIn("wa.me", html)
        self.assertIn("twitter.com/intent/tweet", html)
        self.assertIn("historia completa en Prisma", html)
        self.assertNotIn("<b>precio</b>", html)
        self.assertIn("&lt;b&gt;", html)

    def test_metadatos_sociales_absolutos(self):
        html = html_vista_previa('Vivienda "precio"', 3,
                                 "https://prismanews.github.io/prisma/#historia-3")
        self.assertEqual(url_vista_previa(3),
                         "https://prismanews.github.io/prisma/fichas/historia-3.html")
        self.assertEqual(url_imagen_ficha(3),
                         "https://prismanews.github.io/prisma/fichas/historia-3.png")
        self.assertIn('<meta property="og:image" content="https://prismanews.github.io/prisma/fichas/historia-3.png">', html)
        self.assertIn('<meta property="og:title" content="Prisma: Vivienda &quot;precio&quot;">', html)
        self.assertIn(f'<meta property="og:description" content="{DESCRIPCION_SOCIAL}">', html)
        self.assertIn("No determina qué medio tiene razón", DESCRIPCION_SOCIAL)
        self.assertIn('<meta property="og:url" content="https://prismanews.github.io/prisma/fichas/historia-3.html">', html)
        self.assertIn('<meta name="twitter:card" content="summary_large_image">', html)
        self.assertIn('<meta name="twitter:image" content="https://prismanews.github.io/prisma/fichas/historia-3.png">', html)
        # Compartir desde la vista previa apunta a ella misma (og:image).
        self.assertIn("fichas%2Fhistoria-3.html", html)

    def test_fallback_logo_sin_ficha(self):
        html = html_vista_previa("Vivienda", 3,
                                 "https://prismanews.github.io/prisma/#historia-3",
                                 hay_ficha=False)
        self.assertIn(f'<meta property="og:image" content="{URL_IMAGEN_GENERAL}">', html)
        self.assertEqual(URL_IMAGEN_GENERAL,
                         "https://prismanews.github.io/prisma/Logo.PNG")


if __name__ == "__main__":
    unittest.main()
