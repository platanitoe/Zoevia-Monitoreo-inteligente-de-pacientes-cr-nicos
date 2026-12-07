# Sistema experto de monitoreo de pacientes crónicos

Proyecto Django (app `web`) que implementa el sistema descrito en la documentación DDI:
captura de signos vitales (wearables y manual), **lógica difusa** para estimar el riesgo,
**Isolation Forest** para detectar anomalías y **alertas** a cuidadores y personal médico.

## Puesta en marcha

```bash
pip install -r requirements.txt

# Copia tu db.sqlite3 actual a esta carpeta (conserva a tus superusuarios elisa y maria)
python manage.py makemigrations web
python manage.py migrate

python manage.py cargar_demo        # opcional: médico, cuidador y paciente con 3 días de lecturas
python manage.py runserver
```

Usuarios demo (contraseña `Demo-Zoevia-2026`): `medico_demo`, `cuidador_demo`, `paciente_demo`.
Tus superusuarios existentes entran como **administrador** (gestionan cuentas, no ven datos clínicos).

Pruebas:

```bash
python -m unittest web.tests_experto -v    # motor experto (no necesita Django)
python manage.py test web                   # permisos, login, API y alertas
```

## Estructura

| Archivo | Qué hace |
|---|---|
| `web/experto/difuso.py` | Sistemas difusos Mamdani (riesgo clínico, recuperación muscular, adherencia). Solo numpy |
| `web/experto/anomalias.py` | Isolation Forest: modelo personalizado por paciente (≥30 lecturas) o modelo base |
| `web/experto/decision.py` | Combina difuso + ML → alerta `ninguna / amarilla / roja`; textos de recomendación |
| `web/servicio.py` | Une el motor con la base de datos, crea anomalías, alertas y notificaciones |
| `web/models.py` | Modelos del diagrama de clases |
| `web/views.py`, `web/urls.py` | Vistas por rol y API de wearables |
| `web/templates/` | Plantillas Bootstrap 5 |

## Referencia de frecuencia cardiaca

Los conjuntos difusos de FC siguen la referencia clínica en reposo para adultos:
bradicardia < 60, normocardia 60–100, taquicardia > 100 lpm. Cada conjunto se cruza con
grado 0.5 justo en 60 y en 100. La interfaz muestra la clasificación junto a cada lectura
y también aparece en el texto de las alertas. Una bradicardia o taquicardia aislada da riesgo
medio (≈50) y no genera alerta por sí sola; la genera si el modelo de ML la marca como atípica
o si se combina con otros signos alterados.

## Cómo decide una alerta

| Condición | Resultado |
|---|---|
| Riesgo difuso ≥ 80 | Alerta **roja** |
| Riesgo ≥ 65 **y** anomalía ML | Alerta **roja** |
| Riesgo ≥ 65 **o** anomalía ML | Alerta **amarilla** |
| Otro caso | Sin alerta |

Los destinatarios son el paciente, su médico y sus cuidadores. En desarrollo los correos se imprimen en la consola.

## Requerimientos → dónde están

| Requerimiento | Implementación |
|---|---|
| RF1 subir documentos | `documento_subir`, descarga protegida por permisos (no hay URL pública) |
| RF2 recuperación muscular | `recuperacion_nueva` + sistema difuso de recuperación |
| RF3 intentos fallidos de login | Modelo `IntentoLogin`, bloqueo tras 5 fallos en 15 min, vista para el administrador |
| RF8 síntomas y ánimo | `sintomas_nuevo` |
| RNF1 web | Django + Bootstrap 5 (responsive) |
| RNF2 seguridad y privacidad | Roles de mínimo privilegio, auditoría de accesos, sesión de 30 min, validación de contraseñas, archivos validados |
| RNF3 disponibilidad 99.5 % | Es de despliegue (servidor, monitoreo, respaldos); el código no lo garantiza por sí solo |
| RNF4 < 5 s | Cada respuesta de la API incluye `ms`; la prueba automática lo verifica |
| RNF5 formatos clínicos | Exportación **CSV** y **FHIR R4** (Bundle de Observation con códigos LOINC) |

## API para wearables

```bash
curl -X POST http://localhost:8000/api/sincronizar/ \
  -H "X-Device-Token: TOKEN_DEL_DISPOSITIVO" -H "Content-Type: application/json" \
  -d '{"fc": 78, "spo2": 97, "pas": 120}'
```

También acepta `{"lecturas": [ ... ]}` (hasta 100) con `fecha` ISO 8601 opcional.
El token se obtiene en **Dispositivos → Conectar dispositivo** (rol paciente).

## Interfaz y diseño

* CSS propio (`web/static/web/css/app.css`) sin Bootstrap ni Chart.js; la gráfica es SVG (`web/static/web/js/app.js`).
* Tipografía Atkinson Hyperlegible Next (Google Fonts, con tipos del sistema como respaldo).
* El estado clínico se comunica con **texto y forma** (círculo, triángulo, rombo), nunca solo con color.
* Respeta `prefers-reduced-motion`, tiene enlace "Saltar al contenido", foco visible y menú móvil.
* Rutas nuevas: `/cuenta/`, `/pacientes/<id>/historial/` y el filtro `?dias=1|7|30` en el expediente.

## Pruebas

```bash
python manage.py test web            # unitarias (motor experto, permisos, vistas)
pip install -r requirements-dev.txt
playwright install chromium
python manage.py cargar_demo
python manage.py runserver           # en otra terminal
pytest                               # pruebas e2e con Playwright (carpeta e2e/)
python e2e/capturas.py               # capturas por rol en e2e/capturas/
```

Variables opcionales: `BASE_URL` (por defecto `http://127.0.0.1:8000`), `DEMO_PASSWORD`, y `E2E_BLOQUEO=1`
para incluir la prueba de bloqueo de login (bloquea tu IP 15 minutos).

## Antes de usarlo con pacientes reales

* Los rangos y reglas difusas son **orientativos**: deben validarse con personal médico.
* El modelo base de ML se entrena con datos **sintéticos**; sustitúyelos por datos reales (p. ej. PhysioNet).
* La exportación FHIR es básica: valídala con un validador oficial de FHIR.
* Define `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0` y `DJANGO_ALLOWED_HOSTS` en producción, y usa HTTPS.
* `MODO_DEMO` (botones de lecturas simuladas) solo se activa con `DEBUG=True`.
* Esto es una herramienta de apoyo al seguimiento, no un dispositivo médico.
