import ast
import html as html_mod
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from copiar import SCRIPT_COPIAR_PRISMA


class TestCopiar(unittest.TestCase):
    def test_fallback_textarea_execcommand(self):
        self.assertIn("document.createElement('textarea')", SCRIPT_COPIAR_PRISMA)
        self.assertIn("document.execCommand('copy')", SCRIPT_COPIAR_PRISMA)
        # clipboard primero, fallback si falla o no existe
        self.assertIn("navigator.clipboard.writeText(texto).then(",
                      SCRIPT_COPIAR_PRISMA)
        self.assertIn("function() { resolve(true); }, fallback",
                      SCRIPT_COPIAR_PRISMA)

    def test_confirmacion_solo_si_copio(self):
        self.assertIn("if (ok) {", SCRIPT_COPIAR_PRISMA)
        self.assertIn("'¡copiado!', '✅ Enlace copiado'",
                      SCRIPT_COPIAR_PRISMA)
        self.assertIn("toastPrisma('✅ Enlace copiado')",
                      SCRIPT_COPIAR_PRISMA)
        # si todo falla, copiar enlace sigue el enlace
        self.assertIn("window.location.href = url", SCRIPT_COPIAR_PRISMA)

    def test_cita_mismo_fallback_y_manual_si_falla(self):
        self.assertIn("copiarTextoPrisma(enlace.dataset.cita)",
                      SCRIPT_COPIAR_PRISMA)
        self.assertIn("'¡cita copiada!'", SCRIPT_COPIAR_PRISMA)
        self.assertIn("manual.open = true", SCRIPT_COPIAR_PRISMA)

    def test_script_en_portada_y_espana(self):
        ruta = os.path.join(os.path.dirname(__file__), "..", "rss_prisma.py")
        with open(ruta, encoding="utf-8") as f:
            codigo = f.read()
        self.assertEqual(codigo.count("{SCRIPT_COPIAR_PRISMA}"), 2)
        self.assertIn("from copiar import SCRIPT_COPIAR_PRISMA", codigo)

    def test_html_generado_portada_incluye_script_sin_marcador(self):
        # Genera la portada de verdad (sin importar rss_prisma, que carga
        # el modelo de embeddings al importarse): se extrae solo la función
        # generar_index_html y se ejecuta con sustitutos mínimos. Así se
        # comprueba el HTML resultante, no solo el código fuente: si el
        # bloque final dejara de ser f-string, el marcador quedaría literal
        # en la página servida y «copiar enlace» no funcionaría.
        ruta = os.path.join(os.path.dirname(__file__), "..", "rss_prisma.py")
        with open(ruta, encoding="utf-8") as f:
            codigo = f.read()
        arbol = ast.parse(codigo)
        funcion = next(nodo for nodo in arbol.body
                       if isinstance(nodo, ast.FunctionDef)
                       and nodo.name == "generar_index_html")
        entorno = {
            "html_mod": html_mod,
            "json": json,
            "SCRIPT_COPIAR_PRISMA": SCRIPT_COPIAR_PRISMA,
            "SCRIPT_TEMA_HEAD": "",
            "HTML_SELECTOR_TEMA": "",
            "ordenar_grupos_portada": lambda grupos, noticias: grupos,
            "escribir_fichas": lambda fichas: None,
        }
        exec(ast.get_source_segment(codigo, funcion), entorno)
        pagina = entorno["generar_index_html"](
            [], [], "26/12/2026 12:00", "2026-12-26T12:00:00+01:00",
            "prueba", 0)
        self.assertNotIn("{SCRIPT_COPIAR_PRISMA}", pagina)
        self.assertIn("function copiarEnlacePrisma", pagina)
        self.assertIn("function copiarCitaPrisma", pagina)
        self.assertIn("function copiarPortapapeles", pagina)


if __name__ == "__main__":
    unittest.main()
