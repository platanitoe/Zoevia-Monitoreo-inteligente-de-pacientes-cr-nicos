import csv
import json
import random
import time
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login as auth_login, logout as auth_logout, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import servicio
from .experto import difuso
from .forms import (DispositivoForm, DocumentoForm, EquipoForm, LecturaForm, PlanForm,
                    RecuperacionForm, RegistroPacienteForm, SintomasForm, UsuarioAdminForm)
from .models import (Alerta, AuditoriaAcceso, Dispositivo, Documento, IntentoLogin, Lectura,
                     Paciente, Perfil)
from .permisos import ip_cliente, pacientes_visibles, puede_ver, rol_de, rol_requerido


# ===============================================================
# Públicas, registro y autenticación (RF3)
# ===============================================================
def inicio(request):
    return render(request, 'index.html')


def registro(request):
    if request.user.is_authenticated:
        return redirect('panel')
    form = RegistroPacienteForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        d = form.cleaned_data
        with transaction.atomic():
            user = User.objects.create_user(
                username=d['usuario'], email=d['correo'], password=d['password1'],
                first_name=d['nombre'], last_name=d['apellidos'])
            Perfil.objects.create(usuario=user, rol='paciente')
            Paciente.objects.create(usuario=user, fecha_nacimiento=d['fecha_nacimiento'],
                                    enfermedad_cronica=d['enfermedad_cronica'])
        messages.success(request, 'Cuenta creada. Ya puedes iniciar sesión.')
        return redirect('login')
    return render(request, 'registro.html', {'form': form})


def _bloqueado(usuario, ip):
    """True si hay demasiados intentos fallidos recientes para ese usuario o esa IP."""
    ahora = timezone.now()
    desde = ahora - timedelta(minutes=settings.LOGIN_VENTANA_MINUTOS)
    ultimo_ok = (IntentoLogin.objects.filter(usuario=usuario, exitoso=True)
                 .order_by('-fecha').values_list('fecha', flat=True).first())
    if ultimo_ok and ultimo_ok > desde:
        desde = ultimo_ok
    filtro = Q(usuario=usuario)
    if ip:
        filtro |= Q(ip=ip)
    fallidos = IntentoLogin.objects.filter(filtro, exitoso=False, bloqueado=False, fecha__gt=desde).count()
    return fallidos >= settings.LOGIN_MAX_INTENTOS


def login(request):
    if request.user.is_authenticated:
        return redirect('panel')

    error = None
    if request.method == 'POST':
        usuario = (request.POST.get('usuario') or '').strip()[:150]
        password = request.POST.get('password') or ''
        ip = ip_cliente(request)

        # Permite iniciar con correo
        username = usuario
        if '@' in usuario:
            u = User.objects.filter(email__iexact=usuario).first()
            if u:
                username = u.username

        if _bloqueado(usuario, ip):
            IntentoLogin.objects.create(usuario=usuario, ip=ip, exitoso=False, bloqueado=True)
            error = (f'Demasiados intentos fallidos. Espera {settings.LOGIN_VENTANA_MINUTOS} '
                     'minutos o contacta al administrador.')
        else:
            user = authenticate(request, username=username, password=password)
            if user is not None:
                IntentoLogin.objects.create(usuario=usuario, ip=ip, exitoso=True)
                auth_login(request, user)
                if request.POST.get('recordar'):
                    request.session.set_expiry(60 * 60 * 8)
                destino = request.GET.get('next') or request.POST.get('next') or ''
                if destino and url_has_allowed_host_and_scheme(
                        destino, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
                    return redirect(destino)
                return redirect('panel')
            IntentoLogin.objects.create(usuario=usuario, ip=ip, exitoso=False)
            error = 'Usuario o contraseña incorrectos.'

    return render(request, 'login.html', {'error': error, 'next': request.GET.get('next', '')})


def salir(request):
    auth_logout(request)
    return redirect('login')


# ===============================================================
# Paneles por rol
# ===============================================================
@login_required
def panel(request):
    rol = rol_de(request.user)
    if rol == 'paciente':
        paciente = Paciente.objects.filter(usuario=request.user).first()
        if paciente is None:
            return render(request, 'sin_rol.html')
        return redirect('paciente_detalle', pk=paciente.pk)
    if rol in ('medico', 'cuidador'):
        filas = [servicio.resumen_paciente(p) for p in pacientes_visibles(request.user)]
        orden = {'alto': 0, 'medio': 1, 'bajo': 2, None: 3}
        filas.sort(key=lambda f: (-f['pendientes'], orden[f['etiqueta']], -(f['riesgo'] or 0)))
        pendientes = sum(f['pendientes'] for f in filas)
        return render(request, 'panel_equipo.html', {'filas': filas, 'pendientes_total': pendientes})
    if rol == 'admin':
        hace_24h = timezone.now() - timedelta(hours=24)
        ctx = {
            'total_usuarios': User.objects.count(),
            'por_rol': {nombre: Perfil.objects.filter(rol=cod).count() for cod, nombre in Perfil.ROLES},
            'dispositivos_activos': Dispositivo.objects.filter(estado='activo').count(),
            'fallidos_24h': IntentoLogin.objects.filter(exitoso=False, fecha__gte=hace_24h).count(),
            'recientes': IntentoLogin.objects.all()[:8],
        }
        return render(request, 'panel_admin.html', ctx)
    return render(request, 'sin_rol.html')


def _auditar(request, accion, paciente=None):
    AuditoriaAcceso.objects.create(usuario=request.user, paciente=paciente, accion=accion,
                                   ip=ip_cliente(request))


def _paciente_o_403(request, pk):
    paciente = get_object_or_404(Paciente, pk=pk)
    if not puede_ver(request.user, paciente):
        raise PermissionDenied
    return paciente


RANGOS_DIAS = [(1, '24 horas'), (7, '7 días'), (30, '30 días')]


@login_required
def paciente_detalle(request, pk):
    paciente = _paciente_o_403(request, pk)
    _auditar(request, 'consulta expediente', paciente)

    try:
        dias = int(request.GET.get('dias', 7))
    except ValueError:
        dias = 7
    if dias not in dict(RANGOS_DIAS):
        dias = 7
    desde = timezone.now() - timedelta(days=dias)
    lecturas = list(paciente.lecturas.filter(fecha__gte=desde).order_by('-fecha')[:600])
    lecturas.reverse()
    datos = {
        'ts': [int(l.fecha.timestamp() * 1000) for l in lecturas],
        'fc': [l.fc for l in lecturas],
        'spo2': [l.spo2 for l in lecturas],
        'pas': [l.pas for l in lecturas],
        'riesgo': [round(l.riesgo) if l.riesgo is not None else None for l in lecturas],
    }
    resumen = servicio.resumen_paciente(paciente)
    adh = servicio.adherencia(paciente)
    ultima_rec = paciente.recuperaciones.first()
    ctx = {
        'paciente': paciente, 'resumen': resumen, 'datos': datos,
        'dias': dias, 'rangos': RANGOS_DIAS, 'total_lecturas': len(lecturas),
        'adherencia': adh, 'estado_adherencia': servicio.estado_riesgo(adh['etiqueta'], 'Riesgo'),
        'alertas': paciente.alertas.select_related('anomalia')[:8],
        'recomendaciones': paciente.recomendaciones.all()[:5],
        'plan': paciente.planes.first(),
        'documentos': paciente.documentos.all()[:5],
        'recuperaciones': paciente.recuperaciones.all()[:4],
        'sintomas': paciente.sintomas.all()[:4],
        'ultima_recuperacion': ultima_rec,
        'estado_recuperacion': servicio.estado_recuperacion(ultima_rec.recuperacion if ultima_rec else None),
        'es_propio': paciente.usuario_id == request.user.id,
        'es_medico': rol_de(request.user) == 'medico',
        'puede_registrar': rol_de(request.user) in ('paciente', 'medico'),
    }
    return render(request, 'paciente_detalle.html', ctx)


@login_required
def historial(request, pk):
    """Todas las lecturas del paciente, paginadas."""
    paciente = _paciente_o_403(request, pk)
    _auditar(request, 'consulta historial de lecturas', paciente)
    pagina = Paginator(paciente.lecturas.select_related('anomalia'), 25).get_page(request.GET.get('pagina'))
    filas = [{'lectura': l, 'fc': servicio.estado_fc(l.fc), 'spo2': servicio.estado_spo2(l.spo2),
              'pas': servicio.estado_pas(l.pas),
              'riesgo': servicio.estado_riesgo(difuso.etiqueta_riesgo(l.riesgo), 'Riesgo')
              if l.riesgo is not None else None,
              'anomalia': getattr(l, 'anomalia', None)} for l in pagina]
    return render(request, 'historial.html', {'paciente': paciente, 'pagina': pagina, 'filas': filas})


@login_required
def cuenta(request):
    """Datos de la cuenta y cambio de contraseña."""
    form = PasswordChangeForm(request.user, request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        messages.success(request, 'Contraseña actualizada.')
        return redirect('cuenta')
    return render(request, 'cuenta.html', {'form': form})


# ===============================================================
# Registros del paciente: lecturas, recuperación (RF2), síntomas (RF8)
# ===============================================================
def _mi_paciente(request):
    paciente = Paciente.objects.filter(usuario=request.user).first()
    if paciente is None:
        raise PermissionDenied
    return paciente


@rol_requerido('paciente', 'medico')
def lectura_nueva(request, pk):
    paciente = _paciente_o_403(request, pk)
    form = LecturaForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        lectura = form.save(commit=False)
        lectura.paciente = paciente
        lectura.origen = 'manual'
        lectura.save()
        res = servicio.procesar_lectura(lectura)
        _mensaje_resultado(request, res)
        return redirect('paciente_detalle', pk=paciente.pk)
    return render(request, 'form_generico.html', {
        'form': form, 'titulo': 'Registrar lectura de signos vitales',
        'ayuda': 'Captura manual de una lectura. Los wearables envían sus datos por la API.',
        'volver': 'paciente_detalle', 'volver_pk': paciente.pk})


def _mensaje_resultado(request, res):
    texto = f"Lectura procesada en {res['ms']} ms. Riesgo: {res['riesgo']}/100 ({res['etiqueta_riesgo']})."
    if res['nivel'] == 'roja':
        messages.error(request, texto + ' ALERTA ROJA generada.')
    elif res['nivel'] == 'amarilla':
        messages.warning(request, texto + ' Alerta amarilla generada.')
    else:
        messages.success(request, texto + ' Sin alertas.')


@rol_requerido('paciente')
def recuperacion_nueva(request):
    paciente = _mi_paciente(request)
    form = RecuperacionForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        reg = form.save(commit=False)
        reg.paciente = paciente
        reg.save()
        puntaje, etiqueta = servicio.evaluar_recuperacion(reg)
        messages.success(request, f'Registro guardado. Recuperación estimada: {puntaje:.0f}/100 ({etiqueta}).')
        return redirect('paciente_detalle', pk=paciente.pk)
    return render(request, 'form_generico.html', {
        'form': form, 'titulo': 'Registrar recuperación muscular',
        'ayuda': 'Dolor y fatiga de 0 (nada) a 10 (máximo).',
        'volver': 'paciente_detalle', 'volver_pk': paciente.pk})


@rol_requerido('paciente')
def sintomas_nuevo(request):
    paciente = _mi_paciente(request)
    form = SintomasForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        reg = form.save(commit=False)
        reg.paciente = paciente
        reg.save()
        messages.success(request, 'Síntomas y estado de ánimo registrados.')
        return redirect('paciente_detalle', pk=paciente.pk)
    return render(request, 'form_generico.html', {
        'form': form, 'titulo': 'Registrar síntomas y estado de ánimo',
        'volver': 'paciente_detalle', 'volver_pk': paciente.pk})


@rol_requerido('paciente')
@require_POST
def simular_lectura(request):
    """Solo en MODO_DEMO: genera una lectura de prueba (normal o anómala)."""
    if not settings.MODO_DEMO:
        raise Http404
    paciente = _mi_paciente(request)
    if request.POST.get('tipo') == 'anomala':
        fc, spo2, pas = random.randint(118, 145), round(random.uniform(86, 92), 1), random.randint(150, 175)
    else:
        fc, spo2, pas = random.randint(64, 86), round(random.uniform(96, 99), 1), random.randint(108, 128)
    lectura = Lectura.objects.create(paciente=paciente, fc=fc, spo2=spo2, pas=pas, origen='demo')
    _mensaje_resultado(request, servicio.procesar_lectura(lectura))
    return redirect('paciente_detalle', pk=paciente.pk)


# ===============================================================
# Documentos (RF1)
# ===============================================================
@login_required
def documentos(request, pk):
    paciente = _paciente_o_403(request, pk)
    _auditar(request, 'lista de documentos', paciente)
    return render(request, 'documentos.html', {
        'paciente': paciente, 'documentos': paciente.documentos.all(),
        'puede_subir': rol_de(request.user) in ('paciente', 'medico')})


@rol_requerido('paciente', 'medico')
def documento_subir(request, pk):
    paciente = _paciente_o_403(request, pk)
    form = DocumentoForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        doc = form.save(commit=False)
        doc.paciente = paciente
        doc.subido_por = request.user
        doc.nombre_original = request.FILES['archivo'].name[:255]
        doc.save()
        _auditar(request, f'subió documento #{doc.pk}', paciente)
        messages.success(request, 'Documento subido.')
        return redirect('documentos', pk=paciente.pk)
    return render(request, 'form_generico.html', {
        'form': form, 'titulo': 'Subir documento', 'multipart': True,
        'ayuda': f'PDF, PNG o JPG, máximo {settings.MAX_UPLOAD_MB} MB.',
        'volver': 'documentos', 'volver_pk': paciente.pk})


@login_required
def documento_descargar(request, pk):
    doc = get_object_or_404(Documento, pk=pk)
    if not puede_ver(request.user, doc.paciente):
        raise PermissionDenied
    _auditar(request, f'descargó documento #{doc.pk}', doc.paciente)
    try:
        respuesta = FileResponse(doc.archivo.open('rb'), as_attachment=True,
                                 filename=doc.nombre_original or doc.archivo.name.split('/')[-1])
    except FileNotFoundError:
        raise Http404
    respuesta['X-Content-Type-Options'] = 'nosniff'
    return respuesta


# ===============================================================
# Dispositivos y API de wearables
# ===============================================================
@rol_requerido('paciente')
def dispositivos(request):
    paciente = _mi_paciente(request)
    return render(request, 'dispositivos.html', {
        'paciente': paciente, 'dispositivos': paciente.dispositivos.all(),
        'url_api': request.build_absolute_uri('/api/sincronizar/')})


@rol_requerido('paciente')
def dispositivo_nuevo(request):
    paciente = _mi_paciente(request)
    form = DispositivoForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        d = form.save(commit=False)
        d.paciente = paciente
        d.save()
        messages.success(request, 'Dispositivo vinculado. Copia su token en la app del wearable.')
        return redirect('dispositivos')
    return render(request, 'form_generico.html', {
        'form': form, 'titulo': 'Vincular dispositivo', 'volver': 'dispositivos'})


@rol_requerido('paciente')
@require_POST
def dispositivo_estado(request, pk):
    d = get_object_or_404(Dispositivo, pk=pk, paciente__usuario=request.user)
    d.estado = 'inactivo' if d.estado == 'activo' else 'activo'
    d.save(update_fields=['estado'])
    return redirect('dispositivos')


def _limpiar_lectura(item):
    """Valida un dict recibido por la API. Lanza ValueError si es inválido."""
    if not isinstance(item, dict):
        raise ValueError('cada lectura debe ser un objeto JSON')
    try:
        fc = int(item['fc'])
        spo2 = float(item['spo2'])
        pas = int(item['pas'])
        temp = float(item['temperatura']) if item.get('temperatura') is not None else None
    except (KeyError, TypeError, ValueError):
        raise ValueError('se requieren los campos numéricos fc, spo2 y pas')
    if not (20 <= fc <= 250 and 50 <= spo2 <= 100 and 50 <= pas <= 260):
        raise ValueError('valores fuera de rango (fc 20-250, spo2 50-100, pas 50-260)')
    if temp is not None and not (30 <= temp <= 45):
        raise ValueError('temperatura fuera de rango (30-45)')
    fecha = timezone.now()
    if item.get('fecha'):
        parsed = parse_datetime(str(item['fecha']))
        if parsed is None:
            raise ValueError('fecha inválida (usa ISO 8601)')
        fecha = timezone.make_aware(parsed) if timezone.is_naive(parsed) else parsed
        if fecha > timezone.now() + timedelta(minutes=5):
            raise ValueError('la fecha no puede estar en el futuro')
    return {'fc': fc, 'spo2': spo2, 'pas': pas, 'temperatura': temp, 'fecha': fecha}


@csrf_exempt
@require_POST
def api_sincronizar(request):
    """
    POST /api/sincronizar/    cabecera:  X-Device-Token: <token del dispositivo>
    cuerpo JSON:  {"fc": 78, "spo2": 97, "pas": 120}
             o:   {"lecturas": [{"fc":..,"spo2":..,"pas":.., "fecha":"2026-01-01T10:00:00Z"}, ...]}
    """
    t0 = time.perf_counter()
    token = request.headers.get('X-Device-Token', '')
    disp = (Dispositivo.objects.select_related('paciente', 'paciente__usuario')
            .filter(token=token, estado='activo').first()) if token else None
    if disp is None:
        return JsonResponse({'error': 'token inválido o dispositivo inactivo'}, status=401)
    if len(request.body) > 200_000:
        return JsonResponse({'error': 'cuerpo demasiado grande'}, status=413)
    try:
        payload = json.loads(request.body or b'{}')
    except ValueError:
        return JsonResponse({'error': 'JSON inválido'}, status=400)

    items = payload['lecturas'] if isinstance(payload, dict) and 'lecturas' in payload else [payload]
    if not isinstance(items, list) or not items or len(items) > 100:
        return JsonResponse({'error': 'envía entre 1 y 100 lecturas'}, status=400)
    try:
        limpias = [_limpiar_lectura(i) for i in items]
    except ValueError as e:
        return JsonResponse({'error': str(e)}, status=400)

    resultados = []
    for datos in sorted(limpias, key=lambda d: d['fecha']):
        lectura = Lectura.objects.create(paciente=disp.paciente, dispositivo=disp, origen='wearable', **datos)
        resultados.append(servicio.procesar_lectura(lectura))
    disp.ultima_sincronizacion = timezone.now()
    disp.save(update_fields=['ultima_sincronizacion'])

    peor = max(resultados, key=lambda r: {'ninguna': 0, 'amarilla': 1, 'roja': 2}[r['nivel']])
    return JsonResponse({
        'procesadas': len(resultados), 'nivel_alerta': peor['nivel'],
        'riesgo_max': max(r['riesgo'] for r in resultados),
        'ms': round((time.perf_counter() - t0) * 1000)})


# ===============================================================
# Alertas
# ===============================================================
@login_required
def alertas(request):
    if rol_de(request.user) == 'admin':
        raise PermissionDenied
    qs = Alerta.objects.filter(paciente__in=pacientes_visibles(request.user)).select_related('paciente__usuario')
    estado = request.GET.get('estado', 'pendiente')
    if estado in ('pendiente', 'atendida'):
        qs = qs.filter(estado=estado)
    return render(request, 'alertas.html', {
        'alertas': qs[:100], 'estado': estado,
        'puede_atender': rol_de(request.user) in ('medico', 'cuidador')})


@rol_requerido('medico', 'cuidador')
@require_POST
def alerta_atender(request, pk):
    alerta = get_object_or_404(Alerta, pk=pk)
    if not puede_ver(request.user, alerta.paciente):
        raise PermissionDenied
    if alerta.estado == 'pendiente':
        alerta.estado = 'atendida'
        alerta.atendida_por = request.user
        alerta.fecha_atencion = timezone.now()
        alerta.save(update_fields=['estado', 'atendida_por', 'fecha_atencion'])
        messages.success(request, 'Alerta marcada como atendida.')
    return redirect(request.POST.get('volver') if request.POST.get('volver', '').startswith('/') and
                    not request.POST.get('volver', '').startswith('//') else 'alertas')


# ===============================================================
# Médico: plan de tratamiento y exportación (RNF5)
# ===============================================================
@rol_requerido('medico')
def plan_nuevo(request, pk):
    paciente = _paciente_o_403(request, pk)
    form = PlanForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        plan = form.save(commit=False)
        plan.paciente = paciente
        plan.medico = request.user
        plan.save()
        _auditar(request, 'definió plan de tratamiento', paciente)
        messages.success(request, 'Plan de tratamiento guardado.')
        return redirect('paciente_detalle', pk=paciente.pk)
    return render(request, 'form_generico.html', {
        'form': form, 'titulo': f'Plan de tratamiento: {paciente.nombre}',
        'volver': 'paciente_detalle', 'volver_pk': paciente.pk})


def _fhir_bundle(paciente, lecturas):
    """Bundle FHIR R4 básico con Observaciones de signos vitales (LOINC)."""
    pid = f'paciente-{paciente.pk}'
    entradas = [{'resource': {
        'resourceType': 'Patient', 'id': pid,
        'name': [{'text': paciente.nombre}],
        **({'birthDate': paciente.fecha_nacimiento.isoformat()} if paciente.fecha_nacimiento else {}),
    }}]
    tipos = [
        ('fc', '8867-4', 'Heart rate', '/min', '/min'),
        ('spo2', '59408-5', 'Oxygen saturation in Arterial blood by Pulse oximetry', '%', '%'),
        ('pas', '8480-6', 'Systolic blood pressure', 'mmHg', 'mm[Hg]'),
        ('temperatura', '8310-5', 'Body temperature', 'Cel', 'Cel'),
    ]
    for l in lecturas:
        for campo, loinc, nombre, unidad, codigo in tipos:
            valor = getattr(l, campo)
            if valor is None:
                continue
            entradas.append({'resource': {
                'resourceType': 'Observation', 'id': f'obs-{l.pk}-{campo}', 'status': 'final',
                'category': [{'coding': [{
                    'system': 'http://terminology.hl7.org/CodeSystem/observation-category',
                    'code': 'vital-signs'}]}],
                'code': {'coding': [{'system': 'http://loinc.org', 'code': loinc, 'display': nombre}]},
                'subject': {'reference': f'Patient/{pid}'},
                'effectiveDateTime': l.fecha.isoformat(),
                'valueQuantity': {'value': valor, 'unit': unidad,
                                  'system': 'http://unitsofmeasure.org', 'code': codigo},
            }})
    return {'resourceType': 'Bundle', 'type': 'collection', 'entry': entradas}


@rol_requerido('medico', 'paciente')
def exportar(request, pk, formato):
    paciente = _paciente_o_403(request, pk)
    lecturas = list(paciente.lecturas.order_by('fecha')[:5000])
    _auditar(request, f'exportó datos ({formato})', paciente)
    base = f'lecturas_paciente_{paciente.pk}'
    if formato == 'fhir':
        resp = HttpResponse(json.dumps(_fhir_bundle(paciente, lecturas), ensure_ascii=False, indent=2),
                            content_type='application/fhir+json')
        resp['Content-Disposition'] = f'attachment; filename="{base}.fhir.json"'
        return resp
    if formato == 'csv':
        resp = HttpResponse(content_type='text/csv; charset=utf-8')
        resp['Content-Disposition'] = f'attachment; filename="{base}.csv"'
        resp.write('﻿')
        w = csv.writer(resp)
        w.writerow(['fecha', 'fc_bpm', 'spo2_pct', 'presion_sistolica_mmHg', 'temperatura_C', 'riesgo', 'origen'])
        for l in lecturas:
            w.writerow([timezone.localtime(l.fecha).isoformat(), l.fc, l.spo2, l.pas,
                        l.temperatura if l.temperatura is not None else '',
                        round(l.riesgo, 1) if l.riesgo is not None else '', l.origen])
        return resp
    raise Http404


# ===============================================================
# Administrador: usuarios, equipo, intentos de login (RF3) y auditoría (RNF2)
# ===============================================================
@rol_requerido('admin')
def usuarios(request):
    lista = User.objects.select_related('perfil').order_by('username')
    return render(request, 'usuarios.html', {'usuarios': lista})


@rol_requerido('admin')
def usuario_nuevo(request):
    form = UsuarioAdminForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        d = form.cleaned_data
        with transaction.atomic():
            user = User.objects.create_user(
                username=d['usuario'], email=d['correo'], password=d['password1'],
                first_name=d['nombre'], last_name=d['apellidos'])
            Perfil.objects.create(usuario=user, rol=d['rol'], cedula=d['cedula'],
                                  especialidad=d['especialidad'], parentesco=d['parentesco'])
            if d['rol'] == 'paciente':
                Paciente.objects.create(usuario=user)
        messages.success(request, f'Usuario {user.username} creado.')
        return redirect('usuarios')
    return render(request, 'form_generico.html', {
        'form': form, 'titulo': 'Nuevo usuario', 'volver': 'usuarios',
        'ayuda': 'Para pacientes, después asigna su médico y cuidadores desde la lista de pacientes.'})


@rol_requerido('admin')
@require_POST
def usuario_activar(request, pk):
    user = get_object_or_404(User, pk=pk)
    if user.pk == request.user.pk:
        messages.error(request, 'No puedes desactivar tu propia cuenta.')
    else:
        user.is_active = not user.is_active
        user.save(update_fields=['is_active'])
        messages.success(request, f'Usuario {user.username} {"activado" if user.is_active else "desactivado"}.')
    return redirect('usuarios')


@rol_requerido('admin')
def pacientes_admin(request):
    return render(request, 'pacientes_admin.html', {
        'pacientes': Paciente.objects.select_related('usuario', 'medico').prefetch_related('cuidadores')})


@rol_requerido('admin')
def equipo(request, pk):
    paciente = get_object_or_404(Paciente, pk=pk)
    form = EquipoForm(request.POST or None, instance=paciente)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Equipo de cuidado actualizado.')
        return redirect('pacientes_admin')
    return render(request, 'form_generico.html', {
        'form': form, 'titulo': f'Equipo de cuidado: {paciente.nombre}', 'volver': 'pacientes_admin'})


@rol_requerido('admin')
def intentos_login(request):
    solo_fallidos = request.GET.get('fallidos') == '1'
    qs = IntentoLogin.objects.all()
    if solo_fallidos:
        qs = qs.filter(exitoso=False)
    return render(request, 'intentos_login.html', {'intentos': qs[:200], 'solo_fallidos': solo_fallidos})


@rol_requerido('admin')
def auditoria(request):
    return render(request, 'auditoria.html', {
        'registros': AuditoriaAcceso.objects.select_related('usuario', 'paciente__usuario')[:200]})
