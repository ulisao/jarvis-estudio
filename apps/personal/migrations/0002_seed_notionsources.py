"""Semilla de las 4 bases iniciales de "Mi Vida - Jarvis" (4.P1).

Quedan sin `database_id` e inactivas: Ulises pega el id (o la URL) en el admin y las activa.
"""

from django.db import migrations

SEED = [
    ("Académico", 1),
    ("Compromisos y agenda", 2),
    ("Trabajo", 3),
    ("Rutina y hábitos", 4),
]


def seed(apps, schema_editor):
    NotionSource = apps.get_model("personal", "NotionSource")
    for nombre, orden in SEED:
        NotionSource.objects.get_or_create(nombre=nombre, defaults={"orden": orden, "activo": False})


def unseed(apps, schema_editor):
    NotionSource = apps.get_model("personal", "NotionSource")
    NotionSource.objects.filter(nombre__in=[n for n, _ in SEED], database_id="").delete()


class Migration(migrations.Migration):
    dependencies = [("personal", "0001_initial")]
    operations = [migrations.RunPython(seed, unseed)]
