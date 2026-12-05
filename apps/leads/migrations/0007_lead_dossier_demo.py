from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("leads", "0006_lead_instagram_estado_perfil")]

    operations = [
        migrations.AddField(
            model_name="lead",
            name="dossier",
            field=models.JSONField(blank=True, default=dict, verbose_name="dossier (IA)"),
        ),
        migrations.AddField(
            model_name="lead",
            name="demo",
            field=models.JSONField(blank=True, default=dict, verbose_name="demo"),
        ),
    ]
