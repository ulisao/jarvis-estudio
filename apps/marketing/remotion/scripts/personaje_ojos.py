"""Dibuja los ojos cerrados (pestañeo) que se superponen a la ilustración del personaje.

Coordenadas de public/personaje/personaje.webp (796x1657). Uso: python scripts/personaje_ojos.py
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

DIR = Path(__file__).resolve().parent.parent / "public" / "personaje"
S = 4
X0, Y0, W, H = 410, 365, 290, 120  # recorte que cubre los dos ojos
OJOS = [  # (caja del ojo abierto, color de piel de al lado, línea del párpado cerrado)
    ((422, 384, 520, 436), (474, 452), [(426, 414), (450, 424), (475, 428), (500, 425), (520, 416)]),
    ((604, 420, 682, 470), (650, 486), [(606, 446), (625, 455), (645, 459), (665, 456), (683, 448)]),
]


def main(base: Path) -> None:
    pj = Image.open(base).convert("RGBA")
    capa = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    for caja, piel_xy, linea in OJOS:
        piel = pj.getpixel(piel_xy)[:3]
        m = Image.new("L", capa.size, 0)
        x1, y1, x2, y2 = caja
        ImageDraw.Draw(m).ellipse([((x1 - X0) * S, (y1 - Y0) * S), ((x2 - X0) * S, (y2 - Y0) * S)], fill=255)
        m = m.filter(ImageFilter.GaussianBlur(3 * S))
        tapa = Image.new("RGBA", capa.size, piel + (255,))
        tapa.putalpha(m)
        capa.alpha_composite(tapa)
        d = ImageDraw.Draw(capa)
        pts = [((x - X0) * S, (y - Y0) * S) for x, y in linea]
        d.line(pts, fill=(38, 22, 16, 255), width=4 * S, joint="curve")
        # pestañas: dos trazos cortos en el extremo de afuera
        ex, ey = pts[0] if caja[0] < 560 else pts[-1]
        sgn = -1 if caja[0] < 560 else 1
        d.line([(ex, ey), (ex + sgn * 8 * S, ey + 5 * S)], fill=(38, 22, 16, 255), width=3 * S)
    capa.resize((W, H), Image.LANCZOS).save(DIR / "ojos-cerrados.png", optimize=True)


if __name__ == "__main__":
    import sys
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else DIR / "personaje.webp")
