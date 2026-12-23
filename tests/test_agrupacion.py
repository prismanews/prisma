"""Pruebas de la agrupación con doble condición.

Los vectores son sintéticos: representan la cercanía semántica que daría
el modelo. Lo que se prueba es la guardia: aunque dos titulares estén
semánticamente cerca, no comparten tarjeta si no comparten historia.
"""

import os
import sys
import unittest
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agrupacion import clusterizar_con_guardia, comparten_historia


class TestCompartenHistoria(unittest.TestCase):
    def test_misma_entidad(self):
        self.assertTrue(comparten_historia(
            "Cayetana Álvarez de Toledo presidirá el Congreso",
            "Álvarez de Toledo, de dinamitar puentes a presidir el Congreso",
        ))

    def test_historias_distintas(self):
        # Casos reales vistos en Prisma el 16/12/2026.
        self.assertFalse(comparten_historia(
            "La AEMET avisa de lluvias intensas este fin de semana",
            "Los censos del siglo XVIII revelan cómo era la España rural",
        ))
        self.assertFalse(comparten_historia(
            "La abuela cocinera que triunfa con sus recetas de siempre",
            "Un coronel venezolano denuncia la situación en su país",
        ))

    def test_palabras_genericas_no_cuentan(self):
        self.assertFalse(comparten_historia(
            "El Gobierno anuncia nuevas medidas para España",
            "El Gobierno de España presenta hoy su nuevo plan",
        ))


class TestClusterizarConGuardia(unittest.TestCase):
    def test_agrupa_misma_historia(self):
        titulos = [
            "Cayetana Álvarez de Toledo presidirá el Congreso de los Diputados",
            "Cayetana Álvarez de Toledo presidirá el Congreso y Pedro Rollán el Senado",
            "Feijóo apuesta por Cayetana Álvarez de Toledo para el Congreso",
        ]
        embeddings = [[1.0, 0.0], [0.95, 0.1], [0.9, 0.2]]
        grupos = clusterizar_con_guardia(embeddings, titulos)
        self.assertEqual(grupos, [[0, 1, 2]])

    def test_no_mezcla_historias_aunque_se_parezcan(self):
        # Vectores casi idénticos: sin guardia irían a la misma tarjeta.
        titulos = [
            "La AEMET avisa de lluvias intensas este fin de semana",
            "Aviso de la AEMET por lluvias y tormentas en el norte",
            "Los censos del siglo XVIII revelan cómo era la España rural",
        ]
        embeddings = [[1.0, 0.0], [0.98, 0.05], [0.97, 0.08]]
        grupos = clusterizar_con_guardia(embeddings, titulos)
        self.assertEqual(grupos, [[0, 1]])

    def test_no_deriva_lejos_de_la_semilla(self):
        # El tercero comparte palabra con el segundo, pero ya está lejos
        # semánticamente de la historia semilla: no entra.
        titulos = [
            "El Congreso aprueba la reforma de las pensiones",
            "Pensiones: el Congreso debate la reforma esta semana",
            "La reforma del mercado laboral llega al Senado",
        ]
        embeddings = [[1.0, 0.0], [0.85, 0.3], [0.45, 0.89]]
        grupos = clusterizar_con_guardia(embeddings, titulos)
        self.assertEqual(grupos, [[0, 1]])


    def test_mismo_personaje_historias_distintas_no_se_mezclan(self):
        # Mismo personaje, historias distintas: comparten entidad, pero
        # la cercanía semántica con la semilla es baja y no deben mezclarse.
        noticias = [
            "Cayetana Álvarez de Toledo presidirá el Congreso",
            "Álvarez de Toledo presidirá el Congreso de los Diputados",
            "Cayetana Álvarez de Toledo presenta su nuevo libro de memorias",
        ]
        embeddings = np.array([
            [1.0, 0.0, 0.0],
            [0.95, 0.31, 0.0],
            [0.30, 0.0, 0.95],
        ])
        grupos = clusterizar_con_guardia(embeddings, noticias, umbral_cluster=0.55, umbral_semilla=0.50)
        self.assertIn([0, 1], grupos)
        self.assertNotIn(2, [i for g in grupos if 0 in g for i in g])


if __name__ == "__main__":
    unittest.main()