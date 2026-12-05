from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("consultas", "0002_consulta_instagram"),
    ]

    operations = [
        migrations.AlterField(
            model_name="consulta",
            name="estado",
            field=models.CharField(
                choices=[
                    ("nueva", "Nueva"),
                    ("procesando", "Procesando"),
                    ("plan_listo", "Plan listo"),
                    ("plan_fallido", "Plan fallido"),
                    ("contactada", "Contactada"),
                    ("descartada", "Descartada"),
                ],
                default="nueva",
                max_length=14,
            ),
        ),
        migrations.AddField(
            model_name="consulta",
            name="plan_titulo",
            field=models.CharField(blank=True, max_length=300),
        ),
        migrations.AddField(
            model_name="consulta",
            name="plan_markdown",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="consulta",
            name="procesando_desde",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="consulta",
            name="intentos",
            field=models.PositiveSmallIntegerField(default=0),
        ),
    ]
