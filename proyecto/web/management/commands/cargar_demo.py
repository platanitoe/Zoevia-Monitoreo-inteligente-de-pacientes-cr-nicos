"""Crea datos de demostración: un médico, un cuidador y un paciente con 3 días de lecturas.

    python manage.py cargar_demo
    python manage.py cargar_demo --reset   (borra los usuarios demo y los vuelve a crear)
"""
import random
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from web import servicio
from web.models import Dispositivo, Lectura, Paciente, Perfil, PlanTratamiento, RegistroRecuperacion

PASSWORD = 'Demo-Zoevia-2026'
USUARIOS = ('medico_demo', 'cuidador_demo', 'paciente_demo')


class Command(BaseCommand):
    help = 'Carga datos de demostración (NO usar en producción).'

    def add_arguments(self, parser):
        parser.add_argument('--reset', action='store_true')

    @transaction.atomic
    def handle(self, *args, **opts):
        if opts['reset']:
            User.objects.filter(username__in=USUARIOS).delete()
        if User.objects.filter(username__in=USUARIOS).exists():
            self.stdout.write(self.style.WARNING('Los datos demo ya existen. Usa --reset para recrearlos.'))
            return

        rnd = random.Random(7)
        medico = User.objects.create_user('medico_demo', 'medico@demo.local', PASSWORD,
                                          first_name='Dra. Laura', last_name='Ríos')
        Perfil.objects.create(usuario=medico, rol='medico', cedula='1234567', especialidad='Medicina interna')
        cuidador = User.objects.create_user('cuidador_demo', 'cuidador@demo.local', PASSWORD,
                                            first_name='Marco', last_name='Soto')
        Perfil.objects.create(usuario=cuidador, rol='cuidador', parentesco='Hijo')
        usuario = User.objects.create_user('paciente_demo', 'paciente@demo.local', PASSWORD,
                                           first_name='Elena', last_name='Soto')
        Perfil.objects.create(usuario=usuario, rol='paciente')
        paciente = Paciente.objects.create(usuario=usuario, enfermedad_cronica='Hipertensión',
                                           medico=medico)
        paciente.cuidadores.add(cuidador)
        disp = Dispositivo.objects.create(paciente=paciente, nombre='Reloj demo', tipo='reloj')

        PlanTratamiento.objects.create(
            paciente=paciente, medico=medico,
            descripcion='Control de presión arterial: caminata ligera 30 min al día y toma de signos por la mañana.',
            metas='Mantener presión sistólica entre 110 y 130 mmHg.')

        ahora = timezone.now()
        inicio = ahora - timedelta(days=3)
        total = 3 * 24 * 2                      # una lectura cada 30 min
        anomalas = {total - 40, total - 12, total - 3}
        for i in range(total):
            fecha = inicio + timedelta(minutes=30 * i)
            if i in anomalas:
                fc, spo2, pas = rnd.randint(120, 140), round(rnd.uniform(86, 91), 1), rnd.randint(150, 172)
            else:
                fc, spo2, pas = (int(rnd.gauss(76, 6)), round(min(100, rnd.gauss(97, 0.8)), 1),
                                 int(rnd.gauss(122, 6)))
            lectura = Lectura.objects.create(paciente=paciente, dispositivo=disp, fecha=fecha,
                                             fc=fc, spo2=spo2, pas=pas, origen='demo')
            servicio.procesar_lectura(lectura)

        for d in range(3):
            reg = RegistroRecuperacion.objects.create(
                paciente=paciente, fecha=timezone.localdate() - timedelta(days=d), grupo_muscular='piernas',
                nivel_dolor=rnd.randint(1, 6), nivel_fatiga=rnd.randint(2, 7), horas_sueno=rnd.choice([5, 6.5, 7.5]))
            servicio.evaluar_recuperacion(reg)

        self.stdout.write(self.style.SUCCESS(
            f'Listo. Usuarios: {", ".join(USUARIOS)}  |  contraseña: {PASSWORD}\n'
            f'Token del dispositivo demo: {disp.token}'))
