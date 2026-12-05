"""Logger de gunicorn que no deja en el access log lo sensible de las rutas `/tg/...`.

    gunicorn ... --access-logfile - --logger-class core.gunicorn_logger.MaskedLogger

`/tg/llamar/<teléfono>` (botón "Llamar" de Telegram) y la ruta vieja del webhook con el secreto
en el path (`/tg/<secreto>`) salen como `/tg/llamar/…` y `/tg/…`. El resto queda igual.
"""

from __future__ import annotations

from gunicorn.glogging import Logger


def enmascarar(path: str) -> str:
    """`/tg/llamar/+549...` -> `/tg/llamar/…`; `/tg/<secreto>` -> `/tg/…`; lo demás, igual."""
    if path.startswith("/tg/llamar/"):
        return "/tg/llamar/…"
    if path.startswith("/tg/") and not path.startswith("/tg/webhook/"):
        return "/tg/…"
    return path


class MaskedLogger(Logger):
    def atoms(self, resp, req, environ, request_time):
        atoms = super().atoms(resp, req, environ, request_time)
        raw = environ.get("RAW_URI") or ""
        path = environ.get("PATH_INFO") or ""
        if enmascarar(path) == path and enmascarar(raw) == raw:
            return atoms
        # La línea del request ("r"), la ruta ("U") y las copias del environ ("{raw_uri}e", ...).
        for key, value in atoms.items():
            if isinstance(value, str):
                for sensible in (raw, path):  # `raw` primero: trae la query
                    if sensible and sensible in value:
                        value = value.replace(sensible, enmascarar(sensible))
                atoms[key] = value
        atoms["q"] = ""
        if "{query_string}e" in atoms:
            atoms["{query_string}e"] = ""
        return atoms
