"""Pruebas de extremo a extremo. Requieren el servidor en marcha con datos demo:
    python manage.py cargar_demo && python manage.py runserver
    pytest e2e
"""
import os
import re

import pytest
from playwright.sync_api import expect
from conftest import BASE_URL, entrar


def test_portada(page):
    page.goto(BASE_URL + '/')
    expect(page.get_by_role('heading', level=1)).to_contain_text('vigilados')
    expect(page.get_by_role('link', name='Crear cuenta de paciente')).to_be_visible()


def test_login_incorrecto(page):
    entrar(page, 'paciente_demo', 'mala-clave')
    expect(page.get_by_role('alert')).to_contain_text('incorrectos')


def test_login_paciente_ve_su_panel(como_paciente):
    p = como_paciente
    expect(p).to_have_url(re.compile(r'/pacientes/\d+/'))
    expect(p.get_by_role('heading', name='Mi salud')).to_be_visible()
    expect(p.get_by_text('Frecuencia cardiaca').first).to_be_visible()


def test_simular_lectura_anomala_genera_alerta(como_paciente):
    p = como_paciente
    p.get_by_role('button', name='Lectura anómala').click()
    expect(p.locator('.aviso').first).to_be_visible()
    p.get_by_role('link', name='Alertas').first.click()
    expect(p.locator('.alerta').first).to_be_visible()


def test_grafica_y_pestanas(como_paciente):
    p = como_paciente
    p.get_by_role('tab', name='Frecuencia').click()
    expect(p.locator('.grafica svg')).to_be_visible()
    p.get_by_role('tab', name='Oxígeno').click()
    expect(p.get_by_role('tab', name='Oxígeno')).to_have_attribute('aria-selected', 'true')
    p.get_by_role('link', name='30 días').click()
    expect(p).to_have_url(re.compile(r'dias=30'))


def test_historial_paginado(como_paciente):
    p = como_paciente
    p.get_by_role('link', name='Historial').first.click()
    expect(p.locator('table.tabla')).to_be_visible()


def test_formulario_recuperacion(como_paciente):
    p = como_paciente
    p.goto(BASE_URL + '/recuperacion/nueva/')
    p.fill('#id_nivel_dolor', '4')
    p.fill('#id_nivel_fatiga', '5')
    p.fill('#id_horas_sueno', '7')
    p.get_by_role('button', name='Guardar').click()
    expect(p.locator('.aviso')).to_be_visible()


def test_medico_ve_pacientes_y_atiende_alertas(como_medico):
    p = como_medico
    expect(p.get_by_role('heading', name='Pacientes')).to_be_visible()
    p.get_by_role('link', name='Alertas').first.click()
    boton = p.get_by_role('button', name='Marcar como atendida').first
    if boton.count():
        boton.click()
        expect(p.locator('.aviso').first).to_be_visible()


def test_paciente_no_entra_a_administracion(como_paciente):
    r = como_paciente.goto(BASE_URL + '/administracion/usuarios/')
    assert r.status == 403


@pytest.mark.skipif(not os.environ.get('E2E_BLOQUEO'), reason='bloquea la IP 15 min; actívalo con E2E_BLOQUEO=1')
def test_bloqueo_tras_intentos_fallidos(page):
    for _ in range(6):
        entrar(page, 'usuario_inexistente_e2e', 'x')
    expect(page.get_by_role('alert')).to_contain_text('Demasiados intentos')


def test_menu_movil(browser, base_url):
    ctx = browser.new_context(viewport={'width': 390, 'height': 800})
    p = ctx.new_page()
    entrar(p, 'paciente_demo')
    p.get_by_role('button', name='Menú').click()
    expect(p.locator('#nav-principal')).to_be_visible()
    assert p.evaluate('document.documentElement.scrollWidth <= document.documentElement.clientWidth')
    ctx.close()
