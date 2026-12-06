"""`manage.py simular_semana`: corre en orden el flujo de un domingo + lunes, esperando cada paso.

Orden (el mismo que el beat, ver `CELERY_BEAT_SCHEDULE`):
  domingo: prospección → puntaje (batch + espera hasta cobrarlo) → métricas de Instagram →
           revisión semanal → radar de competencia
  lunes:   dossiers y demos → ideas de la semana → guiones de reels → piezas → plan de publicación → videos de Drive →
           carpeta de Drive de la semana → seguimiento de leads → brief del día

Cada tarea corre acá mismo (no en la cola), así el paso siguiente arranca cuando termina el anterior.
Todo lo que cada tarea manda a Telegram o guarda en el panel sale igual que en una semana normal, y
gasta lo mismo (Apify + Anthropic, con los topes de `core.costs`). Al final avisa por Telegram.
`--desde <paso>` retoma desde un paso; `--saltear a,b` saltea pasos.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core.contracts import registry


@dataclass(frozen=True)
class Paso:
    nombre: str
    tarea: str
    descripcion: str


PASOS = [
    Paso("prospeccion", "apps.leads.tasks.prospect_weekly", "Prospección de leads (Apify)"),
    Paso("puntaje", "apps.llm.tasks.score_pending", "Puntaje de leads (batch de Haiku)"),
    Paso("metricas", "apps.marketing.tasks.sincronizar_metricas_ig", "Métricas de Instagram"),
    Paso("revision", "apps.estudio.tasks.revision_semanal", "Revisión semanal"),
    Paso("radar", "apps.marketing.tasks.radar_semanal", "Radar de competencia + brief"),
    Paso("dossiers", "apps.leads.tasks.dossiers_semanales", "Dossiers y demos"),
    Paso("ideas", "apps.marketing.tasks.proponer_ideas_semanales", "Ideas de la semana"),
    Paso("guiones", "apps.marketing.tasks.guiones_reels_semana", "Guiones de reels hablados (Sonnet)"),
    Paso("piezas", "apps.marketing.tasks.generar_piezas_semana", "Piezas renderizadas desde el banco de ideas"),
    Paso("plan", "apps.marketing.tasks.plan_semanal", "Plan de publicación (días, horas y formato)"),
    Paso("videos", "apps.marketing.tasks.procesar_videos_entrada", "Videos crudos de Drive → Entrada"),
    Paso("entrega", "apps.marketing.tasks.entrega_semanal", "Carpeta de Drive de la semana"),
    Paso("seguimiento", "apps.estudio.tasks.seguimiento_leads", "Seguimiento de leads"),
    Paso("brief", "apps.bot.tasks.daily_brief", "Brief del día"),
]
NOMBRES = [p.nombre for p in PASOS]


def _tarea(nombre: str):
    from celery import current_app

    current_app.loader.import_default_modules()
    try:
        return current_app.tasks[nombre]
    except KeyError:
        raise CommandError(f"no encuentro la tarea {nombre}") from None


class Command(BaseCommand):
    help = "Corre en orden el flujo de un domingo + lunes (leads, marketing, revisión), esperando cada paso."

    def add_arguments(self, parser):
        parser.add_argument("--desde", choices=NOMBRES, help="retomar desde este paso")
        parser.add_argument("--saltear", default="", help=f"pasos a saltear, separados por coma ({', '.join(NOMBRES)})")
        parser.add_argument("--espera-max", type=int, default=180, help="minutos máximos esperando el puntaje (default 180)")
        parser.add_argument("--cada", type=int, default=60, help="segundos entre chequeos del puntaje (default 60)")

    def _log(self, texto: str) -> None:
        self.stdout.write(f"[{timezone.localtime():%H:%M:%S}] {texto}")
        self.stdout.flush()

    def handle(self, *args, desde=None, saltear="", espera_max=180, cada=60, **opts):
        salteados = {s.strip() for s in saltear.split(",") if s.strip()}
        if desconocidos := salteados - set(NOMBRES):
            raise CommandError(f"pasos desconocidos: {', '.join(sorted(desconocidos))}")
        pasos = PASOS[NOMBRES.index(desde):] if desde else PASOS
        resumen: list[str] = []
        inicio = time.monotonic()
        for paso in pasos:
            if paso.nombre in salteados:
                self._log(f"— {paso.descripcion}: salteado")
                continue
            self._log(f"▶ {paso.descripcion}…")
            t0 = time.monotonic()
            res = _tarea(paso.tarea).apply()
            if not res.successful():
                resumen.append(f"❌ {paso.descripcion}: falló")
                self._log(f"✖ {paso.descripcion} falló: {res.result!r}")
                continue
            self._log(f"✔ {paso.descripcion} ({(time.monotonic() - t0) / 60:.1f} min): {res.result!r}")
            resumen.append(f"✅ {paso.descripcion}")
            if paso.nombre == "puntaje" and res.result:
                resumen[-1] += self._esperar_puntaje(espera_max, cada)
        total = (time.monotonic() - inicio) / 60
        texto = "🧪 Simulación de semana terminada ({:.0f} min)\n\n{}".format(total, "\n".join(resumen))
        self._log(texto)
        try:
            registry.get_notifier().send(texto)
        except Exception as exc:  # el resumen ya salió por consola
            self._log(f"(no pude avisar por Telegram: {exc})")

    def _esperar_puntaje(self, espera_max: int, cada: int) -> str:
        """Cobra el batch cada `cada` segundos hasta que no quede ninguno abierto (o se pase el tiempo)."""
        from apps.llm.models import ScoreBatch

        cobrar = _tarea("apps.llm.tasks.collect_scores")
        limite = time.monotonic() + espera_max * 60
        while True:
            res = cobrar.apply()
            abiertos = ScoreBatch.objects.filter(status=ScoreBatch.Status.ABIERTO).count()
            self._log(f"  puntaje: {res.result!r}; batches abiertos: {abiertos}")
            if not abiertos:
                return " (puntajes cobrados)"
            if time.monotonic() >= limite:
                self._log("  puntaje: se pasó la espera; sigo igual (el beat lo cobra después)")
                return " (sin cobrar todavía: lo cobra el beat)"
            time.sleep(cada)
