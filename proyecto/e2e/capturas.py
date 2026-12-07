"""Genera capturas de las pantallas principales por rol (escritorio y móvil) en e2e/capturas/.
    python e2e/capturas.py
"""
import os
from playwright.sync_api import sync_playwright

BASE = os.environ.get('BASE_URL', 'http://127.0.0.1:8000')
CLAVE = os.environ.get('DEMO_PASSWORD', 'Demo-Zoevia-2026')
SALIDA = os.path.join(os.path.dirname(__file__), 'capturas')
PUBLICAS = [('portada', '/'), ('login', '/login/'), ('registro', '/registro/')]
POR_ROL = {
    'paciente_demo': [('panel', '/panel/'), ('alertas', '/alertas/'), ('dispositivos', '/dispositivos/'), ('cuenta', '/cuenta/')],
    'medico_demo': [('pacientes', '/panel/'), ('alertas', '/alertas/')],
}

os.makedirs(SALIDA, exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch()
    for etiqueta, ancho in (('escritorio', 1280), ('movil', 390)):
        ctx = b.new_context(viewport={'width': ancho, 'height': 800})
        pg = ctx.new_page()
        for nombre, ruta in PUBLICAS:
            pg.goto(BASE + ruta); pg.wait_for_timeout(1500)
            pg.screenshot(path=f'{SALIDA}/{nombre}_{etiqueta}.png', full_page=True)
        for usuario, paginas in POR_ROL.items():
            pg.goto(BASE + '/login/'); pg.fill('#usuario', usuario); pg.fill('#password', CLAVE)
            pg.get_by_role('button', name='Iniciar sesión').click(); pg.wait_for_load_state()
            for nombre, ruta in paginas:
                pg.goto(BASE + ruta); pg.wait_for_timeout(800)
                pg.screenshot(path=f'{SALIDA}/{usuario}_{nombre}_{etiqueta}.png', full_page=True)
            pg.goto(BASE + '/salir/')
        ctx.close()
    b.close()
print('Capturas en', SALIDA)
