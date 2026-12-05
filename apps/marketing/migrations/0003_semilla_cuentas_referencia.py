"""Competencia directa encontrada el 2026-12-05 (estudios de Córdoba y agencias que pelean Marcos Juárez)."""

from django.db import migrations

CUENTAS = [
    ("estudiomaemukki", "Estudio Maemukki", "Córdoba. Webs, pedidos por WhatsApp, automatizaciones; publica precios."),
    ("valentinogalfre", "galfredev (Valentino Galfre)", "Río Tercero. Un fundador: gestión, ARCA, Mercado Pago, IA."),
    ("riocuartodigital", "Río Cuarto Digital", "Río Cuarto. Webs, software de gestión, redes."),
    ("codecavear", "codeCave", "Córdoba. Equipo de 5: webs, apps, chatbots con IA."),
    ("estudio.alba.ar", "Estudio Alba", "Córdoba. Marca, UX/UI y desarrollo; referente estético."),
    ("tradewebargentina", "TradeWeb", "Agencia con página SEO para Marcos Juárez."),
    ("neowyze.tech", "Neowyze", "Agencia con página SEO para Marcos Juárez."),
    ("bigmedia.ar", "BIGMEDIA", "Bahía Blanca. Página SEO para Marcos Juárez."),
]


def cargar(apps, schema_editor):
    Cuenta = apps.get_model("marketing", "CuentaReferencia")
    for usuario, nombre, notas in CUENTAS:
        Cuenta.objects.get_or_create(usuario=usuario, defaults={"nombre": nombre, "notas": notas, "tipo": "competencia"})


def sacar(apps, schema_editor):
    apps.get_model("marketing", "CuentaReferencia").objects.filter(usuario__in=[c[0] for c in CUENTAS]).delete()


class Migration(migrations.Migration):
    dependencies = [("marketing", "0002_radar_metricas_ig")]
    operations = [migrations.RunPython(cargar, sacar)]
