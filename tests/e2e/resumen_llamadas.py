"""Columnas automáticas de la planilla de las 20 llamadas reales (2.Q).

Lee `apps.voice.models.Call` (solo las reportadas) y los `ApiCost` de `vapi` de cada
una, y calcula: duración, costo (el de `ApiCost`; si falta, el del `Call`), costo por
minuto, promedios y si el costo queda debajo de USD 0,15/min (criterio de corte de la
Fase 2). No llama a ninguna API ni escribe nada.

Uso (en el homelab, con el stack levantado):

    docker compose exec -T web python manage.py shell < tests/e2e/resumen_llamadas.py
    # opcional: solo las últimas N (default 20) o desde una fecha (YYYY-MM-DD, Córdoba)
    docker compose exec -T -e RESUMEN_N=20 -e RESUMEN_DESDE=2026-10-01 web \
        python manage.py shell < tests/e2e/resumen_llamadas.py

Imprime una tabla, los totales y, al final, CSV con las columnas automáticas en el
orden de `planilla_llamadas_fase2.csv` (n, fecha, duración, costo Vapi, costo/min)
para pegarlas en la planilla. Las columnas humanas (quién, latencia percibida, errores
de comprensión, tools OK, notas) las completa Ulises:

- `latencia_percibida_1a5`: 1 = insoportable, 3 = se nota pero se banca, 5 = natural.
- `errores_comprension`: cantidad + un ejemplo, p. ej. `2: "Espiga" -> "espina"`.
- `tools_ok_s_n`: `s` si el aviso / la agenda llegaron bien a Telegram, si no `n`.
"""

import csv
import io
import os
from dataclasses import dataclass
from datetime import datetime, time
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Argentina/Cordoba")
LIMITE_USD_MIN = Decimal("0.15")
CENT = Decimal("0.0001")


@dataclass
class Fila:
    n: int
    fecha: datetime
    quien: str
    vapi_call_id: str
    duracion_seg: int
    costo_usd: Decimal

    @property
    def minutos(self) -> Decimal:
        return Decimal(self.duracion_seg) / 60

    @property
    def costo_min(self) -> Decimal | None:
        if not self.duracion_seg:
            return None
        return (self.costo_usd / self.minutos).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class Resumen:
    filas: list[Fila]
    total_seg: int
    total_usd: Decimal
    costo_min_promedio: Decimal | None  # total USD / total minutos (ponderado)
    costo_min_media_simple: Decimal | None  # media de los costo/min de cada llamada
    duracion_promedio_seg: int
    debajo_del_limite: bool | None


def mmss(seconds: int) -> str:
    m, s = divmod(max(int(seconds or 0), 0), 60)
    return f"{m}:{s:02d}"


def filas(n: int = 20, desde: datetime | None = None) -> list[Fila]:
    """Las últimas `n` llamadas reportadas (desde `desde` si se da), de la más vieja
    a la más nueva, con el costo de sus `ApiCost` de `vapi`."""
    from apps.voice.models import Call
    from core.costs.models import ApiCost

    qs = Call.objects.filter(reportado=True)
    if desde is not None:
        qs = qs.filter(created_at__gte=desde)
    calls = list(qs.order_by("-created_at", "-id")[:n])[::-1]
    ids = {c.vapi_call_id for c in calls}
    por_call: dict[str, Decimal] = {}
    for row in ApiCost.objects.filter(proveedor="vapi"):
        vid = (row.metadata or {}).get("vapi_call_id")
        if vid in ids:
            por_call[vid] = por_call.get(vid, Decimal("0")) + row.usd
    out = []
    for i, c in enumerate(calls, start=1):
        quien = (c.nombre or "").strip()
        if c.negocio:
            quien = f"{quien} ({c.negocio})" if quien else c.negocio
        costo = por_call.get(c.vapi_call_id, Decimal(c.costo_usd or 0))
        out.append(Fila(i, c.created_at, quien, c.vapi_call_id, int(c.duracion_seg or 0), Decimal(costo)))
    return out


def resumir(rows: list[Fila]) -> Resumen:
    total_seg = sum(f.duracion_seg for f in rows)
    total_usd = sum((f.costo_usd for f in rows), Decimal("0"))
    ponderado = None
    if total_seg:
        ponderado = (total_usd / (Decimal(total_seg) / 60)).quantize(CENT, rounding=ROUND_HALF_UP)
    por_llamada = [f.costo_min for f in rows if f.costo_min is not None]
    simple = None
    if por_llamada:
        simple = (sum(por_llamada, Decimal("0")) / len(por_llamada)).quantize(CENT, rounding=ROUND_HALF_UP)
    return Resumen(
        filas=rows,
        total_seg=total_seg,
        total_usd=total_usd.quantize(CENT, rounding=ROUND_HALF_UP),
        costo_min_promedio=ponderado,
        costo_min_media_simple=simple,
        duracion_promedio_seg=round(total_seg / len(rows)) if rows else 0,
        debajo_del_limite=(ponderado < LIMITE_USD_MIN) if ponderado is not None else None,
    )


def csv_automatico(res: Resumen) -> str:
    """CSV con las columnas de la planilla; las humanas quedan vacías."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(COLUMNAS)
    for f in res.filas:
        w.writerow([
            f.n,
            f.fecha.astimezone(TZ).strftime("%Y-%m-%d %H:%M"),
            f.quien,
            mmss(f.duracion_seg),
            "",
            "",
            "",
            f"{f.costo_usd.quantize(CENT)}",
            f"{f.costo_min}" if f.costo_min is not None else "",
            f"vapi_call_id={f.vapi_call_id}",
        ])
    return buf.getvalue()


COLUMNAS = [
    "n",
    "fecha",
    "quien",
    "duracion",
    "latencia_percibida_1a5",
    "errores_comprension",
    "tools_ok_s_n",
    "costo_vapi_usd",
    "costo_por_min_usd",
    "notas",
]


def texto(res: Resumen) -> str:
    lines = ["n  | fecha            | quién                          | dur.  | USD     | USD/min"]
    for f in res.filas:
        cm = f"{f.costo_min}" if f.costo_min is not None else "—"
        lines.append(
            f"{f.n:<2} | {f.fecha.astimezone(TZ):%Y-%m-%d %H:%M} | {f.quien[:30]:<30} | "
            f"{mmss(f.duracion_seg):>5} | {f.costo_usd.quantize(CENT)} | {cm}"
        )
    if not res.filas:
        return "Sin llamadas reportadas."
    veredicto = {True: "SÍ", False: "NO", None: "¿? (sin minutos)"}[res.debajo_del_limite]
    lines += [
        "",
        f"Llamadas: {len(res.filas)}",
        f"Minutos totales: {mmss(res.total_seg)} · duración promedio {mmss(res.duracion_promedio_seg)}",
        f"Costo total: USD {res.total_usd}",
        f"Costo/min promedio (total/minutos): USD {res.costo_min_promedio}",
        f"Costo/min media simple: USD {res.costo_min_media_simple}",
        f"¿Debajo de USD {LIMITE_USD_MIN}/min?: {veredicto}",
    ]
    return "\n".join(lines)


def main() -> None:
    n = int(os.environ.get("RESUMEN_N") or 20)
    desde_raw = os.environ.get("RESUMEN_DESDE") or ""
    desde = None
    if desde_raw:
        desde = datetime.combine(datetime.fromisoformat(desde_raw).date(), time.min, tzinfo=TZ)
    res = resumir(filas(n, desde))
    print(texto(res))
    print()
    print(csv_automatico(res), end="")


# `manage.py shell < archivo` ejecuta el código con otro __name__; importado desde los
# tests se llama `resumen_llamadas` y no corre nada.
if not globals().get("__name__", "").endswith("resumen_llamadas"):
    main()
