"""Regresión del selector de tema (claro / oscuro / automático).

Sin navegador: se comprueba el módulo puro tema.py, que el CSS
responde a data-tema sin romper el automático
(prefers-color-scheme) y que las cuatro páginas generadas llevan
script anti-parpadeo en el head y selector en la cabecera.
"""

import os
import unittest

from tema import CLAVE_TEMA, HTML_SELECTOR_TEMA, MODOS_TEMA, SCRIPT_TEMA_HEAD

BASE = os.path.join(os.path.dirname(__file__), "..")


def leer(nombre):
    with open(os.path.join(BASE, nombre), encoding="utf-8") as f:
        return f.read()


class TestTemaModulo(unittest.TestCase):
    def test_tres_modos(self):
        self.assertEqual(MODOS_TEMA, ("claro", "oscuro", "auto"))
        for modo in MODOS_TEMA:
            self.assertIn(f'data-tema-opcion="{modo}"', HTML_SELECTOR_TEMA)

    def test_selector_iconos_y_accesible(self):
        for icono in ("☀️", "🌙", "⚙️"):
            self.assertIn(icono, HTML_SELECTOR_TEMA)
        self.assertIn('aria-label="Tema de la página"', HTML_SELECTOR_TEMA)
        self.assertIn('aria-pressed="false"', HTML_SELECTOR_TEMA)
        self.assertIn('type="button"', HTML_SELECTOR_TEMA)

    def test_script_aplica_antes_de_pintar_y_guarda(self):
        # Lee la elección y pone data-tema en <html> de inmediato.
        self.assertIn(f"localStorage.getItem('{CLAVE_TEMA}')", SCRIPT_TEMA_HEAD)
        self.assertIn("setAttribute('data-tema'", SCRIPT_TEMA_HEAD)
        # Por defecto, automático.
        self.assertIn("var tema = 'auto'", SCRIPT_TEMA_HEAD)
        # Al pulsar: guarda y marca el botón activo.
        self.assertIn(f"localStorage.setItem('{CLAVE_TEMA}'", SCRIPT_TEMA_HEAD)
        self.assertIn("aria-pressed", SCRIPT_TEMA_HEAD)
        self.assertIn("data-tema-opcion", SCRIPT_TEMA_HEAD)

    def test_sin_dependencias_externas(self):
        self.assertNotIn("http://", SCRIPT_TEMA_HEAD + HTML_SELECTOR_TEMA)
        self.assertNotIn("https://", SCRIPT_TEMA_HEAD + HTML_SELECTOR_TEMA)
        self.assertNotIn("src=", SCRIPT_TEMA_HEAD)


class TestTemaCss(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.css = leer("prisma.css")

    def test_oscuro_elegido_a_mano(self):
        self.assertIn(':root[data-tema="oscuro"]', self.css)
        bloque = self.css.split(':root[data-tema="oscuro"]', 1)[1]
        self.assertIn("--bg-primary: #0f172a", bloque)
        self.assertIn("color-scheme: dark", bloque)

    def test_automatico_sigue_al_sistema(self):
        # Sistema en oscuro y sin elección clara: oscuro. Con claro
        # elegido, la media query no pisa.
        self.assertIn("@media (prefers-color-scheme: dark)", self.css)
        self.assertIn(':root:not([data-tema="claro"])', self.css)

    def test_claro_por_defecto(self):
        raiz = self.css.split("@media (prefers-color-scheme: dark)", 1)[0]
        self.assertIn("--bg-primary: #ffffff", raiz)
        self.assertIn("color-scheme: light", raiz)

    def test_variables_oscuras_identicas_en_ambas_vias(self):
        # La vía automática y la manual deben dar el mismo oscuro.
        automatico = self.css.split(':root:not([data-tema="claro"]) {', 1)[1]
        manual = self.css.split(':root[data-tema="oscuro"] {', 1)[1]
        for var in ("--bg-primary", "--bg-secondary", "--text-primary",
                    "--text-secondary", "--border-light", "--glass-bg"):
            valor_auto = automatico.split(var + ":", 1)[1].split(";")[0]
            valor_manual = manual.split(var + ":", 1)[1].split(";")[0]
            self.assertEqual(valor_auto, valor_manual, var)

    def test_selector_estilizado(self):
        self.assertIn(".tema-selector", self.css)
        self.assertIn('.tema-selector button[aria-pressed="true"]', self.css)


class TestTemaPaginas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rss = leer("rss_prisma.py")

    def test_cuatro_paginas_con_script_y_selector(self):
        # Portada, España en el mundo, Sobre Prisma y Vigilante.
        self.assertEqual(self.rss.count("{SCRIPT_TEMA_HEAD}"), 4)
        self.assertEqual(self.rss.count("{HTML_SELECTOR_TEMA}"), 4)
        self.assertIn("from tema import HTML_SELECTOR_TEMA, SCRIPT_TEMA_HEAD",
                      self.rss)

    def test_script_en_head_antes_del_css(self):
        # Anti-parpadeo: tras el charset y antes de prisma.css.
        for trozo in self.rss.split("{SCRIPT_TEMA_HEAD}")[1:]:
            self.assertIn("prisma.css", trozo.split("</head>")[0])

    def test_resultados_buscar_respeta_la_eleccion(self):
        buscar = leer("buscar.py")
        self.assertIn("{SCRIPT_TEMA_HEAD}", buscar)


if __name__ == "__main__":
    unittest.main()
