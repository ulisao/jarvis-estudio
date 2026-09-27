"""Prueba de punta a punta de la voz local: tts (Piper) -> .ogg -> stt (Whisper).

    docker compose up -d --build stt tts
    docker compose run --rm web python manage.py voice_selftest

Criterio 4.P4: un audio de ~30 s debe transcribirse en menos de 15 s (ratio <= 0.5).
Si no, poner WHISPER_MODEL=base en `.env` y reiniciar `stt`.
"""

import os
import time

from django.core.management.base import BaseCommand, CommandError

from apps.personal.voice import VoiceError, speak, transcribe_detail

# ~30 s de habla con Piper a velocidad normal.
SAMPLE_TEXT = (
    "Buen día, Ulises. Hoy es martes y tenés tres cosas en la agenda. "
    "A las diez hay una reunión con el cliente de la inmobiliaria para revisar la propuesta de la página web. "
    "A las dieciocho tenés que entregar el trabajo práctico de Sistemas Operativos, "
    "así que conviene repasar el informe antes del mediodía. "
    "Además, quedaron dos llamadas pendientes de devolver: la del consultorio odontológico "
    "y la de la ferretería del centro. "
    "El gasto del mes en servicios de inteligencia artificial va en un dólar con veinte, "
    "muy por debajo del presupuesto. "
    "Recordá tomar agua y salir a caminar un rato a la tarde. "
    "Mañana a primera hora te paso el resumen de nuevo."
)

MAX_RATIO = 0.5  # 15 s para 30 s de audio


class Command(BaseCommand):
    help = "Genera un audio con tts, lo transcribe con stt y mide el tiempo."

    def add_arguments(self, parser):
        parser.add_argument("--text", default=SAMPLE_TEXT, help="Texto a sintetizar.")
        parser.add_argument("--keep", action="store_true", help="No borrar el .ogg generado.")

    def handle(self, *args, **opts):
        try:
            t0 = time.perf_counter()
            ogg = speak(opts["text"])
            tts_s = time.perf_counter() - t0

            t1 = time.perf_counter()
            result = transcribe_detail(ogg)
            stt_s = time.perf_counter() - t1
        except VoiceError as exc:
            raise CommandError(str(exc)) from exc

        duration = float(result.get("duration") or 0)
        server_s = float(result.get("elapsed") or stt_s)
        ratio = server_s / duration if duration else float("inf")

        out = self.stdout
        out.write(f"ogg: {ogg} ({os.path.getsize(ogg)} bytes)")
        out.write(f"modelo stt: {result.get('model')}  idioma: {result.get('language')}")
        out.write(f"duración del audio: {duration:.1f} s")
        out.write(f"tts (Piper + ffmpeg): {tts_s:.1f} s")
        out.write(f"stt: {server_s:.1f} s en el servicio, {stt_s:.1f} s total  (ratio {ratio:.2f})")
        out.write(f"texto: {result.get('text')}")

        if not opts["keep"]:
            os.remove(ogg)

        if ratio <= MAX_RATIO:
            out.write(self.style.SUCCESS(f"OK: ratio {ratio:.2f} <= {MAX_RATIO}"))
        else:
            out.write(self.style.WARNING(
                f"LENTO: ratio {ratio:.2f} > {MAX_RATIO}. Poné WHISPER_MODEL=base en .env "
                "y `docker compose up -d stt`."
            ))
