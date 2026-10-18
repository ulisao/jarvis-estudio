"""Ajuste de rubros de `SearchTarget`: se desactivan 4 rubros viejos y se suman 7 nuevos.

Los viejos se desactivan (no se borran) para conservar `last_run_at` y poder
prenderlos de nuevo desde el admin.
"""

from django.db import migrations

LOCALIDADES = [
    "Marcos Juárez, Córdoba",
    "Leones, Córdoba",
    "General Roca, Córdoba",
    "Monte Buey, Córdoba",
    "Saira, Córdoba",
    "Camilo Aldao, Córdoba",
]
RUBROS_VIEJOS = ["ferretería", "estética", "veterinaria", "taller mecánico"]
RUBROS_NUEVOS = [
    "cosméticos",
    "estudio de abogados",
    "estudio de arquitectura",
    "bazar",
    "suplementos deportivos",
    "regalería",
    "mueblería",
]


def ajustar(apps, schema_editor):
    SearchTarget = apps.get_model("leads", "SearchTarget")
    SearchTarget.objects.filter(rubro__in=RUBROS_VIEJOS, localidad__in=LOCALIDADES).update(activo=False)
    for localidad in LOCALIDADES:
        for rubro in RUBROS_NUEVOS:
            SearchTarget.objects.get_or_create(rubro=rubro, localidad=localidad, defaults={"activo": True})


def revertir(apps, schema_editor):
    SearchTarget = apps.get_model("leads", "SearchTarget")
    SearchTarget.objects.filter(rubro__in=RUBROS_NUEVOS, localidad__in=LOCALIDADES).delete()
    SearchTarget.objects.filter(rubro__in=RUBROS_VIEJOS, localidad__in=LOCALIDADES).update(activo=True)


class Migration(migrations.Migration):
    dependencies = [("leads", "0004_lead_instagram_brand_profile")]

    operations = [migrations.RunPython(ajustar, revertir)]
