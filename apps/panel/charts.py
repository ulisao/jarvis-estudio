"""Gráficos SVG generados en el servidor (11.P1): solo matemática, sin dependencias."""

from __future__ import annotations


def percent(value, total) -> int:
    """Porcentaje entero acotado a 0-100 (0 si el total es 0)."""
    try:
        if not total:
            return 0
        return max(0, min(100, round(float(value) / float(total) * 100)))
    except (TypeError, ValueError, ZeroDivisionError):
        return 0


def sparkline(values, width: int = 160, height: int = 56, pad: int = 4) -> dict:
    """Curva suave (Bézier cúbica, tangentes tipo Catmull-Rom) para una lista de números.

    Devuelve `path` (línea), `area` (cierra hasta la base), `points`, `last` (x, y del último
    punto), `baseline` (y de la línea punteada: la media) y el tamaño del lienzo.
    """
    vals = [float(v) for v in values or []]
    out = {
        "path": "", "area": "", "points": [], "last": None,
        "baseline": height / 2, "width": width, "height": height,
    }
    if not vals:
        return out
    if len(vals) == 1:
        vals = vals * 2
    lo, hi = min(vals), max(vals)
    span = hi - lo
    inner_w, inner_h = width - 2 * pad, height - 2 * pad

    def y_of(v: float) -> float:
        if span == 0:
            return pad + inner_h / 2
        return pad + inner_h - (v - lo) / span * inner_h

    n = len(vals)
    pts = [(pad + i * inner_w / (n - 1), y_of(v)) for i, v in enumerate(vals)]
    d = [f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"]
    for i in range(n - 1):
        p0 = pts[i - 1] if i > 0 else pts[i]
        p1, p2 = pts[i], pts[i + 1]
        p3 = pts[i + 2] if i + 2 < n else p2
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        c1 = (c1[0], min(max(c1[1], pad), height - pad))
        c2 = (c2[0], min(max(c2[1], pad), height - pad))
        d.append(f"C{c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}")
    path = " ".join(d)
    out.update(
        path=path,
        area=f"{path} L{pts[-1][0]:.1f},{height} L{pts[0][0]:.1f},{height} Z",
        points=pts,
        last=(round(pts[-1][0]), round(pts[-1][1])),
        baseline=y_of(sum(vals) / n),
    )
    return out


def bars(series, width: int = 420, height: int = 190, pad: int = 6, label_h: int = 20) -> dict:
    """Barras agrupadas (ingreso / gasto) para `[(etiqueta, ingreso, gasto), ...]`.

    Cada grupo trae `label`, `x` (inicio del grupo), `w` (ancho de cada barra) y los rectángulos
    `ingreso` y `gasto` con `x`, `y`, `w`, `h` ya calculados. `max` es el valor más alto (0 si no hay datos).
    """
    rows = [(str(lbl), float(i or 0), float(g or 0)) for lbl, i, g in series or []]
    out = {"groups": [], "max": 0, "width": width, "height": height, "base": height - label_h, "label_y": height - 4}
    if not rows:
        return out
    top = max(max(i, g) for _, i, g in rows)
    out["max"] = int(top) if top == int(top) else top
    inner_h = height - label_h - pad
    slot = (width - 2 * pad) / len(rows)
    bar_w = max(4.0, min(28.0, slot / 2 - 4))

    def rect(x: float, v: float) -> dict:
        h = round(v / top * inner_h, 1) if top else 0
        return {"x": round(x, 1), "y": round(height - label_h - h, 1), "w": round(bar_w, 1), "h": h}

    for n, (lbl, ing, gas) in enumerate(rows):
        centro = pad + slot * n + slot / 2
        out["groups"].append({
            "label": lbl, "x": round(centro, 1),
            "ingreso": rect(centro - bar_w - 1, ing), "gasto": rect(centro + 1, gas),
        })
    return out
