"""`manage.py editar_video <ruta> [--sin-subtitulos]`: corta silencios, pasa a 9:16 y subtitula un video."""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.marketing import entrega, video
from apps.marketing.models import VideoEditado


class Command(BaseCommand):
    help = "Edita un video local (sin Drive). El resultado queda en MEDIA_ROOT/video/<id>/."

    def add_arguments(self, parser):
        parser.add_argument("rutas", nargs="+", help="archivos de video")
        parser.add_argument("--sin-subtitulos", action="store_true", help="solo cortes y encuadre, sin Whisper; queda al lado del original")

    def handle(self, *args, rutas, sin_subtitulos, **opts):
        fallidos = 0
        for r in rutas:
            ruta = Path(r)
            if not ruta.is_file():
                raise CommandError(f"no existe: {ruta}")
            if sin_subtitulos:
                try:
                    res = video.editar(ruta, ruta.parent / f"{ruta.stem}-editado", subtitulos=False)
                except video.VideoError as exc:
                    fallidos += 1
                    self.stderr.write(f"✗ {ruta.name}: {exc}")
                    continue
                self.stdout.write(f"✓ {ruta.name}: {res.duracion_original:.1f}s → {res.duracion_final:.1f}s · {res.editado}")
                continue
            v = entrega.editar_archivo(ruta)
            if v.estado != VideoEditado.Estado.LISTO:
                fallidos += 1
                self.stderr.write(f"✗ {ruta.name}: {v.error}")
                continue
            self.stdout.write(f"✓ {ruta.name}: {v.duracion_original_s}s → {v.duracion_final_s}s · {', '.join(v.archivos)}")
            if v.caption:
                self.stdout.write(f"Caption:\n{v.caption}\n")
        if fallidos:
            raise CommandError(f"{fallidos} video(s) fallaron")
