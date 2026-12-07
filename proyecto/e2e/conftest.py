import os
import pytest

BASE_URL = os.environ.get('BASE_URL', 'http://127.0.0.1:8000')
CLAVE = os.environ.get('DEMO_PASSWORD', 'Demo-Zoevia-2026')


@pytest.fixture(scope='session')
def base_url():
    return BASE_URL


def entrar(page, usuario, clave=CLAVE):
    page.goto(BASE_URL + '/login/')
    page.fill('#usuario', usuario)
    page.fill('#password', clave)
    page.get_by_role('button', name='Iniciar sesión').click()


@pytest.fixture
def como_paciente(page):
    entrar(page, 'paciente_demo')
    return page


@pytest.fixture
def como_medico(page):
    entrar(page, 'medico_demo')
    return page
