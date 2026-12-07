"""
Motor de lógica difusa tipo Mamdani, implementado solo con numpy
(no requiere scikit-fuzzy).

Sistemas incluidos:
  * riesgo clínico            (frecuencia cardiaca, SpO2, presión sistólica) -> riesgo 0-100
  * recuperación muscular     (dolor, fatiga, horas de sueño)                -> recuperación 0-100
  * riesgo de baja adherencia (% de registros, días sin sincronizar)         -> riesgo 0-100

IMPORTANTE: los rangos son ORIENTATIVOS y deben ser validados por personal
médico antes de usarse con pacientes reales.
"""
import numpy as np


# ---------------------------------------------------------------
# Funciones de pertenencia
# ---------------------------------------------------------------
def trapmf(x, a, b, c, d):
    """Trapezoidal. Si a == b es un hombro izquierdo; si c == d, un hombro derecho."""
    x = np.asarray(x, dtype=float)
    izq = np.where(b > a, (x - a) / (b - a + 1e-12), (x >= b).astype(float))
    der = np.where(d > c, (d - x) / (d - c + 1e-12), (x <= c).astype(float))
    return np.clip(np.minimum(izq, der), 0.0, 1.0)


def trimf(x, a, b, c):
    """Triangular (caso particular del trapecio)."""
    return trapmf(x, a, b, b, c)


# ---------------------------------------------------------------
# Variables y sistema
# ---------------------------------------------------------------
class VariableDifusa:
    def __init__(self, nombre, minimo, maximo, conjuntos):
        """conjuntos: {'etiqueta': (a, b, c, d)} (trapecio) o (a, b, c) (triángulo)."""
        self.nombre = nombre
        self.minimo = float(minimo)
        self.maximo = float(maximo)
        self.conjuntos = conjuntos

    def _mf(self, etiqueta, x):
        p = self.conjuntos[etiqueta]
        return trapmf(x, *p) if len(p) == 4 else trimf(x, *p)

    def fuzzificar(self, valor):
        v = min(max(float(valor), self.minimo), self.maximo)
        return {e: float(self._mf(e, v)) for e in self.conjuntos}

    def curva(self, etiqueta, universo):
        return self._mf(etiqueta, universo)


class SistemaMamdani:
    """
    reglas: lista de (descripcion, funcion(m) -> fuerza 0..1, etiqueta_salida)
    donde m es {variable: {etiqueta: grado}}.
    """

    def __init__(self, entradas, salida, reglas, puntos=501):
        self.entradas = entradas
        self.salida = salida
        self.reglas = reglas
        self.universo = np.linspace(salida.minimo, salida.maximo, puntos)
        self._curvas = {e: salida.curva(e, self.universo) for e in salida.conjuntos}

    def evaluar(self, **valores):
        """Devuelve (puntaje, reglas_activadas). Si ninguna regla se activa, devuelve el punto medio."""
        m = {n: v.fuzzificar(valores[n]) for n, v in self.entradas.items()}
        agregado = np.zeros_like(self.universo)
        activadas = []
        for descripcion, fuerza_fn, etiqueta in self.reglas:
            w = float(fuerza_fn(m))
            if w > 0:
                activadas.append((descripcion, round(w, 3)))
                agregado = np.maximum(agregado, np.minimum(w, self._curvas[etiqueta]))
        area = agregado.sum()
        if area <= 1e-9:
            return (self.salida.minimo + self.salida.maximo) / 2.0, activadas
        return float((self.universo * agregado).sum() / area), activadas


# ---------------------------------------------------------------
# 1) Riesgo clínico
# ---------------------------------------------------------------
# Frecuencia cardiaca en reposo (adultos): bradicardia < 60, normocardia 60-100, taquicardia > 100 lpm.
# Los conjuntos difusos se cruzan con grado 0.5 justo en 60 y en 100, de modo que el modelo
# respeta esos límites clínicos pero con transición gradual.
_fc = VariableDifusa("fc", 40, 180, {
    "baja": (40, 40, 55, 65),
    "normal": (55, 65, 95, 105),
    "alta": (95, 105, 180, 180),
})
_spo2 = VariableDifusa("spo2", 80, 100, {
    "baja": (80, 80, 90, 93),
    "limite": (91, 94, 96),
    "normal": (94, 97, 100, 100),
})
_pas = VariableDifusa("pas", 70, 200, {
    "baja": (70, 70, 90, 100),
    "normal": (95, 105, 125, 135),
    "alta": (130, 145, 200, 200),
})
_riesgo = VariableDifusa("riesgo", 0, 100, {
    "bajo": (0, 0, 20, 40),
    "medio": (30, 50, 70),
    "alto": (60, 80, 100, 100),
})

def _grave(m):
    """Fuerza máxima de las reglas de riesgo alto. Se usa para apagar las reglas de riesgo
    medio cuando ya hay un cuadro grave; así empeorar los signos nunca baja el riesgo."""
    return max(m["spo2"]["baja"],
               min(m["fc"]["alta"], m["pas"]["alta"]),
               min(m["fc"]["alta"], m["spo2"]["limite"]),
               min(m["fc"]["baja"], m["pas"]["baja"]))


_reglas_riesgo = [
    ("SpO2 baja -> riesgo alto", lambda m: m["spo2"]["baja"], "alto"),
    ("FC alta y presión alta -> riesgo alto", lambda m: min(m["fc"]["alta"], m["pas"]["alta"]), "alto"),
    ("FC alta y SpO2 límite -> riesgo alto", lambda m: min(m["fc"]["alta"], m["spo2"]["limite"]), "alto"),
    ("FC baja y presión baja -> riesgo alto", lambda m: min(m["fc"]["baja"], m["pas"]["baja"]), "alto"),
    ("Todo normal -> riesgo bajo",
     lambda m: min(m["spo2"]["normal"], m["fc"]["normal"], m["pas"]["normal"]), "bajo"),
    ("SpO2 límite y FC normal (sin cuadro grave) -> riesgo medio",
     lambda m: min(m["spo2"]["limite"], m["fc"]["normal"], 1 - _grave(m)), "medio"),
    ("FC alta o presión alta (sin cuadro grave) -> riesgo medio",
     lambda m: min(max(m["fc"]["alta"], m["pas"]["alta"]), 1 - _grave(m)), "medio"),
    ("FC baja o presión baja (sin cuadro grave) -> riesgo medio",
     lambda m: min(max(m["fc"]["baja"], m["pas"]["baja"]), 1 - _grave(m)), "medio"),
]

SISTEMA_RIESGO = SistemaMamdani({"fc": _fc, "spo2": _spo2, "pas": _pas}, _riesgo, _reglas_riesgo)

UMBRAL_MEDIO = 35.0
UMBRAL_ALTO = 65.0


def clasificar_frecuencia(fc):
    """Clasificación clínica clásica de la frecuencia cardiaca en reposo (adultos)."""
    if fc < 60:
        return "bradicardia"
    if fc <= 100:
        return "normocardia"
    return "taquicardia"


def clasificar_spo2(spo2):
    """Orientativo, coherente con los conjuntos difusos: >= 95 normal, 91-94 límite, <= 90 baja."""
    if spo2 <= 90:
        return "baja"
    if spo2 < 95:
        return "límite"
    return "normal"


def clasificar_pas(pas):
    """Presión sistólica (orientativo): < 90 baja, 90-129 normal, >= 130 elevada."""
    if pas < 90:
        return "baja"
    if pas < 130:
        return "normal"
    return "elevada"


def etiqueta_riesgo(puntaje):
    if puntaje < UMBRAL_MEDIO:
        return "bajo"
    if puntaje < UMBRAL_ALTO:
        return "medio"
    return "alto"


def riesgo_clinico(fc, spo2, pas):
    """-> (puntaje 0-100, etiqueta, reglas_activadas)"""
    puntaje, reglas = SISTEMA_RIESGO.evaluar(fc=fc, spo2=spo2, pas=pas)
    return puntaje, etiqueta_riesgo(puntaje), reglas


# ---------------------------------------------------------------
# 2) Recuperación muscular (RF2)
# ---------------------------------------------------------------
_dolor = VariableDifusa("dolor", 0, 10, {
    "bajo": (0, 0, 2, 4), "medio": (3, 5, 7), "alto": (6, 8, 10, 10)})
_fatiga = VariableDifusa("fatiga", 0, 10, {
    "bajo": (0, 0, 2, 4), "medio": (3, 5, 7), "alto": (6, 8, 10, 10)})
_sueno = VariableDifusa("sueno", 0, 12, {
    "poco": (0, 0, 4, 6), "adecuado": (5, 7, 9), "mucho": (8, 10, 12, 12)})
_recup = VariableDifusa("recuperacion", 0, 100, {
    "baja": (0, 0, 20, 40), "moderada": (30, 50, 70), "buena": (60, 80, 100, 100)})

_reglas_recup = [
    ("Dolor alto o fatiga alta -> recuperación baja", lambda m: max(m["dolor"]["alto"], m["fatiga"]["alto"]), "baja"),
    ("Poco sueño y dolor/fatiga medios -> recuperación baja",
     lambda m: min(m["sueno"]["poco"], max(m["dolor"]["medio"], m["fatiga"]["medio"])), "baja"),
    ("Dolor y fatiga medios -> recuperación moderada", lambda m: min(m["dolor"]["medio"], m["fatiga"]["medio"]), "moderada"),
    ("Dolor bajo y fatiga media -> recuperación moderada", lambda m: min(m["dolor"]["bajo"], m["fatiga"]["medio"]), "moderada"),
    ("Dolor medio y fatiga baja -> recuperación moderada", lambda m: min(m["dolor"]["medio"], m["fatiga"]["bajo"]), "moderada"),
    ("Poco sueño con dolor y fatiga bajos -> recuperación moderada",
     lambda m: min(m["sueno"]["poco"], m["dolor"]["bajo"], m["fatiga"]["bajo"]), "moderada"),
    ("Dolor y fatiga bajos con sueño adecuado -> recuperación buena",
     lambda m: min(m["dolor"]["bajo"], m["fatiga"]["bajo"], m["sueno"]["adecuado"]), "buena"),
    ("Dolor y fatiga bajos con mucho sueño -> recuperación buena",
     lambda m: min(m["dolor"]["bajo"], m["fatiga"]["bajo"], m["sueno"]["mucho"]), "buena"),
]

SISTEMA_RECUPERACION = SistemaMamdani(
    {"dolor": _dolor, "fatiga": _fatiga, "sueno": _sueno}, _recup, _reglas_recup)


def etiqueta_recuperacion(p):
    return "baja" if p < 40 else ("moderada" if p < 65 else "buena")


def recuperacion_muscular(dolor, fatiga, horas_sueno):
    puntaje, reglas = SISTEMA_RECUPERACION.evaluar(dolor=dolor, fatiga=fatiga, sueno=horas_sueno)
    return puntaje, etiqueta_recuperacion(puntaje), reglas


# ---------------------------------------------------------------
# 3) Riesgo de baja adherencia
# ---------------------------------------------------------------
_regs = VariableDifusa("registros", 0, 100, {
    "bajo": (0, 0, 30, 50), "medio": (40, 60, 80), "alto": (70, 85, 100, 100)})
_dias = VariableDifusa("dias", 0, 14, {
    "pocos": (0, 0, 1, 3), "algunos": (2, 4, 7), "muchos": (5, 8, 14, 14)})
_adh = VariableDifusa("adherencia", 0, 100, {
    "bajo": (0, 0, 20, 40), "medio": (30, 50, 70), "alto": (60, 80, 100, 100)})

_reglas_adh = [
    ("Muchos registros y sincronización reciente -> riesgo bajo",
     lambda m: min(m["registros"]["alto"], m["dias"]["pocos"]), "bajo"),
    ("Pocos registros o muchos días sin sincronizar -> riesgo alto",
     lambda m: max(m["registros"]["bajo"], m["dias"]["muchos"]), "alto"),
    ("Registros medios o algunos días sin sincronizar -> riesgo medio",
     lambda m: max(m["registros"]["medio"], m["dias"]["algunos"]), "medio"),
]

SISTEMA_ADHERENCIA = SistemaMamdani({"registros": _regs, "dias": _dias}, _adh, _reglas_adh)


def riesgo_adherencia(porcentaje_registros, dias_sin_sincronizar):
    puntaje, reglas = SISTEMA_ADHERENCIA.evaluar(
        registros=porcentaje_registros, dias=dias_sin_sincronizar)
    return puntaje, etiqueta_riesgo(puntaje), reglas
