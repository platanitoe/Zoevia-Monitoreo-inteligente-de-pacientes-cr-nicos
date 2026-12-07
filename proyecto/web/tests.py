from datetime import timedelta
import json

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Alerta, Dispositivo, IntentoLogin, Lectura, Paciente, Perfil


def crear_usuario(nombre, rol, **extra):
    u = User.objects.create_user(nombre, f'{nombre}@t.local', 'Clave-Segura-123', **extra)
    Perfil.objects.create(usuario=u, rol=rol)
    return u


class BaseClinica(TestCase):
    def setUp(self):
        self.medico = crear_usuario('medico', 'medico')
        self.cuidador = crear_usuario('cuidador', 'cuidador')
        self.otro_medico = crear_usuario('otro_medico', 'medico')
        self.admin = crear_usuario('admin1', 'admin')
        self.u_pac = crear_usuario('pac', 'paciente')
        self.u_pac2 = crear_usuario('pac2', 'paciente')
        self.pac = Paciente.objects.create(usuario=self.u_pac, medico=self.medico)
        self.pac.cuidadores.add(self.cuidador)
        self.pac2 = Paciente.objects.create(usuario=self.u_pac2, medico=self.otro_medico)
        self.disp = Dispositivo.objects.create(paciente=self.pac, nombre='Reloj')


class PruebasLogin(BaseClinica):
    def test_login_exitoso_y_registro(self):
        r = self.client.post(reverse('login'), {'usuario': 'pac', 'password': 'Clave-Segura-123'})
        self.assertRedirects(r, reverse('panel'), fetch_redirect_response=False)
        self.assertTrue(IntentoLogin.objects.filter(usuario='pac', exitoso=True).exists())

    def test_fallos_se_registran_y_bloquean(self):
        for _ in range(5):
            self.client.post(reverse('login'), {'usuario': 'pac', 'password': 'mala'})
        self.assertEqual(IntentoLogin.objects.filter(usuario='pac', exitoso=False).count(), 5)
        r = self.client.post(reverse('login'), {'usuario': 'pac', 'password': 'Clave-Segura-123'})
        self.assertContains(r, 'Demasiados intentos')
        self.assertTrue(IntentoLogin.objects.filter(bloqueado=True).exists())

    def test_next_externo_se_ignora(self):
        r = self.client.post(reverse('login') + '?next=https://malo.example/',
                             {'usuario': 'pac', 'password': 'Clave-Segura-123'})
        self.assertRedirects(r, reverse('panel'), fetch_redirect_response=False)


class PruebasPermisos(BaseClinica):
    def test_paciente_no_ve_a_otro(self):
        self.client.force_login(self.u_pac)
        self.assertEqual(self.client.get(reverse('paciente_detalle', args=[self.pac2.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('paciente_detalle', args=[self.pac.pk])).status_code, 200)

    def test_medico_solo_sus_pacientes(self):
        self.client.force_login(self.medico)
        self.assertEqual(self.client.get(reverse('paciente_detalle', args=[self.pac.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('paciente_detalle', args=[self.pac2.pk])).status_code, 403)

    def test_admin_no_ve_datos_clinicos(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('paciente_detalle', args=[self.pac.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('usuarios')).status_code, 200)

    def test_no_admin_no_entra_a_administracion(self):
        self.client.force_login(self.medico)
        self.assertEqual(self.client.get(reverse('usuarios')).status_code, 403)

    def test_anonimo_redirige_a_login(self):
        r = self.client.get(reverse('panel'))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/login/', r.url)

    def test_exportacion_solo_con_acceso(self):
        self.client.force_login(self.medico)
        r = self.client.get(reverse('exportar', args=[self.pac.pk, 'fhir']))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(json.loads(r.content)['resourceType'], 'Bundle')
        self.assertEqual(self.client.get(reverse('exportar', args=[self.pac2.pk, 'csv'])).status_code, 403)


class PruebasApi(BaseClinica):
    def post(self, cuerpo, token=None):
        return self.client.post(reverse('api_sincronizar'), data=json.dumps(cuerpo),
                                content_type='application/json',
                                headers={'X-Device-Token': token or self.disp.token})

    def test_sin_token_401(self):
        r = self.client.post(reverse('api_sincronizar'), data='{}', content_type='application/json')
        self.assertEqual(r.status_code, 401)

    def test_lectura_normal_no_genera_alerta(self):
        r = self.post({'fc': 74, 'spo2': 98, 'pas': 118})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['nivel_alerta'], 'ninguna')
        self.assertEqual(Alerta.objects.count(), 0)
        self.assertEqual(Lectura.objects.count(), 1)

    def test_lectura_critica_genera_alerta_roja_con_destinatarios(self):
        r = self.post({'fc': 135, 'spo2': 86, 'pas': 175})
        self.assertEqual(r.json()['nivel_alerta'], 'roja')
        alerta = Alerta.objects.get()
        quienes = set(alerta.destinatarios.values_list('username', flat=True))
        self.assertEqual(quienes, {'pac', 'medico', 'cuidador'})
        self.assertLess(r.json()['ms'], 5000)       # RNF4

    def test_validacion(self):
        self.assertEqual(self.post({'fc': 'x', 'spo2': 98, 'pas': 120}).status_code, 400)
        self.assertEqual(self.post({'fc': 400, 'spo2': 98, 'pas': 120}).status_code, 400)

    def test_atender_alerta(self):
        self.post({'fc': 135, 'spo2': 86, 'pas': 175})
        alerta = Alerta.objects.get()
        self.client.force_login(self.cuidador)
        self.client.post(reverse('alerta_atender', args=[alerta.pk]))
        alerta.refresh_from_db()
        self.assertEqual(alerta.estado, 'atendida')
        self.assertEqual(alerta.atendida_por, self.cuidador)
