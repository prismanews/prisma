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


if __name__ == "__main__":
    unittest.main()
