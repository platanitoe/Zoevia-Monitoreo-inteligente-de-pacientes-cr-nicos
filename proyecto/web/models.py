import secrets

from django.conf import settings
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

USUARIO = settings.AUTH_USER_MODEL


class Perfil(models.Model):
    """Rol del usuario. Reemplaza la herencia Usuario -> Paciente/Cuidador/... del diagrama
    para no tener que cambiar AUTH_USER_MODEL en una base de datos que ya existe."""
    ROLES = [
        ('paciente', 'Paciente'),
        ('cuidador', 'Cuidador'),
        ('medico', 'Personal médico'),
        ('admin', 'Administrador'),
    ]
    usuario = models.OneToOneField(USUARIO, on_delete=models.CASCADE, related_name='perfil')
    rol = models.CharField(max_length=10, choices=ROLES)
    telefono = models.CharField(max_length=20, blank=True)
    cedula = models.CharField('cédula profesional', max_length=30, blank=True)
    especialidad = models.CharField(max_length=80, blank=True)
    parentesco = models.CharField(max_length=40, blank=True)

    def __str__(self):
        return f'{self.usuario} ({self.get_rol_display()})'


class Paciente(models.Model):
    usuario = models.OneToOneField(USUARIO, on_delete=models.CASCADE, related_name='paciente')
    fecha_nacimiento = models.DateField(null=True, blank=True)
    enfermedad_cronica = models.CharField('enfermedad crónica', max_length=120, blank=True)
    medico = models.ForeignKey(USUARIO, null=True, blank=True, on_delete=models.SET_NULL,
                               related_name='pacientes_a_cargo', verbose_name='médico asignado')
    cuidadores = models.ManyToManyField(USUARIO, blank=True, related_name='pacientes_cuidados')

    class Meta:
        ordering = ['usuario__first_name', 'usuario__username']

    @property
    def nombre(self):
        return self.usuario.get_full_name() or self.usuario.username

    def __str__(self):
        return self.nombre


class IntentoLogin(models.Model):
    """RF3: registro de intentos de inicio de sesión (exitosos y fallidos)."""
    usuario = models.CharField(max_length=150)
    ip = models.GenericIPAddressField(null=True, blank=True)
    fecha = models.DateTimeField(auto_now_add=True)
    exitoso = models.BooleanField(default=False)
    bloqueado = models.BooleanField(default=False)

    class Meta:
        ordering = ['-fecha']
        indexes = [models.Index(fields=['usuario', 'fecha']), models.Index(fields=['ip', 'fecha'])]


class AuditoriaAcceso(models.Model):
    """RNF2: quién consultó o descargó información clínica y cuándo."""
    usuario = models.ForeignKey(USUARIO, null=True, on_delete=models.SET_NULL)
    paciente = models.ForeignKey(Paciente, null=True, blank=True, on_delete=models.SET_NULL)
    accion = models.CharField(max_length=80)
    ip = models.GenericIPAddressField(null=True, blank=True)
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha']


class Documento(models.Model):
    """RF1: subir documentos."""
    TIPOS = [('laboratorio', 'Resultado de laboratorio'), ('receta', 'Receta'),
             ('estudio', 'Estudio / imagen'), ('otro', 'Otro')]
    paciente = models.ForeignKey(Paciente, on_delete=models.CASCADE, related_name='documentos')
    tipo = models.CharField(max_length=15, choices=TIPOS, default='otro')
    archivo = models.FileField(
        upload_to='documentos/%Y/%m/',
        validators=[FileExtensionValidator(['pdf', 'png', 'jpg', 'jpeg'])])
    nombre_original = models.CharField(max_length=255, blank=True)
    subido_por = models.ForeignKey(USUARIO, null=True, on_delete=models.SET_NULL)
    fecha_subida = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha_subida']


class RegistroRecuperacion(models.Model):
    """RF2: registrar la recuperación muscular."""
    GRUPOS = [('piernas', 'Piernas'), ('brazos', 'Brazos'), ('espalda', 'Espalda'),
              ('pecho', 'Pecho / torso'), ('general', 'General')]
    paciente = models.ForeignKey(Paciente, on_delete=models.CASCADE, related_name='recuperaciones')
    fecha = models.DateField(default=timezone.localdate)
    grupo_muscular = models.CharField(max_length=10, choices=GRUPOS, default='general')
    nivel_dolor = models.PositiveSmallIntegerField('nivel de dolor (0-10)',
                                                   validators=[MaxValueValidator(10)])
    nivel_fatiga = models.PositiveSmallIntegerField('nivel de fatiga (0-10)',
                                                    validators=[MaxValueValidator(10)])
    horas_sueno = models.FloatField('horas de sueño', validators=[MinValueValidator(0), MaxValueValidator(24)])
    notas = models.TextField(blank=True)
    recuperacion = models.FloatField('recuperación calculada (0-100)', null=True, blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha', '-creado']


class RegistroSintomas(models.Model):
    """RF8: síntomas y estado de ánimo."""
    ANIMO = [(1, 'Muy mal'), (2, 'Mal'), (3, 'Regular'), (4, 'Bien'), (5, 'Muy bien')]
    paciente = models.ForeignKey(Paciente, on_delete=models.CASCADE, related_name='sintomas')
    fecha = models.DateField(default=timezone.localdate)
    sintomas = models.TextField('síntomas', blank=True)
    estado_animo = models.PositiveSmallIntegerField('estado de ánimo', choices=ANIMO, default=3)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha', '-creado']


class Dispositivo(models.Model):
    TIPOS = [('reloj', 'Reloj inteligente'), ('banda', 'Banda de actividad'),
             ('tensiometro', 'Tensiómetro'), ('oximetro', 'Oxímetro'), ('otro', 'Otro')]
    paciente = models.ForeignKey(Paciente, on_delete=models.CASCADE, related_name='dispositivos')
    nombre = models.CharField(max_length=80)
    tipo = models.CharField(max_length=12, choices=TIPOS, default='reloj')
    token = models.CharField(max_length=64, unique=True, editable=False, default=secrets.token_urlsafe)
    estado = models.CharField(max_length=10, choices=[('activo', 'Activo'), ('inactivo', 'Inactivo')],
                              default='activo')
    ultima_sincronizacion = models.DateTimeField(null=True, blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.nombre} ({self.paciente})'


class Lectura(models.Model):
    """Una lectura de signos vitales (fila por lectura, con una columna por signo)."""
    ORIGENES = [('manual', 'Manual'), ('wearable', 'Wearable'), ('demo', 'Demostración')]
    paciente = models.ForeignKey(Paciente, on_delete=models.CASCADE, related_name='lecturas')
    dispositivo = models.ForeignKey(Dispositivo, null=True, blank=True, on_delete=models.SET_NULL)
    fecha = models.DateTimeField(default=timezone.now)
    fc = models.PositiveSmallIntegerField('frecuencia cardiaca (bpm)',
                                          validators=[MinValueValidator(20), MaxValueValidator(250)])
    spo2 = models.FloatField('saturación de oxígeno (%)',
                             validators=[MinValueValidator(50), MaxValueValidator(100)])
    pas = models.PositiveSmallIntegerField('presión sistólica (mmHg)',
                                           validators=[MinValueValidator(50), MaxValueValidator(260)])
    temperatura = models.FloatField('temperatura (°C)', null=True, blank=True,
                                    validators=[MinValueValidator(30), MaxValueValidator(45)])
    riesgo = models.FloatField('riesgo difuso (0-100)', null=True, blank=True)
    origen = models.CharField(max_length=10, choices=ORIGENES, default='manual')

    class Meta:
        ordering = ['-fecha']
        indexes = [models.Index(fields=['paciente', '-fecha'])]


class Anomalia(models.Model):
    SEVERIDADES = [('leve', 'Leve'), ('moderada', 'Moderada'), ('grave', 'Grave')]
    lectura = models.OneToOneField(Lectura, on_delete=models.CASCADE, related_name='anomalia')
    paciente = models.ForeignKey(Paciente, on_delete=models.CASCADE, related_name='anomalias')
    fecha = models.DateTimeField(default=timezone.now)
    severidad = models.CharField(max_length=10, choices=SEVERIDADES)
    puntaje_riesgo = models.FloatField()
    puntaje_ml = models.FloatField()
    es_anomalia_ml = models.BooleanField(default=False)
    senal_afectada = models.CharField(max_length=20, blank=True)
    modelo_ml = models.CharField(max_length=15, blank=True)

    class Meta:
        ordering = ['-fecha']


class Alerta(models.Model):
    NIVELES = [('amarilla', 'Amarilla (vigilar)'), ('roja', 'Roja (urgente)')]
    ESTADOS = [('pendiente', 'Pendiente'), ('atendida', 'Atendida')]
    anomalia = models.ForeignKey(Anomalia, on_delete=models.CASCADE, related_name='alertas')
    paciente = models.ForeignKey(Paciente, on_delete=models.CASCADE, related_name='alertas')
    nivel = models.CharField(max_length=10, choices=NIVELES)
    estado = models.CharField(max_length=10, choices=ESTADOS, default='pendiente')
    mensaje = models.TextField()
    destinatarios = models.ManyToManyField(USUARIO, blank=True, related_name='alertas_recibidas')
    fecha = models.DateTimeField(default=timezone.now)
    atendida_por = models.ForeignKey(USUARIO, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name='alertas_atendidas')
    fecha_atencion = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-fecha']


class Recomendacion(models.Model):
    paciente = models.ForeignKey(Paciente, on_delete=models.CASCADE, related_name='recomendaciones')
    texto = models.TextField()
    origen = models.CharField(max_length=20, default='sistema')
    fecha = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-fecha']


class PlanTratamiento(models.Model):
    paciente = models.ForeignKey(Paciente, on_delete=models.CASCADE, related_name='planes')
    medico = models.ForeignKey(USUARIO, null=True, on_delete=models.SET_NULL)
    descripcion = models.TextField('descripción del plan')
    metas = models.TextField(blank=True)
    inicio = models.DateField(default=timezone.localdate)
    fin = models.DateField(null=True, blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-inicio', '-creado']
