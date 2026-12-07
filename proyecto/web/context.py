from django.conf import settings

from .permisos import rol_de


def global_ctx(request):
    ctx = {'NOMBRE_PROYECTO': settings.NOMBRE_PROYECTO, 'MODO_DEMO': settings.MODO_DEMO}
    user = getattr(request, 'user', None)
    if user is not None and user.is_authenticated:
        from .models import Alerta
        ctx['rol'] = rol_de(user)
        if ctx['rol'] in ('medico', 'cuidador', 'paciente'):
            from .permisos import pacientes_visibles
            ctx['alertas_pendientes'] = Alerta.objects.filter(
                paciente__in=pacientes_visibles(user), estado='pendiente').count()
    return ctx
