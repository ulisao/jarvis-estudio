"""PDF del presupuesto (S5), en Python puro con fpdf2. Fuentes Geist (OFL) en `fonts/`.

    datos_documento(p) -> dict   # todo el texto que sale en el PDF (testeable sin parsear el PDF)
    generar_pdf(p) -> bytes
"""

from .generador import datos_documento, generar_pdf

__all__ = ["datos_documento", "generar_pdf"]
