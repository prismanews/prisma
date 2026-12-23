import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from enfoques import (html_lo_que_no_cuentan, html_mapa_enfoques,
                      medios_ausentes)
from sesgo import clasificar_medio, posicion_mapa

MATIZ = "en los feeds y el periodo analizados"


def fila(medio, estado, posicion):
    return {"medio": medio, "estado": estado, "posicion": posicion}


class TestMapaEnfoques(unittest.TestCase):
    def test_punto_solo_con_orientacion(self):
        html = html_mapa_enfoques([
            fila("El País", "orientacion", 22),
            fila("El Mundo", "orientacion", 78),
            fila("Xataka", "sin_senal", None),
            fila("Europa Press", "mixto", None),
        ])
        self.assertEqual(html.count("mapa-punto"), 2)
        self.assertIn("left: 22%", html)
        self.assertIn("left: 78%", html)
        self.assertIn("sin señal clara", html)
        self.assertIn("enfoque mixto", html)
        self.assertIn("Progresista", html)
        self.assertIn("Conservador", html)
        # Sin porcentajes por medio: no se inventa precisión.
        self.assertNotIn("%</", html.replace("left: 22%", "")
                         .replace("left: 78%", ""))

    def test_sin_orientacion_no_hay_mapa(self):
        html = html_mapa_enfoques([
            fila("Xataka", "sin_senal", None),
            fila("Microsiervos", "sin_senal", None),
        ])
        self.assertEqual(html, "")

    def test_un_solo_medio_no_hay_mapa(self):
        self.assertEqual(
            html_mapa_enfoques([fila("El País", "orientacion", 22)]), "")

    def test_escapa_nombre_de_medio(self):
        html = html_mapa_enfoques([
            fila("<script>", "orientacion", 22),
            fila("El Mundo", "orientacion", 78),
        ])
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)


class TestClasificarMedio(unittest.TestCase):
    def test_neutro_sin_senal_y_sin_posicion(self):
        # Similitudes tipo Apple/EEI: débiles, no hay punto.
        r = clasificar_medio(0.122, 0.173)
        self.assertEqual(r["estado"], "sin_senal")
        self.assertIsNone(posicion_mapa(r))

    def test_mixto_sin_posicion(self):
        r = clasificar_medio(0.389, 0.397)
        self.assertEqual(r["estado"], "mixto")
        self.assertIsNone(posicion_mapa(r))

    def test_orientacion_posicion_en_el_eje(self):
        prog = clasificar_medio(0.535, 0.323)
        cons = clasificar_medio(0.262, 0.430)
        self.assertLess(posicion_mapa(prog), 50)
        self.assertGreater(posicion_mapa(cons), 50)
        # Nunca en los extremos: estimación acotada 15-85.
        extremo = clasificar_medio(0.90, 0.10)
        self.assertGreaterEqual(posicion_mapa(extremo), 15)
        self.assertLessEqual(posicion_mapa(extremo), 85)


class TestLoQueNoCuentan(unittest.TestCase):
    def test_ausentes_unicos_y_ordenados(self):
        self.assertEqual(
            medios_ausentes(["El País", "El Mundo", "El País", "Xataka"],
                            ["El País"]),
            ["El Mundo", "Xataka"])

    def test_lista_corta_en_linea_con_matiz(self):
        html = html_lo_que_no_cuentan(["El Mundo", "Xataka"], 22)
        self.assertIn("Lo que no cuentan:", html)
        self.assertIn("El Mundo y Xataka no han publicado", html)
        self.assertIn(MATIZ, html)
        self.assertNotIn("<details", html)
        # Nunca omisión deliberada.
        self.assertNotIn("ocultan", html)
        self.assertNotIn("omiten", html)

    def test_un_ausente_en_singular(self):
        html = html_lo_que_no_cuentan(["Xataka"], 22)
        self.assertIn("Xataka no ha publicado", html)
        self.assertIn(MATIZ, html)

    def test_lista_larga_plegable(self):
        ausentes = [f"Medio {i}" for i in range(17)]
        html = html_lo_que_no_cuentan(ausentes, 22)
        self.assertIn("<details", html)
        self.assertIn("17 de 22 medios analizados no han publicado", html)
        self.assertIn(MATIZ, html)
        self.assertIn("Medio 16", html)

    def test_todos_publicaron(self):
        html = html_lo_que_no_cuentan([], 22)
        self.assertIn("todos los medios analizados han publicado", html)
        self.assertIn(MATIZ, html)


if __name__ == "__main__":
    unittest.main()
