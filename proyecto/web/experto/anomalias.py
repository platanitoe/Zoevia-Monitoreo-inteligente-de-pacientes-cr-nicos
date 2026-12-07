"""
Detección de anomalías en signos vitales con Isolation Forest (scikit-learn).

Estrategia:
  * Si el paciente tiene al menos MIN_HISTORIAL lecturas, se entrena un modelo
    PERSONALIZADO con su propio historial (su "normal").
  * Si no, se usa un modelo BASE entrenado con una población sintética de
    adultos estables. Los datos sintéticos son solo un punto de partida:
    sustitúyelos por datos reales (p. ej. PhysioNet / MIMIC) cuando los tengas.
"""
from dataclasses import dataclass

import numpy as np
from sklearn.ensemble import IsolationForest

CARACTERISTICAS = ("fc", "spo2", "pas")
NOMBRES = {"fc": "frecuencia cardiaca", "spo2": "saturación de oxígeno", "pas": "presión sistólica"}
# Proporción esperada de lecturas atípicas. 0.005 ≈ 0.4 % de falsas alarmas medidas en simulación
# (con 0.02 serían ~1 alerta falsa al día para una lectura cada 30 min).
CONTAMINACION = 0.005
MIN_HISTORIAL = 30
MAX_HISTORIAL = 500


@dataclass
class ResultadoML:
    es_anomalia: bool
    puntaje: float          # decision_function: negativo = anómalo
    senal: str              # característica más desviada
    modelo: str             # 'personalizado' o 'base'


_cache_base = {}


def _poblacion_base(n=500, semilla=42):
    rng = np.random.default_rng(semilla)
    fc = rng.normal(75, 8, n)
    spo2 = np.clip(rng.normal(97, 1.0, n), 90, 100)
    pas = rng.normal(120, 9, n)
    return np.column_stack([fc, spo2, pas])


def _modelo(X, contaminacion):
    modelo = IsolationForest(n_estimators=100, contamination=contaminacion, random_state=0)
    modelo.fit(X)
    return modelo


def _modelo_base():
    if "m" not in _cache_base:
        X = _poblacion_base()
        _cache_base["m"] = (_modelo(X, CONTAMINACION), X.mean(axis=0), X.std(axis=0) + 1e-6)
    return _cache_base["m"]


def detectar(historial, nueva):
    """
    historial: lista/array de filas (fc, spo2, pas) ANTERIORES a la lectura nueva.
    nueva: (fc, spo2, pas)
    """
    x = np.asarray(nueva, dtype=float).reshape(1, -1)
    hist = np.asarray(historial, dtype=float).reshape(-1, 3) if len(historial) else np.empty((0, 3))
    hist = hist[:MAX_HISTORIAL]

    if len(hist) >= MIN_HISTORIAL:
        modelo = _modelo(hist, CONTAMINACION)
        media, desv = hist.mean(axis=0), hist.std(axis=0)
        # evita que una desviación casi nula vuelva hipersensible al modelo personal
        desv = np.maximum(desv, np.array([2.0, 0.5, 3.0]))
        tipo = "personalizado"
    else:
        modelo, media, desv = _modelo_base()
        tipo = "base"

    puntaje = float(modelo.decision_function(x)[0])
    es_anomalia = bool(modelo.predict(x)[0] == -1)
    z = np.abs((x[0] - media) / desv)
    senal = CARACTERISTICAS[int(np.argmax(z))]
    return ResultadoML(es_anomalia, puntaje, senal, tipo)
