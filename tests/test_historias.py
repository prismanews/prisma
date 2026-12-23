import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from historias import (
    actualizar_historico, cargar_historico, clave_historia,
    etiqueta_noticias_mas, etiqueta_tiempo, guardar_historico,
    preparar_tarjeta, tiempo_relativo,
)

AHORA = 1_800_000_000


def noticia(medio, titulo, fecha, link=None, conocida=True):
    return {"medio": medio, "titulo": titulo, "fecha": fecha,
            "link": link or f"https://ejemplo.es/{titulo[:10]}",
            "fecha_conocida": conocida}


class TestTiempoRelativo(unittest.TestCase):
    def test_minutos(self):
        self.assertEqual(tiempo_relativo(AHORA - 35 * 60, AHORA),
                         "hace 35 minutos")

    def test_horas_ayer_dias(self):
        self.assertEqual(tiempo_relativo(AHORA - 2 * 3600, AHORA),
                         "hace 2 horas")
        self.assertEqual(tiempo_relativo(AHORA - 26 * 3600, AHORA), "ayer")
        self.assertEqual(tiempo_relativo(AHORA - 3 * 86400, AHORA),
                         "hace 3 días")

    def test_sin_fecha_conocida_no_inventa_hora(self):
        n = noticia("El País", "Titular", AHORA, conocida=False)
        self.assertEqual(etiqueta_tiempo(n, AHORA), "")

    def test_etiqueta_con_hora_y_relativo(self):
        n = noticia("El País", "Titular", AHORA - 35 * 60)
        self.assertIn("hace 35 minutos", etiqueta_tiempo(n, AHORA))


class TestPrepararTarjeta(unittest.TestCase):
    def test_orden_cronologico(self):
        noticias = [
            noticia("El Mundo", "B titular distinto", AHORA - 3600),
            noticia("El País", "A titular distinto", AHORA - 7200),
        ]
        tarjeta = preparar_tarjeta([0, 1], noticias)
        self.assertEqual([t["noticia"]["medio"] for t in tarjeta],
                         ["El País", "El Mundo"])

    def test_mismo_medio_casi_identico_se_deduplica(self):
        noticias = [
            noticia("The Objective", "Colau critica el nombramiento de Álvarez de Toledo", AHORA - 7200, "https://a.es/1"),
            noticia("The Objective", "Colau critica el nombramiento de Álvarez de Toledo por el PP", AHORA - 3600, "https://a.es/2"),
            noticia("El País", "Álvarez de Toledo presidirá el Congreso", AHORA - 5400, "https://b.es/1"),
        ]
        tarjeta = preparar_tarjeta([0, 1, 2], noticias)
        medios = [t["noticia"]["medio"] for t in tarjeta]
        self.assertEqual(medios.count("The Objective"), 1)
        self.assertEqual(len(tarjeta), 2)

    def test_mismo_medio_distinto_se_conserva_marcado(self):
        noticias = [
            noticia("The Objective", "Colau critica el nombramiento", AHORA - 7200, "https://a.es/1"),
            noticia("The Objective", "El PSOE se rebela contra Álvarez de Toledo", AHORA - 3600, "https://a.es/2"),
        ]
        tarjeta = preparar_tarjeta([0, 1], noticias)
        self.assertEqual(len(tarjeta), 2)
        self.assertFalse(tarjeta[0]["segunda_aportacion"])
        self.assertTrue(tarjeta[1]["segunda_aportacion"])


class TestOrdenEstricto(unittest.TestCase):
    def test_estacion_espacial_ayer_antes_que_hoy(self):
        # Caso de producción 23/12: Microsiervos ayer, su segunda
        # aportación hoy por la mañana y Xataka hoy por la tarde.
        # La línea de tiempo debe leerse estrictamente cronológica
        # y la etiqueta debe decir «ayer» delante de la hora.
        noticias = [
            noticia("Xataka", "Astronautas esperan Nochebuena tranquila",
                    AHORA - 3 * 3600, "https://x.es/1"),
            noticia("Microsiervos", "La NASA programa dos paseos espaciales",
                    AHORA - 10 * 3600, "https://m.es/2"),
            noticia("Microsiervos", "Falla uno de los circuitos de refrigeración",
                    AHORA - 30 * 3600, "https://m.es/1"),
        ]
        tarjeta = preparar_tarjeta([0, 1, 2], noticias)
        fechas = [t["noticia"]["fecha"] for t in tarjeta]
        self.assertEqual(fechas, sorted(fechas))
        self.assertEqual([t["noticia"]["link"] for t in tarjeta],
                         ["https://m.es/1", "https://m.es/2", "https://x.es/1"])
        self.assertFalse(tarjeta[0]["segunda_aportacion"])
        self.assertTrue(tarjeta[1]["segunda_aportacion"])
        self.assertTrue(
            etiqueta_tiempo(noticias[2], AHORA).startswith("ayer · "))

    def test_fecha_cero_o_ausente_va_al_final(self):
        noticias = [
            noticia("Sin Fecha", "Titular sin fecha real", 0, "https://s.es/1"),
            noticia("El País", "Titular con fecha", AHORA - 3600,
                    "https://b.es/1"),
            noticia("Sin Fecha Dos", "Otro titular sin fecha", None,
                    "https://s.es/2"),
        ]
        tarjeta = preparar_tarjeta([0, 1, 2], noticias)
        self.assertEqual([t["noticia"]["medio"] for t in tarjeta],
                         ["El País", "Sin Fecha", "Sin Fecha Dos"])

    def test_empate_conserva_orden_original(self):
        noticias = [
            noticia("A", "Titular primero en el feed", AHORA, "https://a.es/1"),
            noticia("B", "Titular segundo en el feed", AHORA, "https://b.es/1"),
        ]
        tarjeta = preparar_tarjeta([1, 0], noticias)
        self.assertEqual([t["noticia"]["medio"] for t in tarjeta],
                         ["B", "A"])


class TestHistorico(unittest.TestCase):
    def test_clave_estable_con_titulares_nuevos(self):
        a = clave_historia(["Álvarez de Toledo presidirá el Congreso",
                            "El Congreso elige a Álvarez de Toledo"])
        b = clave_historia(["Álvarez de Toledo cesa al letrado del Congreso",
                            "El Congreso debate con Álvarez de Toledo"])
        self.assertEqual(a, b)

    def test_actualizar_fusiona_y_deduplica_por_enlace(self):
        historico = {"version": 1, "historias": {}}
        actual = [{"clave": "abc", "titulo": "Tema", "titulares": [
            {"medio": "El País", "titulo": "Uno", "link": "https://a.es/1", "fecha": AHORA - 7200},
        ]}]
        historico = actualizar_historico(historico, actual, AHORA - 3600)
        actual[0]["titulares"].append(
            {"medio": "El Mundo", "titulo": "Dos", "link": "https://b.es/1", "fecha": AHORA - 1800})
        historico = actualizar_historico(historico, actual, AHORA)
        titulares = historico["historias"]["abc"]["titulares"]
        self.assertEqual(len(titulares), 2)
        self.assertEqual(titulares[0]["medio"], "El País")

    def test_cargar_ausente_o_corrupto_no_rompe(self):
        self.assertEqual(cargar_historico("/tmp/no-existe-prisma.json")["historias"], {})
        ruta = "/tmp/historico-corrupto.json"
        with open(ruta, "w") as f:
            f.write("{roto")
        self.assertEqual(cargar_historico(ruta)["historias"], {})

    def test_guardar_y_cargar(self):
        ruta = "/tmp/historico-prisma-test.json"
        guardar_historico(ruta, {"version": 1, "historias": {"x": {}}})
        self.assertIn("x", cargar_historico(ruta)["historias"])


if __name__ == "__main__":
    unittest.main()


class TestEtiquetaNoticiasMas(unittest.TestCase):
    def test_singular_y_plural(self):
        self.assertEqual(etiqueta_noticias_mas(1), "+ 1 noticia más")
        self.assertEqual(etiqueta_noticias_mas(2), "+ 2 noticias más")
        self.assertEqual(etiqueta_noticias_mas(5), "+ 5 noticias más")
