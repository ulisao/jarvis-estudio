"""Datos de prueba compartidos."""

from apps.estudio.models import PiezaContenido


def sembrar_piezas(n=12):
    """Piezas ya publicadas/programadas, una por semana con tema propio (reemplaza al catálogo viejo, 2026-12)."""
    from datetime import date, timedelta

    temas = ["web", "bot", "turnos", "precios", "fotos", "redes", "pedidos", "reseñas", "stock", "mails", "agenda", "pagos"]
    for i in range(n):
        PiezaContenido.objects.create(
            idea=f"Pieza número {i} sobre {temas[i % len(temas)]} para comercios", tema=temas[i % len(temas)],
            formato="historia", pilar="confianza", objetivo="confianza",
            estado=PiezaContenido.Estado.PROGRAMADO, fecha=date(2026, 10, 1) + timedelta(days=7 * i),
            clave_catalogo=f"semilla-{i}",
        )

