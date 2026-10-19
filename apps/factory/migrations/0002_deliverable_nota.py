from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('factory', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='deliverable',
            name='nota',
            field=models.TextField(blank=True, help_text='Aviso que no es un error (ej. la landing a medida falló y se armó con la plantilla de respaldo).'),
        ),
    ]
