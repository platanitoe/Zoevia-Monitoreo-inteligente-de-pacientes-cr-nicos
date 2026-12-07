"""Pruebas del motor experto (no requieren base de datos).
Ejecutar:  python -m unittest web.tests_experto -v
"""
import itertools
import time
import unittest

import numpy as np

from web.experto import anomalias, decision, difuso


class PruebasDifuso(unittest.TestCase):
    def test_paciente_estable_riesgo_bajo(self):
        p, et, _ = difuso.riesgo_clinico(72, 98, 118)
        self.assertEqual(et, "bajo")
        self.assertLess(p, 35)

    def test_oxigeno_bajo_riesgo_alto(self):
        p, et, _ = difuso.riesgo_clinico(88, 89, 120)
        self.assertEqual(et, "alto")

    def test_taquicardia_hipertension_riesgo_alto(self):
        p, et, _ = difuso.riesgo_clinico(125, 95, 155)
        self.assertEqual(et, "alto")

    def test_riesgo_monotono_con_spo2(self):
        a = difuso.riesgo_clinico(75, 98, 120)[0]
        b = difuso.riesgo_clinico(75, 92, 120)[0]
        c = difuso.riesgo_clinico(75, 86, 120)[0]
        self.assertLess(a, b)
        self.assertLess(b, c)

    def test_clasificacion_frecuencia_segun_referencia(self):
        c = difuso.clasificar_frecuencia
        self.assertEqual(c(59), "bradicardia")
        self.assertEqual(c(60), "normocardia")
        self.assertEqual(c(100), "normocardia")
        self.assertEqual(c(101), "taquicardia")

    def test_conjuntos_fc_se_cruzan_en_60_y_100(self):
        m60 = difuso._fc.fuzzificar(60)
        m100 = difuso._fc.fuzzificar(100)
        self.assertAlmostEqual(m60["baja"], 0.5, places=2)
        self.assertAlmostEqual(m60["normal"], 0.5, places=2)
        self.assertAlmostEqual(m100["normal"], 0.5, places=2)
        self.assertAlmostEqual(m100["alta"], 0.5, places=2)
        self.assertEqual(difuso._fc.fuzzificar(80)["normal"], 1.0)

    def test_empeorar_signos_nunca_baja_el_riesgo(self):
        solo_oxigeno = difuso.riesgo_clinico(75, 86, 120)[0]
        oxigeno_y_mas = difuso.riesgo_clinico(135, 86, 175)[0]
        self.assertGreaterEqual(oxigeno_y_mas, solo_oxigeno - 1e-6)
        self.assertGreaterEqual(oxigeno_y_mas, 80)   # cuadro crítico

    def test_cobertura_riesgo(self):
        """Toda combinación de entradas debe activar al menos una regla."""
        for fc, s, p in itertools.product(range(40, 181, 3), range(80, 101), range(70, 201, 5)):
            _, reglas = difuso.SISTEMA_RIESGO.evaluar(fc=fc, spo2=s, pas=p)
            self.assertTrue(reglas, f"sin regla para fc={fc} spo2={s} pas={p}")

    def test_cobertura_recuperacion(self):
        for d, f, s in itertools.product(range(0, 11), range(0, 11), range(0, 13)):
            _, reglas = difuso.SISTEMA_RECUPERACION.evaluar(dolor=d, fatiga=f, sueno=s)
            self.assertTrue(reglas, f"sin regla para dolor={d} fatiga={f} sueno={s}")

    def test_cobertura_adherencia(self):
        for r, d in itertools.product(range(0, 101, 2), range(0, 15)):
            _, reglas = difuso.SISTEMA_ADHERENCIA.evaluar(registros=r, dias=d)
            self.assertTrue(reglas, f"sin regla para registros={r} dias={d}")

    def test_recuperacion(self):
        buena = difuso.recuperacion_muscular(1, 1, 8)[1]
        mala = difuso.recuperacion_muscular(9, 8, 4)[1]
        self.assertEqual(buena, "buena")
        self.assertEqual(mala, "baja")

    def test_adherencia(self):
        self.assertEqual(difuso.riesgo_adherencia(95, 0)[1], "bajo")
        self.assertEqual(difuso.riesgo_adherencia(10, 12)[1], "alto")

    def test_valores_fuera_de_rango_no_fallan(self):
        p, _, _ = difuso.riesgo_clinico(300, 50, 400)
        self.assertTrue(0 <= p <= 100)


class PruebasDecision(unittest.TestCase):
    def test_niveles(self):
        self.assertEqual(decision.decidir_nivel(20, False), "ninguna")
        self.assertEqual(decision.decidir_nivel(50, False), "ninguna")
        self.assertEqual(decision.decidir_nivel(20, True), "amarilla")
        self.assertEqual(decision.decidir_nivel(70, False), "amarilla")
        self.assertEqual(decision.decidir_nivel(70, True), "roja")
        self.assertEqual(decision.decidir_nivel(85, False), "roja")

    def test_severidad(self):
        self.assertEqual(decision.severidad(20), "leve")
        self.assertEqual(decision.severidad(60), "moderada")
        self.assertEqual(decision.severidad(90), "grave")


class PruebasAnomalias(unittest.TestCase):
    def test_modelo_base_normal_y_anomala(self):
        normal = anomalias.detectar([], (75, 97, 120))
        self.assertFalse(normal.es_anomalia)
        self.assertEqual(normal.modelo, "base")
        mala = anomalias.detectar([], (135, 88, 175))
        self.assertTrue(mala.es_anomalia)

    def test_senal_afectada(self):
        r = anomalias.detectar([], (75, 85, 120))
        self.assertEqual(r.senal, "spo2")

    def test_modelo_personalizado(self):
        rng = np.random.default_rng(1)
        hist = np.column_stack([rng.normal(90, 3, 60), rng.normal(95, 0.7, 60), rng.normal(135, 4, 60)])
        # 90 bpm es "normal" para este paciente pero atípico para la población base
        r = anomalias.detectar(hist, (90, 95, 135))
        self.assertEqual(r.modelo, "personalizado")
        self.assertFalse(r.es_anomalia)
        r2 = anomalias.detectar(hist, (130, 88, 170))
        self.assertTrue(r2.es_anomalia)

    def test_tiempo_menor_a_5_segundos(self):
        """RNF4: procesar una lectura en menos de 5 s (incluye entrenar el modelo personal)."""
        rng = np.random.default_rng(2)
        hist = np.column_stack([rng.normal(75, 8, 500), rng.normal(97, 1, 500), rng.normal(120, 9, 500)])
        t0 = time.perf_counter()
        difuso.riesgo_clinico(75, 97, 120)
        anomalias.detectar(hist, (75, 97, 120))
        self.assertLess(time.perf_counter() - t0, 5.0)


if __name__ == "__main__":
    unittest.main()


class ClasificadoresTests(unittest.TestCase):
    def test_spo2(self):
        self.assertEqual(difuso.clasificar_spo2(88), 'baja')
        self.assertEqual(difuso.clasificar_spo2(93), 'límite')
        self.assertEqual(difuso.clasificar_spo2(98), 'normal')

    def test_pas(self):
        self.assertEqual(difuso.clasificar_pas(85), 'baja')
        self.assertEqual(difuso.clasificar_pas(120), 'normal')
        self.assertEqual(difuso.clasificar_pas(150), 'elevada')
