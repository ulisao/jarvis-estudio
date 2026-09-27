"""Semilla de `SearchTarget` (1.D2): Marcos Juárez + 5 vecinas × 8 rubros = 48."""

from django.db import migrations

LOCALIDADES = [
    "Marcos Juárez, Córdoba",
    "Leones, Córdoba",
    "General Roca, Córdoba",
    "Monte Buey, Córdoba",
    "Saira, Córdoba",
    "Camilo Aldao, Córdoba",
]
RUBROS = [
    "gastronomía",
    "ropa",
    "ferretería",
    "estética",
    "veterinaria",
    "inmobiliaria",
    "gimnasio",
    "taller mecánico",
]


def seed(apps, schema_editor):
    SearchTarget = apps.get_model("leads", "SearchTarget")
    for localidad in LOCALIDADES:
        for rubro in RUBROS:
            SearchTarget.objects.get_or_create(rubro=rubro, localidad=localidad, defaults={"activo": True})


def unseed(apps, schema_editor):
    SearchTarget = apps.get_model("leads", "SearchTarget")
    SearchTarget.objects.filter(rubro__in=RUBROS, localidad__in=LOCALIDADES).delete()


class Migration(migrations.Migration):
    dependencies = [("leads", "0002_searchtarget")]

    operations = [migrations.RunPython(seed, unseed)]
