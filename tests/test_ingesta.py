import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agrupacion import palabras_clave
from espana import html_tarjetas_espana
from ingesta import (es_termino_tecnico, filtrar_por_antiguedad,
                     limpiar_html, ordenar_grupos_portada)

AHORA = 1_800_000_000
DIA = 86400


def noticia(medio, titulo="Titular", dias=0, conocida=True):
    return {"medio": medio, "titulo": titulo, "resumen": "",
            "link": f"https://example.com/{medio}/{titulo}",
            "fecha": AHORA - dias * DIA, "fecha_conocida": conocida}


class TestLimpieza(unittest.TestCase):
    def test_yorokobu_css_en_titular(self):
        sucio = (".st0, .st1 {fill: #F5A623;}.st1 {fill-rule: evenodd;} "
                 "Gaudí, un genio sin papeles")
        self.assertEqual(limpiar_html(sucio), "Gaudí, un genio sin papeles")

    def test_bloques_style_script_svg_y_entidades(self):
        self.assertEqual(
            limpiar_html("<style>.a{color:red}</style>Uno &amp; dos"),
            "Uno & dos")
        self.assertEqual(
            limpiar_html("&lt;svg&gt;&lt;path/&gt;&lt;/svg&gt;Titular"),
            "Titular")
        self.assertEqual(
            limpiar_html("<script>alert(1)</script>Noticia <b>real</b>"),
            "Noticia real")

    def test_no_rompe_titulares_normales(self):
        titulo = "El Gobierno anuncia 6.000 euros para vivienda"
        self.assertEqual(limpiar_html(titulo), titulo)

    def test_terminos_tecnicos_fuera_de_etiquetas(self):
        for palabra in ("fill", "f5a623st1", "fillrule", "st0", "svg"):
            self.assertTrue(es_termino_tecnico(palabra), palabra)
        claves = palabras_clave(
            ".st0, .st1 {fill: #F5A623;} Gaudí, un genio sin papeles")
        self.assertIn("gaudi", claves)
        self.assertFalse(claves & {"fill", "f5a623st1", "fillrule", "st0"})


class TestAntiguedad(unittest.TestCase):
    def test_verne_2021_fuera(self):
        noticias = [noticia("Verne", "Vieja", dias=2119),
                    noticia("Verne", "Nueva", dias=0)]
        quedan = filtrar_por_antiguedad(noticias, AHORA)
        self.assertEqual([n["titulo"] for n in quedan], ["Nueva"])

    def test_limite_72_horas(self):
        noticias = [noticia("A", "Dentro", dias=3),
                    noticia("A", "Fuera", dias=3.1)]
        quedan = filtrar_por_antiguedad(noticias, AHORA)
        self.assertEqual([n["titulo"] for n in quedan], ["Dentro"])

    def test_sin_fecha_feed_vivo_se_conserva(self):
        noticias = [noticia("A", "Con fecha", dias=0),
                    noticia("A", "Sin fecha", conocida=False)]
        self.assertEqual(len(filtrar_por_antiguedad(noticias, AHORA)), 2)

    def test_sin_fecha_feed_zombi_fuera(self):
        noticias = [noticia("Verne", "Vieja", dias=2119),
                    noticia("Verne", "Sin fecha", conocida=False)]
        self.assertEqual(filtrar_por_antiguedad(noticias, AHORA), [])

    def test_sin_fecha_sin_referencia_se_conserva(self):
        noticias = [noticia("A", "Sin fecha", conocida=False)]
        self.assertEqual(len(filtrar_por_antiguedad(noticias, AHORA)), 1)


class TestCoberturaUnica(unittest.TestCase):
    def test_comparadas_antes_que_unicas(self):
        noticias = [noticia("Apple"), noticia("Apple"),
                    noticia("El País"), noticia("El Mundo")]
        grupos = [[0, 1], [2, 3]]
        self.assertEqual(ordenar_grupos_portada(grupos, noticias),
                         [[2, 3], [0, 1]])


class TestFuentePortada(unittest.TestCase):
    """Regresiones sobre el HTML que genera rss_prisma.py.

    No se importa rss_prisma (carga el modelo); se comprueba el
    código fuente, como hacen test_movil/test_fichas.
    """

    @classmethod
    def setUpClass(cls):
        ruta = os.path.join(os.path.dirname(__file__), "..", "rss_prisma.py")
        with open(ruta, encoding="utf-8") as f:
            cls.codigo = f.read()

    def test_copiar_enlace_copia_historia_no_ficha(self):
        self.assertIn(
            "copiarEnlacePrisma(this, '{url_historia}')", self.codigo)
        self.assertNotIn(
            "copiarEnlacePrisma(this, '{url_compartir}')", self.codigo)
        # WhatsApp/X siguen a la vista previa (imagen social).
        self.assertIn("wa.me/?text={texto_compartir}%20{url_compartir}",
                      self.codigo)

    def test_resumen_medios_y_titulares_y_cobertura_unica(self):
        self.assertIn("resumen['num_titulares']", self.codigo)
        self.assertIn("Cobertura única", self.codigo)
        self.assertIn('"cobertura_unica"', self.codigo)
        self.assertIn("un voto por medio", self.codigo)

    def test_vigilante_fuera_de_navegacion_pero_se_genera(self):
        for bloque in re.findall(r'<nav class="nav">(.*?)</nav>',
                                 self.codigo, re.DOTALL):
            self.assertNotIn("vigilante", bloque.lower())
        self.assertNotIn('form action="vigilante.html"', self.codigo)
        # La página sigue generándose: enlace directo vivo.
        self.assertIn('open("vigilante.html"', self.codigo)
        ruta = os.path.join(os.path.dirname(__file__), "..", "explora.py")
        with open(ruta, encoding="utf-8") as f:
            explora = f.read()
        for bloque in re.findall(r'<nav class="nav">(.*?)</nav>',
                                 explora, re.DOTALL):
            self.assertNotIn("vigilante", bloque.lower())

    def test_filtro_medio_json_y_todos_restaura(self):
        # Portada y España: data-medios en JSON, parseo con fallback
        # y «todos» muestra todas las tarjetas.
        self.assertIn("json.dumps(medios_grupo", self.codigo)
        self.assertEqual(self.codigo.count("JSON.parse("), 2)
        self.assertEqual(
            self.codigo.count("medio === 'todos' ||"), 2)


class TestFiltroEspana(unittest.TestCase):
    def test_data_medios_json_con_medio_con_coma(self):
        noticias = [noticia("Medio, Con Coma", "España gana"),
                    noticia("Otro", "España gana también")]
        html = html_tarjetas_espana(noticias, [[0, 1]], {}, AHORA)
        m = re.search(r'data-medios="([^"]+)"', html)
        self.assertIsNotNone(m)
        import html as html_mod
        medios = json.loads(html_mod.unescape(m.group(1)))
        self.assertEqual(medios, ["Medio, Con Coma", "Otro"])
        # Simulación del filtro JS: elegir un medio deja su tarjeta;
        # «todos» la restaura.
        self.assertIn("Medio, Con Coma", medios)
        self.assertNotIn("Inexistente", medios)


if __name__ == "__main__":
    unittest.main()
