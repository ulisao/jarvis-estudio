import pytest
from django.urls import reverse

from apps.estudio.models import Idea

pytestmark = pytest.mark.django_db
HX = {"HTTP_HX_REQUEST": "true"}


def test_lista_y_filtro_por_etiqueta(staff_client):
    Idea.objects.create(titulo="Sorteo", etiqueta="marketing")
    Idea.objects.create(titulo="Bot de turnos", etiqueta="producto")
    url = reverse("panel:ideas")
    html = staff_client.get(url).content.decode()
    assert "Sorteo" in html and "Bot de turnos" in html
    r = staff_client.get(url, {"etiqueta": "marketing"})
    assert [i.titulo for i in r.context["ideas"]] == ["Sorteo"]
    assert sorted(r.context["etiquetas"]) == ["marketing", "producto"]


def test_captura_rapida_htmx(staff_client):
    r = staff_client.post(reverse("panel:idea_crear"), {"titulo": "Newsletter", "etiqueta": "marketing"}, **HX)
    i = Idea.objects.get()
    assert (i.titulo, i.etiqueta) == ("Newsletter", "marketing")
    assert "Newsletter" in r.content.decode() and "<html" not in r.content.decode()


def test_captura_vacia_no_guarda(staff_client):
    r = staff_client.post(reverse("panel:idea_crear"), {"titulo": ""}, **HX)
    assert not Idea.objects.exists() and "obligatorio" in r.content.decode().lower()


def test_captura_con_filtro_activo_mantiene_el_filtro(staff_client):
    Idea.objects.create(titulo="Aaa", etiqueta="x")
    r = staff_client.post(reverse("panel:idea_crear"), {"titulo": "Bbb", "etiqueta": "y", "filtro": "x"}, **HX)
    html = r.content.decode()
    assert "Aaa" in html and "Bbb" not in html


def test_editar_y_borrar(staff_client):
    i = Idea.objects.create(titulo="A")
    url = reverse("panel:idea_editar", args=[i.pk])
    assert staff_client.get(url).status_code == 200
    r = staff_client.post(url, {"titulo": "B", "etiqueta": "t", "notas": "n"})
    i.refresh_from_db()
    assert r.status_code == 302 and (i.titulo, i.etiqueta, i.notas) == ("B", "t", "n")
    r = staff_client.post(reverse("panel:idea_borrar", args=[i.pk]), **HX)
    assert not Idea.objects.exists() and r["HX-Redirect"] == reverse("panel:ideas")


def test_etiquetas_del_filtro_sin_repetidas(staff_client):
    Idea.objects.create(titulo="Uno", etiqueta="web")
    Idea.objects.create(titulo="Dos", etiqueta="web")
    Idea.objects.create(titulo="Tres", etiqueta="bot")
    r = staff_client.get(reverse("panel:ideas"))
    assert r.context["etiquetas"] == ["bot", "web"]
