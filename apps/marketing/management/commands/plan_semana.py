"""`manage.py plan_semana [--ver] [--semana AAAA-MM-DD] [--sin-aviso]`: arma o muestra el plan de publicación."""

from datetime import date

from django.core.management.base import BaseCommand, CommandError

from apps.marketing import calendario, plan


class Command(BaseCommand):
    help = "Plan de la semana: qué días, a qué hora y en qué formato publicar (rehace los lugares sugeridos)."

    def add_arguments(self, parser):
        parser.add_argument("--ver", action="store_true", help="solo mostrar el plan guardado, sin rehacerlo")
        parser.add_argument("--semana", help="lunes de la semana (AAAA-MM-DD); default: esta (o la próxima si es finde)")
        parser.add_argument("--sin-aviso", action="store_true", help="no mandar el plan por Telegram")
        parser.add_argument("--horarios", action="store_true", help="mostrar la tabla de puntajes por día y hora")

    def handle(self, *args, ver, semana, sin_aviso, horarios, **opts):
        try:
            lunes = date.fromisoformat(semana) if semana else plan.semana_a_planificar()
        except ValueError:
            raise CommandError("--semana tiene que ser AAAA-MM-DD") from None
        if lunes.weekday() != 0:
            raise CommandError("--semana tiene que ser un lunes")
        if not ver:
            plan.generar_plan(lunes, avisar=not sin_aviso)
        self.stdout.write(plan.texto_telegram(lunes))
        if horarios:
            tabla = calendario.puntajes()
            self.stdout.write("\n" + " " * 11 + "".join(f"{f:>6}h" for f in calendario.FRANJAS))
            for d, nombre in enumerate(calendario.DIAS):
                fila = "".join(f"{tabla[(d, f)]['puntaje']:>7.2f}" for f in calendario.FRANJAS)
                self.stdout.write(f"{nombre:<11}{fila}")
