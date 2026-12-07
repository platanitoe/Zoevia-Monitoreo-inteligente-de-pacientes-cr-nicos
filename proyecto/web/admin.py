from django.contrib import admin

from . import models

admin.site.register([
    models.Perfil, models.Paciente, models.IntentoLogin, models.AuditoriaAcceso, models.Documento,
    models.RegistroRecuperacion, models.RegistroSintomas, models.Dispositivo, models.Lectura,
    models.Anomalia, models.Alerta, models.Recomendacion, models.PlanTratamiento,
])
