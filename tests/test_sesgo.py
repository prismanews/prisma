"""Pruebas puras del indicador de encuadre (sin cargar el modelo).

Las similitudes de ejemplo son las medidas el 2026-12-23 con el modelo
multilingüe sobre titulares reales y controles (ver sesgo.py).
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sesgo import (REFERENCIAS_PROGRESISTAS, REFERENCIAS_CONSERVADORAS,
                   clasificar_encuadre, similitud_top_k)


class TestReferencias(unittest.TestCase):
    def test_listas_equilibradas(self):
        self.assertEqual(len(REFERENCIAS_PROGRESISTAS),
                         len(REFERENCIAS_CONSERVADORAS))


class TestSimilitudTopK(unittest.TestCase):
    def test_media_de_las_cinco_mayores(self):
        self.assertAlmostEqual(
            similitud_top_k([0.9, 0.8, 0.7, 0.6, 0.5, 0.1, -0.2]), 0.7)

    def test_menos_de_cinco(self):
        self.assertAlmostEqual(similitud_top_k([0.4, 0.2]), 0.3)

    def test_vacio(self):
        self.assertEqual(similitud_top_k([]), 0.0)


class TestCuatroEstados(unittest.TestCase):
    def test_datos_insuficientes(self):
        r = clasificar_encuadre(0.60, 0.10, 1)
        self.assertEqual(r["estado"], "insuficiente")
        self.assertIsNone(r["pct_prog"])

    def test_sin_senal_similitud_debil(self):
        # Apple/TikTok medido: 0,122 / 0,173. Antes: 91% conservador.
        r = clasificar_encuadre(0.122, 0.173, 2)
        self.assertEqual(r["estado"], "sin_senal")
        self.assertIsNone(r["pct_cons"])

    def test_sin_senal_diferencia_pequena(self):
        # Francia presidenciales medido: 0,154 / 0,209. Antes: 96% cons.
        r = clasificar_encuadre(0.154, 0.209, 2)
        self.assertEqual(r["estado"], "sin_senal")

    def test_enfoque_mixto(self):
        # Navidad medido: 0,234 / 0,316, coincidencia con ambos lados.
        r = clasificar_encuadre(0.234, 0.316, 3)
        self.assertEqual(r["estado"], "mixto")
        self.assertIsNone(r["pct_prog"])

    def test_orientacion_progresista(self):
        # Control progresista medido: 0,535 / 0,323.
        r = clasificar_encuadre(0.535, 0.323, 3)
        self.assertEqual(r["estado"], "orientacion")
        self.assertEqual(r["pct_prog"], 82)
        self.assertEqual(r["pct_cons"], 18)

    def test_orientacion_conservadora(self):
        # Álvarez de Toledo medido: 0,262 / 0,430. Antes: 68% cons.
        r = clasificar_encuadre(0.262, 0.430, 7)
        self.assertEqual(r["estado"], "orientacion")
        self.assertEqual(r["pct_cons"], 75)

    def test_porcentaje_acotado(self):
        r = clasificar_encuadre(0.90, 0.10, 5)
        self.assertEqual(r["pct_prog"], 85)
        r = clasificar_encuadre(0.10, 0.90, 5)
        self.assertEqual(r["pct_prog"], 15)


if __name__ == "__main__":
    unittest.main()


class TestRegresionRefugiados(unittest.TestCase):
    """Batería de refugiados (2026-12-23, modelo multilingüe).

    Objetivo de Óscar: «refugiados» no equivale automáticamente a una
    orientación. Similitudes medidas por grupo de 3 titulares estilo
    prensa; antes del ajuste de referencias, el grupo neutral salía
    69% progresista y el de vocabulario conservador 68% progresista.
    """

    def test_grupo_progresista_orientacion(self):
        r = clasificar_encuadre(0.430, 0.309, 3)
        self.assertEqual(r["estado"], "orientacion")
        self.assertEqual(r["pct_prog"], 68)

    def test_grupo_conservador_no_progresista(self):
        # Coincide con ambos lados: mixto, nunca orientación progresista.
        r = clasificar_encuadre(0.389, 0.397, 3)
        self.assertEqual(r["estado"], "mixto")
        self.assertIsNone(r["pct_prog"])

    def test_grupo_neutral_sin_senal(self):
        # Descriptivo: llegadas, cifras ACNUR, apertura de centro.
        r = clasificar_encuadre(0.288, 0.190, 3)
        self.assertEqual(r["estado"], "sin_senal")
        self.assertIsNone(r["pct_prog"])

    def test_vocabulario_similar_encuadre_progresista(self):
        r = clasificar_encuadre(0.451, 0.307, 3)
        self.assertEqual(r["estado"], "orientacion")
        self.assertEqual(r["pct_prog"], 72)

    def test_vocabulario_similar_encuadre_conservador_no_progresista(self):
        r = clasificar_encuadre(0.445, 0.346, 3)
        self.assertEqual(r["estado"], "mixto")
        self.assertIsNone(r["pct_prog"])

    def test_fallo_conocido_no_se_fuerza(self):
        # «España acogerá a más refugiados de Ucrania…»: señal
        # contradictoria, se muestra mixto en vez de inventar orientación.
        r = clasificar_encuadre(0.286, 0.368, 2)
        self.assertEqual(r["estado"], "mixto")
