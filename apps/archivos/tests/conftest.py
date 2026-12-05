import pytest
from django.contrib.auth import get_user_model

from apps.consultas.models import Consulta
from apps.estudio.models import PiezaContenido, Proyecto


@pytest.fixture
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.ADJUNTOS_MAX_MB = 1
    return tmp_path / "media"


@pytest.fixture
def staff_client(client, db):
    user = get_user_model().objects.create_user("ulises", password="x", is_staff=True)
    client.force_login(user)
    return client


@pytest.fixture
def user_client(client, db):
    user = get_user_model().objects.create_user("otro", password="x", is_staff=False)
    client.force_login(user)
    return client


@pytest.fixture
def pieza(db):
    return PiezaContenido.objects.create(idea="Carrusel uno", formato="carrusel")


@pytest.fixture
def proyecto(db):
    return Proyecto.objects.create(nombre="Web Kiosco")


@pytest.fixture
def consulta(db):
    return Consulta.objects.create(nombre="Marta", contacto="1")
