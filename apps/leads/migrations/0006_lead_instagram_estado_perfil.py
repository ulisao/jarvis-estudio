"""Instagram automático (leads-ig): estado del Instagram y lo que se vio del perfil.

Los leads que ya tenían usuario lo cargó Ulises a mano con `/ig`: quedan `confirmado`. Sin
`instagram_perfil["actualizado"]` el Instagram automático igual los vuelve a leer (sin validar)
para traer la bio y las fotos.
"""

from django.db import migrations, models


def confirmar_los_cargados_a_mano(apps, schema_editor):
    Lead = apps.get_model("leads", "Lead")
    Lead.objects.exclude(instagram="").update(instagram_estado="confirmado")


class Migration(migrations.Migration):
    dependencies = [("leads", "0005_ajustar_rubros_searchtargets")]

    operations = [
        migrations.AddField(
            model_name="lead",
            name="instagram_estado",
            field=models.CharField(
                blank=True,
                choices=[
                    ("", "Sin buscar"),
                    ("confirmado", "Confirmado"),
                    ("dudoso", "Dudoso"),
                    ("no_encontrado", "No encontrado"),
                ],
                default="",
                max_length=15,
                verbose_name="estado del Instagram",
            ),
        ),
        migrations.AddField(
            model_name="lead",
            name="instagram_perfil",
            field=models.JSONField(blank=True, default=dict, verbose_name="perfil de Instagram"),
        ),
        migrations.RunPython(confirmar_los_cargados_a_mano, migrations.RunPython.noop),
    ]
