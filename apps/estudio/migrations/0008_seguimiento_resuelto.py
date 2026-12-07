from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("estudio", "0007_monitor_web_seguimientos")]

    operations = [
        migrations.AddField(model_name="seguimiento", name="resuelto", field=models.BooleanField(default=False)),
    ]
