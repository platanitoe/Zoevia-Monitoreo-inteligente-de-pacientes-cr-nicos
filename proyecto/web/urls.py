from django.urls import path

from . import views

urlpatterns = [
    path('', views.inicio, name='inicio'),
    path('registro/', views.registro, name='registro'),
    path('login/', views.login, name='login'),
    path('salir/', views.salir, name='salir'),
    path('panel/', views.panel, name='panel'),

    path('cuenta/', views.cuenta, name='cuenta'),

    # Paciente
    path('pacientes/<int:pk>/', views.paciente_detalle, name='paciente_detalle'),
    path('pacientes/<int:pk>/historial/', views.historial, name='historial'),
    path('pacientes/<int:pk>/lectura/', views.lectura_nueva, name='lectura_nueva'),
    path('recuperacion/nueva/', views.recuperacion_nueva, name='recuperacion_nueva'),
    path('sintomas/nuevo/', views.sintomas_nuevo, name='sintomas_nuevo'),
    path('demo/simular/', views.simular_lectura, name='simular_lectura'),

    # Documentos (RF1)
    path('pacientes/<int:pk>/documentos/', views.documentos, name='documentos'),
    path('pacientes/<int:pk>/documentos/subir/', views.documento_subir, name='documento_subir'),
    path('documentos/<int:pk>/descargar/', views.documento_descargar, name='documento_descargar'),

    # Dispositivos y API de wearables
    path('dispositivos/', views.dispositivos, name='dispositivos'),
    path('dispositivos/nuevo/', views.dispositivo_nuevo, name='dispositivo_nuevo'),
    path('dispositivos/<int:pk>/estado/', views.dispositivo_estado, name='dispositivo_estado'),
    path('api/sincronizar/', views.api_sincronizar, name='api_sincronizar'),

    # Alertas, plan y exportación
    path('alertas/', views.alertas, name='alertas'),
    path('alertas/<int:pk>/atender/', views.alerta_atender, name='alerta_atender'),
    path('pacientes/<int:pk>/plan/', views.plan_nuevo, name='plan_nuevo'),
    path('pacientes/<int:pk>/exportar/<str:formato>/', views.exportar, name='exportar'),

    # Administración
    path('administracion/usuarios/', views.usuarios, name='usuarios'),
    path('administracion/usuarios/nuevo/', views.usuario_nuevo, name='usuario_nuevo'),
    path('administracion/usuarios/<int:pk>/activar/', views.usuario_activar, name='usuario_activar'),
    path('administracion/pacientes/', views.pacientes_admin, name='pacientes_admin'),
    path('administracion/pacientes/<int:pk>/equipo/', views.equipo, name='equipo'),
    path('administracion/intentos-login/', views.intentos_login, name='intentos_login'),
    path('administracion/auditoria/', views.auditoria, name='auditoria'),
]
