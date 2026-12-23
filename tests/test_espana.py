"""Pruebas de «España en el mundo» (espana.py), sin modelo ni red.

Incluye como regresión los intrusos observados en producción el
23/12/2026: Financial Times sobre un diplomático británico, Middle
East Eye sobre Siria/Argentina y Die Welt sobre un ministerio alemán
colaban en la lista porque el filtro aceptaba coincidencias débiles
(«congreso», «Ministerpräsident», una mención de pasada en el resumen).
"""

import unittest
from datetime import datetime, timezone

from espana import (agrupar_historias, detectar_idioma,
                    es_relevante_espana, etiqueta_idioma_pais,
                    html_tarjetas_espana, resumen_cabecera)

INFO = {
    "BBC World": {"idioma": "en", "pais": "Reino Unido"},
    "Die Welt": {"idioma": "de", "pais": "Alemania"},
    "Le Monde": {"idioma": "fr", "pais": "Francia"},
    "Reuters": {"idioma": "en"},  # sin país: no se inventa
}

AHORA = datetime(2026, 12, 23, 20, 0, tzinfo=timezone.utc).timestamp()


def noticia(medio, titulo, hora_utc=18, link=None):
    fecha = datetime(2026, 12, 23, hora_utc, 0,
                     tzinfo=timezone.utc).timestamp()
    return {"medio": medio, "titulo": titulo,
            "link": link or f"https://example.com/{medio}/{hora_utc}",
            "fecha": fecha, "fecha_conocida": True, "resumen": ""}


class TestRelevancia(unittest.TestCase):
    def test_intruso_diplomatico_britanico(self):
        # Mención de pasada a España solo en el resumen: fuera.
        self.assertFalse(es_relevante_espana(
            "British diplomat appointed as ambassador to Washington",
            "He previously served in Spain and France before returning "
            "to London."))

    def test_intruso_siria_argentina(self):
        # «Congreso» a secas también existe en Argentina: fuera.
        self.assertFalse(es_relevante_espana(
            "Siria y Argentina refuerzan sus lazos comerciales",
            "El Congreso argentino debatirá el acuerdo la próxima "
            "semana en Buenos Aires."))

    def test_intruso_ministerio_aleman(self):
        # «Ministerpräsident» es un cargo alemán, no español: fuera.
        self.assertFalse(es_relevante_espana(
            "Ministerpräsident kündigt neues Ministerium in Berlin an",
            "Die Bundesregierung in Berlin plant eine Reform der "
            "Verwaltung."))

    def test_valencia_venezuela_no_cuela(self):
        self.assertFalse(es_relevante_espana(
            "Valencia celebra su feria anual en Venezuela",
            "Miles de personas acudieron al centro de la ciudad."))

    def test_entidad_en_titular_en_varios_idiomas(self):
        for titulo in [
                "Spain announces new housing plan for Madrid",
                "Espagne : le gouvernement présente son budget",
                "Spanien meldet Rekord beim Tourismus",
                "Spagna, Sánchez presenta il piano casa",
                "Espanha regista crescimento do turismo",
                "Catalonia votes on new statute",
                "Álvarez de Toledo promete reformar el Congreso",
                "El Real Madrid gana en el Bernabéu"]:
            self.assertTrue(es_relevante_espana(titulo), titulo)

    def test_resumen_con_doble_senal_entra(self):
        self.assertTrue(es_relevante_espana(
            "Eurovision announces host city for next year",
            "The contest will be held in Madrid, Spain, after the "
            "Spanish entry won last edition."))

    def test_resumen_fuerte_y_contexto_debil_en_titular(self):
        self.assertTrue(es_relevante_espana(
            "Congreso aprueba la reforma electoral",
            "La votación en Madrid salió adelante con apoyo del PSOE."))

    def test_intruso_cristiano_ronaldo_arabia(self):
        # Observado en producción el 23/12/2026 (Al Jazeera English):
        # sin entidad en el titular, España solo como fondo biográfico
        # en el resumen («ex del Real Madrid, jugó en España»). Fuera.
        self.assertFalse(es_relevante_espana(
            "Cristiano Ronaldo goal helps Al-Nassr beat Al-Ahli to "
            "win Saudi Super Cup",
            "Cristiano Ronaldo scored as Al-Nassr beat Al-Ahli in "
            "the Saudi Super Cup final. The former Real Madrid "
            "forward, who played in Spain for nine years, lifted "
            "the trophy in Riyadh."))

    def test_entradilla_espanola_sigue_entrando(self):
        # Si la historia es española, la entradilla lo dice: dentro.
        self.assertTrue(es_relevante_espana(
            "Eurovision announces host city for next year",
            "The contest will be held in Madrid, Spain, after the "
            "Spanish entry won last edition."))

    def test_sin_mencion_no_entra(self):
        self.assertFalse(es_relevante_espana(
            "France raises interest rates", "Paris announced the move."))


class TestIdioma(unittest.TestCase):
    def test_alfabetos(self):
        self.assertEqual(detectar_idioma("إسبانيا تعلن خطة جديدة"), "ar")
        self.assertEqual(detectar_idioma("Испания объявила план"), "ru")
        self.assertEqual(detectar_idioma("スペインが新計画を発表"), "ja")
        self.assertEqual(detectar_idioma("스페인이 새 계획을 발표"), "ko")
        self.assertEqual(detectar_idioma("西班牙宣布新计划"), "zh")

    def test_palabras_vacias(self):
        self.assertEqual(detectar_idioma(
            "Spain and the government of Madrid"), "en")
        self.assertEqual(detectar_idioma(
            "Spanien und die Regierung in Madrid"), "de")
        self.assertEqual(detectar_idioma(
            "La España de hoy en el Congreso"), "es")

    def test_sin_senal_usa_idioma_del_feed(self):
        self.assertEqual(detectar_idioma("Madrid", "fr"), "fr")
        self.assertIsNone(detectar_idioma("Madrid"))

    def test_etiqueta_solo_lo_que_consta(self):
        self.assertEqual(
            etiqueta_idioma_pais(
                noticia("BBC World", "Spain and the plan for Madrid"),
                INFO),
            "Reino Unido · en inglés")
        # Reuters sin país en feeds.py: solo idioma, nada inventado.
        self.assertEqual(
            etiqueta_idioma_pais(
                noticia("Reuters", "Spain and the plan for Madrid"),
                INFO),
            "en inglés")
        self.assertEqual(
            etiqueta_idioma_pais(noticia("Desconocido", "Madrid"), INFO),
            "")


class TestAgrupacion(unittest.TestCase):
    def test_misma_historia_se_agrupa_y_suelta_queda(self):
        noticias = [
            noticia("BBC World", "Spain wins Eurovision song contest", 18),
            noticia("Le Monde", "Espagne remporte Eurovision", 19),
            noticia("Die Welt", "Spanien meldet Tourismusrekord", 17),
        ]
        # Vectores sintéticos: Eurovisión juntos, turismo lejos.
        embeddings = [[1.0, 0.0], [0.95, 0.05], [0.0, 1.0]]
        grupos = agrupar_historias(embeddings, noticias)
        self.assertEqual(len(grupos), 2)
        self.assertEqual(sorted(grupos[0]), [0, 1])  # más medios primero
        self.assertEqual(grupos[1], [2])             # suelta, 1 medio

    def test_sin_entidad_compartida_no_se_agrupa(self):
        noticias = [
            noticia("BBC World", "Spain wins Eurovision song contest", 18),
            noticia("Le Monde", "Espagne: la météo de demain", 19),
        ]
        embeddings = [[1.0, 0.0], [0.99, 0.01]]  # cercanía sin historia
        grupos = agrupar_historias(embeddings, noticias)
        self.assertEqual(len(grupos), 2)

    def test_sin_noticias(self):
        self.assertEqual(agrupar_historias([], []), [])


class TestTarjetasYCabecera(unittest.TestCase):
    def setUp(self):
        self.noticias = [
            noticia("Le Monde", "Espagne remporte Eurovision", 19),
            noticia("BBC World", "Spain wins Eurovision song contest", 18),
            noticia("BBC World", "Spain wins Eurovision song contest",
                    18, link="https://example.com/repetida"),
            noticia("Die Welt", "Spanien und die Regierung in Berlin", 17),
        ]
        self.grupos = [[0, 1, 2], [3]]

    def test_cabecera_honesta(self):
        self.assertEqual(
            resumen_cabecera(self.noticias, self.grupos, INFO),
            "2 historias · 3 medios · 3 países")
        self.assertEqual(
            resumen_cabecera(self.noticias[:1], [[0]], INFO),
            "1 historia · 1 medio · 1 país")

    def test_tarjeta_medios_unicos_hora_e_idioma(self):
        html_tarjetas = html_tarjetas_espana(
            self.noticias, self.grupos, INFO, AHORA)
        # BBC repetido con el mismo titular: una sola fila en tarjeta
        # (el titular semilla también encabeza la tarjeta como h2).
        self.assertEqual(
            html_tarjetas.count("<strong>BBC World:</strong>"), 1)
        self.assertIn("2 medios", html_tarjetas)
        self.assertIn("1 medio", html_tarjetas)
        # Hora Europe/Madrid (UTC+1 en diciembre) y orden cronológico.
        self.assertIn("19:00", html_tarjetas)  # BBC 18 UTC
        self.assertIn("20:00", html_tarjetas)  # Le Monde 19 UTC
        self.assertLess(html_tarjetas.index("BBC World"),
                        html_tarjetas.index("Le Monde"))
        self.assertIn("Reino Unido · en inglés", html_tarjetas)
        self.assertIn("Francia · en francés", html_tarjetas)
        self.assertIn("Alemania · en alemán", html_tarjetas)

    def test_compartir_por_tarjeta(self):
        html_tarjetas = html_tarjetas_espana(
            self.noticias, self.grupos, INFO, AHORA)
        self.assertIn('id="historia-1"', html_tarjetas)
        self.assertIn("espana.html#historia-1", html_tarjetas)
        self.assertIn("copiar enlace", html_tarjetas)
        self.assertIn("copiarEnlacePrisma", html_tarjetas)
        self.assertIn("wa.me", html_tarjetas)

    def test_singular_cuenta_y_una_noticia_mas(self):
        html_tarjetas = html_tarjetas_espana(
            self.noticias, self.grupos, INFO, AHORA)
        self.assertIn("1 medio</strong> cuenta esta historia",
                      html_tarjetas)
        self.assertIn("2 medios</strong> cuentan esta historia",
                      html_tarjetas)
        self.assertNotIn("1 medio</strong> cuentan", html_tarjetas)
        # Tarjeta con 4 titulares distintos: resto = 1.
        noticias = [
            noticia("BBC World", "Spain wins Eurovision final", 15),
            noticia("Le Monde", "Espagne remporte Eurovision", 16),
            noticia("Die Welt", "Spanien gewinnt Eurovision", 17),
            noticia("Reuters", "Spain celebrates Eurovision win", 18),
        ]
        html_tarjetas = html_tarjetas_espana(
            noticias, [[0, 1, 2, 3]], INFO, AHORA)
        self.assertIn("+ 1 noticia más", html_tarjetas)
        self.assertNotIn("+ 1 noticias más", html_tarjetas)

    def test_escape_html(self):
        noticias = [noticia("BBC World",
                            "Spain <script>alert(1)</script> plan", 18)]
        html_tarjetas = html_tarjetas_espana(noticias, [[0]], INFO, AHORA)
        self.assertNotIn("<script>alert", html_tarjetas)
        self.assertIn("&lt;script&gt;", html_tarjetas)

    def test_sin_historias(self):
        self.assertIn("No hay noticias",
                      html_tarjetas_espana([], [], INFO, AHORA))


if __name__ == "__main__":
    unittest.main()
