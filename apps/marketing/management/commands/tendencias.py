"""`manage.py tendencias [--hashtags a,b]`: busca ya los virales del nicho y los sonidos en tendencia."""

from django.core.management.base import BaseCommand, CommandError

from apps.marketing import tendencias
from core.contracts import BudgetExceeded


class Command(BaseCommand):
    help = "Lee con Apify los reels y posts que explotan en los hashtags del rubro (gasta Apify, ~USD 0,16)."

    def add_arguments(self, parser):
        parser.add_argument("--hashtags", default="", help="usar estos en vez de TENDENCIAS_HASHTAGS")

    def handle(self, *args, hashtags, **opts):
        if hashtags:
            from django.conf import settings

            settings.TENDENCIAS_HASHTAGS = hashtags
        try:
            n = tendencias.leer()
        except (tendencias.TendenciasError, BudgetExceeded) as exc:
            raise CommandError(str(exc)) from None
        self.stdout.write(f"{n['reels']} reels, {n['posts']} posts y {n['sonidos']} sonidos guardados.")
        v = tendencias.vigentes()
        for r in v.get("reels", [])[:5]:
            self.stdout.write(f"🎬 {r['por_dia']}/día {r['cuenta']} {r['url']}")
        for p in v.get("posts", [])[:5]:
            self.stdout.write(f"🖼️ {p['por_dia']}/día {p['cuenta']} {p['url']}")
        for s in v.get("sonidos", []):
            self.stdout.write(f"♪ {s['cancion']} — {s['artista']} ({s['reels_virales_que_lo_usan']} reels)")
