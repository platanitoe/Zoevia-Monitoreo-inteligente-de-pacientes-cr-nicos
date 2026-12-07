"""
Servicio que une el motor experto con la base de datos:
recibe una lectura, calcula el riesgo difuso, detecta anomalías con ML,
decide el nivel de alerta y notifica.
"""
import time
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail

from django.utils import timezone

from .experto import anomalias, decision, difuso
from .models import Alerta, Anomalia, Lectura, Recomendacion

VENTANA_DUPLICADOS_MIN = 10


def procesar_lectura(lectura):
    """Procesa una Lectura ya guardada. Devuelve un dict con el resultado."""
    t0 = time.perf_counter()
    paciente = lectura.paciente

    riesgo, etiqueta, _ = difuso.riesgo_clinico(lectura.fc, lectura.spo2, lectura.pas)
    lectura.riesgo = riesgo
    lectura.save(update_fields=['riesgo'])

    historial = list(
        Lectura.objects.filter(paciente=paciente, fecha__lt=lectura.fecha)
        .order_by('-fecha').values_list('fc', 'spo2', 'pas')[:anomalias.MAX_HISTORIAL])
    ml = anomalias.detectar(historial, (lectura.fc, lectura.spo2, lectura.pas))

    nivel = decision.decidir_nivel(riesgo, ml.es_anomalia)
    alerta = None
    if nivel != 'ninguna' or ml.es_anomalia:
        anomalia = Anomalia.objects.create(
            lectura=lectura, paciente=paciente, fecha=lectura.fecha,
            severidad=decision.severidad(riesgo), puntaje_riesgo=riesgo,
            puntaje_ml=ml.puntaje, es_anomalia_ml=ml.es_anomalia,
            senal_afectada=ml.senal, modelo_ml=ml.modelo)
        if nivel != 'ninguna':
            alerta = _crear_alerta(paciente, anomalia, nivel, lectura, riesgo, ml)
            for texto in decision.recomendaciones_alerta(nivel, ml.senal):
                Recomendacion.objects.create(paciente=paciente, texto=texto, origen='alerta')

    return {
        'riesgo': round(riesgo, 1), 'etiqueta_riesgo': etiqueta,
        'anomalia_ml': ml.es_anomalia, 'nivel': nivel,
        'alerta_id': alerta.pk if alerta else None,
        'ms': round((time.perf_counter() - t0) * 1000),
    }


def _crear_alerta(paciente, anomalia, nivel, lectura, riesgo, ml):
    desde = timezone.now() - timedelta(minutes=VENTANA_DUPLICADOS_MIN)
    existente = Alerta.objects.filter(
        paciente=paciente, nivel=nivel, estado='pendiente', fecha__gte=desde).first()
    if existente:           # evita saturar de alertas iguales
        return existente

    senal = anomalias.NOMBRES.get(ml.senal, ml.senal)
    mensaje = (f'{paciente.nombre}: FC {lectura.fc} bpm ({difuso.clasificar_frecuencia(lectura.fc)}), SpO2 {lectura.spo2:g} %, '
               f'presión {lectura.pas} mmHg. Riesgo {riesgo:.0f}/100'
               f'{", anomalía detectada por ML" if ml.es_anomalia else ""}. '
               f'Señal más desviada: {senal}.')
    alerta = Alerta.objects.create(
        anomalia=anomalia, paciente=paciente, nivel=nivel, mensaje=mensaje, fecha=lectura.fecha)

    destinatarios = {paciente.usuario}
    if paciente.medico:
        destinatarios.add(paciente.medico)
    destinatarios.update(paciente.cuidadores.all())
    alerta.destinatarios.set(destinatarios)

    correos = [u.email for u in destinatarios if u.email]
    if correos:
        send_mail(f'[{settings.NOMBRE_PROYECTO}] Alerta {nivel.upper()}: {paciente.nombre}',
                  mensaje, settings.DEFAULT_FROM_EMAIL, correos, fail_silently=True)
    return alerta


def evaluar_recuperacion(registro):
    """RF2: calcula la recuperación difusa y genera recomendaciones."""
    puntaje, etiqueta, _ = difuso.recuperacion_muscular(
        registro.nivel_dolor, registro.nivel_fatiga, registro.horas_sueno)
    registro.recuperacion = puntaje
    registro.save(update_fields=['recuperacion'])
    for texto in decision.recomendaciones_recuperacion(etiqueta):
        Recomendacion.objects.create(paciente=registro.paciente, texto=texto, origen='recuperacion')
    return puntaje, etiqueta


def adherencia(paciente):
    """Riesgo de baja adherencia (sistema difuso): registros de los últimos 7 días
    y días desde la última lectura."""
    hoy = timezone.localdate()
    desde = hoy - timedelta(days=6)
    dias_con_registro = set(
        paciente.recuperaciones.filter(fecha__gte=desde).values_list('fecha', flat=True))
    dias_con_registro |= set(
        paciente.sintomas.filter(fecha__gte=desde).values_list('fecha', flat=True))
    pct = 100.0 * len(dias_con_registro) / 7

    ultima = paciente.lecturas.order_by('-fecha').values_list('fecha', flat=True).first()
    dias_sin = 14 if ultima is None else (timezone.now() - ultima).days
    puntaje, etiqueta, _ = difuso.riesgo_adherencia(pct, min(dias_sin, 14))
    return {'registros_pct': round(pct), 'dias_sin_sincronizar': dias_sin,
            'riesgo': round(puntaje), 'etiqueta': etiqueta}


def _estado(nivel, texto):
    return {'nivel': nivel, 'texto': texto}


def estado_fc(fc):
    c = difuso.clasificar_frecuencia(fc)
    return _estado('ok' if c == 'normocardia' else 'medio', c.capitalize())


def estado_spo2(v):
    c = difuso.clasificar_spo2(v)
    return _estado({'normal': 'ok', 'límite': 'medio', 'baja': 'alto'}[c],
                   {'normal': 'Normal', 'límite': 'En el límite', 'baja': 'Baja'}[c])


def estado_pas(v):
    c = difuso.clasificar_pas(v)
    return _estado({'normal': 'ok', 'elevada': 'medio', 'baja': 'medio'}[c],
                   {'normal': 'Normal', 'elevada': 'Elevada', 'baja': 'Baja'}[c])


def estado_riesgo(etiqueta, prefijo='Riesgo'):
    if etiqueta is None:
        return _estado('neutro', 'Sin datos')
    return _estado({'bajo': 'ok', 'medio': 'medio', 'alto': 'alto'}[etiqueta], f'{prefijo} {etiqueta}')


def estado_recuperacion(puntaje):
    if puntaje is None:
        return _estado('neutro', 'Sin datos')
    e = difuso.etiqueta_recuperacion(puntaje)
    return _estado({'buena': 'ok', 'moderada': 'medio', 'baja': 'alto'}[e], f'Recuperación {e}')


def resumen_paciente(paciente):
    ultima = paciente.lecturas.first()
    riesgo = ultima.riesgo if ultima and ultima.riesgo is not None else None
    return {
        'paciente': paciente,
        'ultima': ultima,
        'estado_fc': estado_fc(ultima.fc) if ultima else None,
        'estado_spo2': estado_spo2(ultima.spo2) if ultima else None,
        'estado_pas': estado_pas(ultima.pas) if ultima else None,
        'estado_riesgo': estado_riesgo(difuso.etiqueta_riesgo(riesgo) if riesgo is not None else None),
        'riesgo': round(riesgo) if riesgo is not None else None,
        'etiqueta': difuso.etiqueta_riesgo(riesgo) if riesgo is not None else None,
        'pendientes': paciente.alertas.filter(estado='pendiente').count(),
    }
