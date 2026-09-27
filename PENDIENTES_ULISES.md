# Pendientes para Ulises

Todo lo que los agentes no pueden hacer solos: claves reales, OAuth, pruebas con el
celular, revisiones y aprobaciones. Lo mantiene el Despachante.

## Urgente

_(nada por ahora)_

## Claves y cuentas

### [0.1] Preparar el `.env` de producción y el superusuario
- Por qué: el esqueleto corre sin `.env` (modo dev), pero en el homelab tiene que ir con settings de prod.
- Pasos:
  1. `cp .env.example .env`
  2. En `.env`: `DJANGO_SETTINGS_MODULE=core.settings.prod`, un `POSTGRES_PASSWORD` propio (antes del primer `up`) y `DJANGO_SECRET_KEY` generado con
     `docker compose run --rm --no-deps web python -c "from django.core.management.utils import get_random_secret_key as g;print(g())"`
  3. `docker compose up -d` y `docker compose run --rm web python manage.py createsuperuser`
  4. Cuando exista el túnel (0.4): ajustar `DJANGO_ALLOWED_HOSTS` y `PUBLIC_BASE_URL`.
- Cómo saber que anduvo: entrás a `http://127.0.0.1:8000/admin/` con tu usuario.
- Desbloquea: nada (los agentes siguen con mocks).

## Revisiones y checkpoints

## Pruebas reales
