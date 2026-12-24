import csv
import io
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from explora import (cita_historia, csv_historia, html_explora, nombre_csv,
                     normalizar_busqueda, preparar_historias)
from fichas import escribir_fichas

AHORA = 1798062000  # 23/12/2026 ~22:40 Europe/Madrid

HISTORICO = {"version": 1, "historias": {
    "abc": {
        "titulo": "Vivienda, precio y alquiler",
        "primera_vez": AHORA - 90000, "ultima_vez": AHORA - 3600,
        "titulares": [
            {"medio": "El País", "titulo": "La vivienda sube otro mes",
             "link": "https://elpais.example/1", "fecha": AHORA - 7200},
            {"medio": "El Mundo", "titulo": "El precio se dispara",
             "link": "https://elmundo.example/2", "fecha": AHORA - 3600},
        ],
    },
    "roto": "no es un dict",
}}

ACTUALES = [{
    "clave": "abc", "titulo": "Vivienda, precio y alquiler",
    "ancla": "historia-2",
    "titulares": [
        {"medio": "El País", "titulo": "La vivienda sube otro mes",
         "link": "https://elpais.example/1", "fecha": AHORA - 7200},
        {"medio": "eldiario.es", "titulo": "Alquileres por las nubes",
         "link": "https://eldiario.example/3", "fecha": AHORA - 600},
    ],
}]


class TestPrepararHistorias(unittest.TestCase):
    def test_fusiona_historico_y_actuales_sin_duplicar(self):
        historias = preparar_historias(HISTORICO, ACTUALES, AHORA)
        self.assertEqual(len(historias), 1)
        h = historias[0]
        self.assertEqual(h["ancla"], "historia-2")
        self.assertEqual(len(h["titulares"]), 3)  # enlace repetido, una vez
        self.assertEqual(h["medios"],
                         ["El Mundo", "El País", "eldiario.es"])
        # Orden cronológico de titulares
        fechas = [t["fecha"] for t in h["titulares"]]
        self.assertEqual(fechas, sorted(fechas))

    def test_historico_vacio_o_corrupto_no_rompe(self):
        for historico in (None, {}, {"historias": "x"},
                          {"version": 1, "historias": {}}):
            self.assertEqual(preparar_historias(historico, [], AHORA), [])
        # Con actuales, la página tiene contenido aunque falte histórico
        historias = preparar_historias(None, ACTUALES, AHORA)
        self.assertEqual(len(historias), 1)

    def test_busqueda_sin_acentos(self):
        self.assertEqual(normalizar_busqueda("  Vivienda ÁÉÍ  "),
                         "vivienda aei")
        h = preparar_historias(HISTORICO, [], AHORA)[0]
        self.assertIn("vivienda", h["busqueda"])
        self.assertIn("el pais", h["busqueda"])


class TestHtmlExplora(unittest.TestCase):
    def pagina(self, historias):
        return html_explora(historias, "23/12/2026 22:40",
                            "2026-12-23T22:40:00", 123, 22, AHORA)

    def test_buscador_filtros_y_tarjetas(self):
        pagina = self.pagina(preparar_historias(HISTORICO, ACTUALES, AHORA))
        self.assertIn('id="explora-texto"', pagina)
        self.assertIn('id="explora-medio"', pagina)
        self.assertIn('value="hoy"', pagina)
        self.assertIn('value="ayer"', pagina)
        self.assertIn('value="7dias"', pagina)
        self.assertIn("Vivienda, precio y alquiler", pagina)
        self.assertIn("3 medios", pagina)
        self.assertIn('href="index.html#historia-2"', pagina)
        self.assertIn("ver en portada", pagina)
        self.assertIn('href="https://elpais.example/1"', pagina)
        self.assertIn("data-busqueda=", pagina)
        self.assertIn("data-dia=", pagina)
        # Tema y navegación coherentes
        self.assertIn("prisma-tema", pagina)
        self.assertIn('href="explora.html" class="active"', pagina)
        self.assertIn("prisma.css", pagina)
        self.assertIn("no decide qué medio tiene razón", pagina)

    def test_sin_archivo_pagina_honesta(self):
        pagina = self.pagina([])
        self.assertIn("El archivo se está construyendo", pagina)
        self.assertNotIn('id="explora-texto"', pagina)

    def test_escapa_titulares_y_enlaces(self):
        actuales = [{"clave": "x", "titulo": "<script>alert(1)</script>",
                     "ancla": None,
                     "titulares": [{"medio": "M<b>",
                                    "titulo": "Titular <i>malo</i>",
                                    "link": "javascript:alert(1)",
                                    "fecha": AHORA}]}]
        pagina = self.pagina(preparar_historias(None, actuales, AHORA))
        self.assertNotIn("<script>alert(1)</script>", pagina)
        self.assertNotIn("javascript:alert", pagina)
        self.assertIn("&lt;script&gt;", pagina)


class TestCsvHistoria(unittest.TestCase):
    def test_columnas_enfoque_solo_con_senal(self):
        texto = csv_historia([
            {"medio": "El País", "titulo": "La vivienda, otra vez",
             "fecha": AHORA - 7200, "link": "https://elpais.example/1",
             "enfoque": "progresista"},
            {"medio": "El Mundo", "titulo": "Sin señal clara",
             "fecha": 0, "link": "https://elmundo.example/2",
             "enfoque": None},
            {"medio": "X", "titulo": "Mixto", "fecha": AHORA,
             "link": "https://x.example/3", "enfoque": "mixto"},
        ])
        filas = list(csv.reader(io.StringIO(texto.lstrip("\ufeff"))))
        self.assertEqual(filas[0], ["medio", "titular", "fecha_hora_iso",
                                    "url", "enfoque_estimado"])
        self.assertEqual(filas[1][0], "El País")
        self.assertEqual(filas[1][1], "La vivienda, otra vez")
        self.assertIn("2026-12-23T", filas[1][2])
        self.assertIn("+01:00", filas[1][2])
        self.assertEqual(filas[1][4], "progresista")
        self.assertEqual(filas[2][2], "")   # sin fecha, no se inventa
        self.assertEqual(filas[2][4], "")   # sin señal, no se etiqueta
        self.assertEqual(filas[3][4], "")   # mixto tampoco

    def test_nombre_y_limpieza_en_fichas(self):
        self.assertEqual(nombre_csv(3), "datos-historia-3.csv")
        with tempfile.TemporaryDirectory() as tmp:
            escribir_fichas({nombre_csv(1): "viejo"}, directorio=tmp)
            escribir_fichas({nombre_csv(2): "nuevo"}, directorio=tmp)
            self.assertFalse(os.path.exists(
                os.path.join(tmp, nombre_csv(1))))
            self.assertTrue(os.path.exists(
                os.path.join(tmp, nombre_csv(2))))


class TestCitaHistoria(unittest.TestCase):
    URL = "https://prismanews.github.io/prisma/fichas/historia-1.html"

    def item(self, medio, titulo, fecha, **extra):
        base = {"medio": medio, "titulo": titulo, "fecha": fecha,
                "link": "https://example.com/x", "enfoque": None}
        base.update(extra)
        return base

    def test_cita_completa_dos_medios(self):
        cita = cita_historia("las consultas de investidura", [
            self.item("eldiario.es", "Felipe VI abre consultas",
                      AHORA - 7200),
            self.item("The Objective", "El Rey recibe a los partidos",
                      AHORA - 3600),
        ], self.URL, AHORA)
        self.assertTrue(cita.startswith(
            "En la historia comparada por Prisma sobre las consultas "
            "de investidura, eldiario.es publicó «Felipe VI abre "
            "consultas» a las "))
        self.assertIn(" y The Objective publicó «El Rey recibe a "
                      "los partidos» a las ", cita)
        self.assertIn(" del 23 de diciembre de 2026.", cita)
        self.assertIn("La comparación recoge los titulares y horarios "
                      "disponibles en los feeds analizados.", cita)
        self.assertTrue(cita.endswith(
            f"Fuente: Prisma · {self.URL} · Consultado el "
            "23 de diciembre de 2026."))

    def test_maximo_ocho_medios_y_resto(self):
        items = [self.item(f"Medio {n}", f"Titular {n}", AHORA - n * 600)
                 for n in range(10)]
        # Segunda aportación del mismo medio: no se cita dos veces
        items.append(self.item("Medio 0", "Otro titular", AHORA))
        cita = cita_historia("vivienda", items, self.URL, AHORA)
        self.assertEqual(cita.count("publicó"), 8)
        self.assertIn("y 2 medios más del 23 de diciembre de 2026.",
                      cita)
        self.assertNotIn("Titular 8", cita)
        self.assertNotIn("Otro titular", cita)

    def test_un_medio_mas_en_singular(self):
        items = [self.item(f"Medio {n}", f"Titular {n}", AHORA)
                 for n in range(9)]
        cita = cita_historia("vivienda", items, self.URL, AHORA)
        self.assertIn("y 1 medio más", cita)

    def test_sin_hora_no_se_inventa(self):
        cita = cita_historia("vivienda", [
            self.item("El País", "Sin fecha en el feed", 0),
            self.item("El Mundo", "Fecha no conocida", AHORA,
                      fecha_conocida=False),
        ], self.URL, AHORA)
        self.assertEqual(cita.count("(sin hora en el feed)"), 2)
        self.assertNotIn("a las", cita)
        # La única fecha es la de consulta
        self.assertEqual(cita.count("23 de diciembre de 2026"), 1)

    def test_dias_distintos_cada_uno_con_su_fecha(self):
        cita = cita_historia("vivienda", [
            self.item("El País", "Ayer", AHORA - 90000),
            self.item("El Mundo", "Hoy", AHORA - 3600),
        ], self.URL, AHORA)
        self.assertIn("del 22 de diciembre de 2026", cita)
        self.assertIn("del 23 de diciembre de 2026. La comparación",
                      cita)


class TestIntegracionPortada(unittest.TestCase):
    def test_enlace_datos_y_explora_en_navegacion(self):
        ruta = os.path.join(os.path.dirname(__file__), "..", "rss_prisma.py")
        with open(ruta, encoding="utf-8") as f:
            codigo = f.read()
        self.assertIn('>datos</a>', codigo)
        self.assertIn("csv_historia(", codigo)
        # Cita automática: enlace, copiado con confirmación y
        # desplegable manual si no hay portapapeles
        self.assertIn(">cita</a>", codigo)
        self.assertIn("cita_historia(titular, items_datos", codigo)
        # La confirmación vive en copiar.py (script común)
        ruta_copiar = os.path.join(os.path.dirname(__file__), "..",
                                   "copiar.py")
        with open(ruta_copiar, encoding="utf-8") as f:
            self.assertIn("¡cita copiada!", f.read())
        self.assertIn('class="cita-manual"', codigo)
        self.assertIn("Para citar:", codigo)
        self.assertIn('open("explora.html"', codigo)
        # Explora en las 4 navegaciones principales
        self.assertGreaterEqual(
            codigo.count('<a href="explora.html">🔎 Explora</a>'), 4)


if __name__ == "__main__":
    unittest.main()
