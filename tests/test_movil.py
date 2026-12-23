"""Regresión de vista móvil (capturas de Óscar en iPhone, 23/12/2026).

Sin navegador: se comprueba que las reglas que arreglan lo visible en
las capturas siguen en prisma.css y en el CSS en línea de Sobre
Prisma (que va después de prisma.css y lo pisaba).
"""

import os
import re
import unittest

BASE = os.path.join(os.path.dirname(__file__), "..")


def leer(nombre):
    with open(os.path.join(BASE, nombre), encoding="utf-8") as f:
        return f.read()


def bloque_movil(css, ancho):
    """Último bloque @media (max-width: ancho) del CSS."""
    bloques = re.findall(
        r"@media \(max-width: " + str(ancho) + r"px\) \{(.*?)\n\}",
        css, flags=re.S)
    return bloques[-1] if bloques else ""


class TestMovilCss(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.css = leer("prisma.css")
        cls.rss = leer("rss_prisma.py")
        cls.movil768 = bloque_movil(cls.css, 768)
        cls.movil480 = bloque_movil(cls.css, 480)

    def test_cabecera_no_fija_y_compacta_en_movil(self):
        self.assertIn(".header", self.movil768)
        self.assertIn("position: static", self.movil768)
        self.assertIn(".header .explicacion", self.movil768)
        self.assertIn("display: none", self.movil768)

    def test_compartir_en_fila_no_en_vertical(self):
        # .card p pasa a columna en móvil; compartir debe seguir en fila.
        self.assertIn(".card p.compartir-historia", self.movil768)
        self.assertIn("flex-direction: row", self.movil768)

    def test_flotantes_ocultos_en_movil(self):
        self.assertIn(".compartir-flotante", self.movil768)
        flotante = self.movil768.split(".compartir-flotante", 1)[1]
        self.assertIn("display: none", flotante)

    def test_sobre_prisma_tamanos_moviles(self):
        # En prisma.css y en el CSS en línea de Sobre, que lo pisa.
        self.assertIn(".hero-about h1", self.movil480)
        self.assertIn("font-size: 1.45rem", self.movil480)
        self.assertIn("@media (max-width: 480px)", self.rss)
        sobre_movil = self.rss.split("@media (max-width: 480px)", 1)[1]
        self.assertIn(".hero-about h1", sobre_movil)
        self.assertIn("1.45rem", sobre_movil)


if __name__ == "__main__":
    unittest.main()
