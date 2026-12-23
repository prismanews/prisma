"""Pruebas de la caché por modelo y de la etiqueta de medios.

Sin cargar el modelo de IA: solo pickle y texto.
"""

import os
import pickle
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agrupacion import etiqueta_medios
from cache_embeddings import cargar_cache, guardar_cache


class TestCachePorModelo(unittest.TestCase):
    def setUp(self):
        fd, self.ruta = tempfile.mkstemp(suffix=".pkl")
        os.close(fd)
        os.unlink(self.ruta)

    def tearDown(self):
        if os.path.exists(self.ruta):
            os.unlink(self.ruta)

    def test_sin_archivo_devuelve_vacio(self):
        self.assertEqual(cargar_cache(self.ruta, "modelo-a"), {})

    def test_mismo_modelo_reutiliza(self):
        guardar_cache(self.ruta, "modelo-a", {"k": [0.1, 0.2]})
        self.assertEqual(cargar_cache(self.ruta, "modelo-a"), {"k": [0.1, 0.2]})

    def test_otro_modelo_invalida(self):
        guardar_cache(self.ruta, "modelo-viejo", {"k": [0.1, 0.2]})
        self.assertEqual(cargar_cache(self.ruta, "modelo-nuevo"), {})

    def test_formato_antiguo_sin_modelo_invalida_sin_romper(self):
        with open(self.ruta, "wb") as f:
            pickle.dump({"k": [0.1, 0.2]}, f)
        self.assertEqual(cargar_cache(self.ruta, "modelo-nuevo"), {})

    def test_archivo_corrupto_devuelve_vacio(self):
        with open(self.ruta, "wb") as f:
            f.write(b"esto no es un pickle")
        self.assertEqual(cargar_cache(self.ruta, "modelo-a"), {})


class TestEtiquetaMedios(unittest.TestCase):
    def test_singular(self):
        self.assertEqual(etiqueta_medios(1), "1 medio")

    def test_plural(self):
        self.assertEqual(etiqueta_medios(3), "3 medios")
        self.assertEqual(etiqueta_medios(0), "0 medios")

    def test_sufijos(self):
        self.assertEqual(
            etiqueta_medios(1, " diferente", " diferentes"), "1 medio diferente")
        self.assertEqual(
            etiqueta_medios(4, " diferente", " diferentes"), "4 medios diferentes")


if __name__ == "__main__":
    unittest.main()
