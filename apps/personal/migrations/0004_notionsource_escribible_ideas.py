"""4.P3: `NotionSource.escribible` y la base "Ideas" (sin id e inactiva, como la semilla de 4.P1).

Admiten escritura: Ideas, Compromisos y agenda, Académico.
"""

from django.db import migrations, models

ESCRIBIBLES = ["Ideas", "Compromisos y agenda", "Académico"]


def seed(apps, schema_editor):
    NotionSource = apps.get_model("personal", "NotionSource")
    NotionSource.objects.get_or_create(nombre="Ideas", defaults={"orden": 5, "activo": False, "prop_estado": ""})
    NotionSource.objects.filter(nombre__in=ESCRIBIBLES).update(escribible=True)


def unseed(apps, schema_editor):
    NotionSource = apps.get_model("personal", "NotionSource")
    NotionSource.objects.filter(nombre="Ideas", database_id="").delete()


class Migration(migrations.Migration):
    dependencies = [("personal", "0003_googlecredential")]
    operations = [
        migrations.AddField(
            model_name="notionsource",
            name="escribible",
            field=models.BooleanField(
                default=False,
                help_text="Jarvis puede crear páginas en esta base (4.P3: Ideas, Compromisos y agenda, Académico). "
                'Solo crea: nunca edita ni borra. Para escribir alcanza con el id; "activo" es para leerla en el brief.',
            ),
        ),
        migrations.RunPython(seed, unseed),
    ]
