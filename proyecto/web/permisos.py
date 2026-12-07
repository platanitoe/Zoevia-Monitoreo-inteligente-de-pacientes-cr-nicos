from functools import wraps

from django.core.exceptions import PermissionDenied
from django.contrib.auth.decorators import login_required

from .models import Paciente, Perfil


def rol_de(user):
    """Devuelve 'paciente' | 'cuidador' | 'medico' | 'admin' | None.
    Los superusuarios existentes (sin Perfil) se tratan como administradores."""
    if not user.is_authenticated:
        return None
    perfil = getattr(user, 'perfil', None)
    if perfil is None and user.is_superuser:
        perfil = Perfil.objects.create(usuario=user, rol='admin')
    return perfil.rol if perfil else None


def rol_requerido(*roles):
    def decorador(vista):
        @wraps(vista)
        @login_required
        def envoltura(request, *args, **kwargs):
            if rol_de(request.user) not in roles:
                raise PermissionDenied
            return vista(request, *args, **kwargs)
        return envoltura
    return decorador


def pacientes_visibles(user):
    """Pacientes a los que el usuario puede acceder (mínimo privilegio, RNF2).
    El administrador gestiona cuentas pero NO ve datos clínicos."""
    rol = rol_de(user)
    if rol == 'paciente':
        return Paciente.objects.filter(usuario=user)
    if rol == 'cuidador':
        return Paciente.objects.filter(cuidadores=user)
    if rol == 'medico':
        return Paciente.objects.filter(medico=user)
    return Paciente.objects.none()


def puede_ver(user, paciente):
    return pacientes_visibles(user).filter(pk=paciente.pk).exists()


def ip_cliente(request):
    # No se confía en X-Forwarded-For (se puede falsificar); configura tu proxy si lo usas.
    return request.META.get('REMOTE_ADDR') or None
