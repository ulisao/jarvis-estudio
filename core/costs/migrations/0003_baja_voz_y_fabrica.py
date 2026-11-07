"""Baja de la voz (apps.voice, Vapi) y de la Fábrica (apps.factory) en una sola migración.

Las dos apps se borraron del código. Sus tablas siguen en las bases que ya las crearon (el VPS),
así que esta migración las elimina sin necesitar dos deploys:

- `DROP TABLE IF EXISTS` (Postgres y SQLite): idempotente; en una base nueva no hace nada.
- Borra las filas huérfanas de `django_migrations`, `django_admin_log`, `auth_permission` y
  `django_content_type` de los app labels `voice` y `factory`.
- No es reversible (reverse noop): los datos de llamadas y borradores se pierden a propósito.

Las filas históricas de `ApiCost` con proveedor `vapi` se conservan: la opción sigue en el
modelo, con la etiqueta "Vapi (histórico)".
"""

from django.db import migrations, models

APP_LABELS = ("voice", "factory")
TABLAS = ("voice_call", "voice_vapiassistant", "factory_deliverable")


def borrar_filas_huerfanas(apps, schema_editor):
    ContentType = apps.get_model("contenttypes", "ContentType")
    Permission = apps.get_model("auth", "Permission")
    LogEntry = apps.get_model("admin", "LogEntry")
    tipos = ContentType.objects.filter(app_label__in=APP_LABELS)
    LogEntry.objects.filter(content_type__in=tipos).delete()
    Permission.objects.filter(content_type__in=tipos).delete()
    tipos.delete()


class Migration(migrations.Migration):

    dependencies = [
        ("costs", "0002_alter_apicost_proveedor"),
        ("contenttypes", "0002_remove_content_type_name"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("admin", "0003_logentry_add_action_flag_choices"),
    ]

    operations = [
        migrations.AlterField(
            model_name="apicost",
            name="proveedor",
            field=models.CharField(
                choices=[
                    ("anthropic", "Anthropic"),
                    ("google_places", "Google Places"),
                    ("vapi", "Vapi (histórico)"),
                    ("apify", "Apify"),
                ],
                db_index=True,
                max_length=32,
            ),
        ),
        *[migrations.RunSQL(f"DROP TABLE IF EXISTS {t}", reverse_sql=migrations.RunSQL.noop) for t in TABLAS],
        migrations.RunPython(borrar_filas_huerfanas, migrations.RunPython.noop),
        migrations.RunSQL(
            "DELETE FROM django_migrations WHERE app IN ('voice', 'factory')",
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
