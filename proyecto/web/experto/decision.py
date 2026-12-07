"""
Reglas de decisión que combinan el sistema difuso con el detector de anomalías
y generan los textos de recomendación. Sin dependencias de Django.
"""
from .difuso import UMBRAL_ALTO, UMBRAL_MEDIO

UMBRAL_CRITICO = 80.0

AVISO = "Esta recomendación es orientativa y no sustituye la valoración de tu médico."


def decidir_nivel(riesgo, es_anomalia_ml):
    """
    -> 'roja' | 'amarilla' | 'ninguna'
      * riesgo crítico (>= 80)                      -> roja
      * riesgo alto Y anomalía detectada por ML     -> roja
      * riesgo alto O anomalía detectada por ML     -> amarilla
      * en otro caso                                -> ninguna
    """
    if riesgo >= UMBRAL_CRITICO:
        return "roja"
    if riesgo >= UMBRAL_ALTO and es_anomalia_ml:
        return "roja"
    if riesgo >= UMBRAL_ALTO or es_anomalia_ml:
        return "amarilla"
    return "ninguna"


def severidad(riesgo):
    if riesgo >= UMBRAL_CRITICO:
        return "grave"
    if riesgo >= UMBRAL_MEDIO + 15:     # 50
        return "moderada"
    return "leve"


def recomendaciones_alerta(nivel, senal):
    """Lista de textos según el nivel de alerta y la señal más desviada."""
    nombre = {
        "fc": "frecuencia cardiaca", "spo2": "saturación de oxígeno", "pas": "presión arterial"
    }.get(senal, "signos vitales")
    if nivel == "roja":
        return [
            f"Se detectó una alteración importante en tu {nombre}. Suspende la actividad física y "
            "descansa sentado. Si tienes síntomas (dolor en el pecho, falta de aire, mareo intenso) "
            "llama de inmediato a emergencias o a tu médico. " + AVISO
        ]
    if nivel == "amarilla":
        return [
            f"Tu {nombre} se salió de tu patrón habitual. Descansa unos minutos y vuelve a medir. "
            "Si se repite, avisa a tu médico. " + AVISO
        ]
    return []


def recomendaciones_recuperacion(etiqueta):
    if etiqueta == "baja":
        return ["Tu recuperación muscular es baja: prioriza el descanso, hidrátate y evita "
                "ejercicio intenso hoy. Si el dolor persiste, coméntalo con tu médico. " + AVISO]
    if etiqueta == "moderada":
        return ["Tu recuperación muscular es moderada: realiza actividad ligera y vigila cómo "
                "te sientes. " + AVISO]
    return []


def recomendaciones_adherencia(etiqueta):
    if etiqueta == "alto":
        return ["Hace tiempo que no registras tus datos ni sincronizas tu dispositivo. Mantener "
                "el seguimiento ayuda a detectar problemas a tiempo."]
    return []
