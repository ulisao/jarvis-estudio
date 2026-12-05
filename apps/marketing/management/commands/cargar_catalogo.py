"""Carga el catálogo de piezas ya producidas como PiezaContenido (idempotente).

Uso: ``python manage.py cargar_catalogo [--archivo ruta.json ...]``. Sin
``--archivo`` carga los dos catálogos de ``apps/marketing/catalogo/``.
La clave estable de cada pieza es ``clave_catalogo``. En una re-ejecución solo
se actualizan los campos de texto: nunca se pisan métricas ni estado.
"""

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.estudio.models import PiezaContenido
from apps.marketing.contexto import FORMATO_EXCLUIDO

CATALOGO_DIR = Path(__file__).resolve().parents[2] / "catalogo"
ARCHIVOS_DEFAULT = ("plan_nov_dic_2026.json", "redes_30_dias.json")
CAMPOS_TEXTO = ("idea", "texto", "cta", "tema")
CAMPOS_CREACION = ("formato", "pilar", "objetivo", "es_demo", "fecha", "semana")


class Command(BaseCommand):
    help = "Carga (upsert idempotente) las piezas del catálogo como PiezaContenido programadas."

    def add_arguments(self, parser):
        parser.add_argument(
            "--archivo",
            action="append",
            help="JSON de catálogo a cargar (repetible). Por defecto, los dos de apps/marketing/catalogo/.",
        )

    def handle(self, *args, **opts):
        archivos = [Path(a) for a in opts["archivo"]] if opts["archivo"] else [
            CATALOGO_DIR / n for n in ARCHIVOS_DEFAULT
        ]
        creadas = actualizadas = sin_cambios = omitidas = 0
        for archivo in archivos:
            try:
                entradas = json.loads(archivo.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise CommandError(f"No se pudo leer {archivo}: {exc}") from exc
            for e in entradas:
                if e.get("formato") == FORMATO_EXCLUIDO:  # el agente no trabaja con reels
                    omitidas += 1
                    continue
                pieza = PiezaContenido.objects.filter(clave_catalogo=e["clave"]).first()
                if pieza is None:
                    datos = {c: e[c] for c in (*CAMPOS_TEXTO, *CAMPOS_CREACION)}
                    PiezaContenido.objects.create(
                        clave_catalogo=e["clave"], estado=PiezaContenido.Estado.PROGRAMADO, **datos
                    )
                    creadas += 1
                    continue
                cambios = [c for c in CAMPOS_TEXTO if getattr(pieza, c) != e[c]]
                if cambios:
                    for c in cambios:
                        setattr(pieza, c, e[c])
                    pieza.save(update_fields=cambios)
                    actualizadas += 1
                else:
                    sin_cambios += 1
        self.stdout.write(
            f"Catálogo cargado: {creadas} creadas, {actualizadas} actualizadas, {sin_cambios} sin cambios."
            + (f" {omitidas} omitidas (reels)." if omitidas else "")
        )
