"""Arma el PDF de un `Presupuesto` con la estética del estudio: banda #24213A, Geist y Geist Mono."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from django.conf import settings
from fpdf import FPDF
from fpdf.enums import Align, TableCellFillMode

FUENTES = Path(__file__).resolve().parent / "fonts"
BANDA = (36, 33, 58)  # #24213A
ACENTO = (167, 139, 250)
TINTA = (36, 33, 58)
GRIS = (110, 107, 128)
LINEA = (225, 223, 235)
MARGEN = 18


def _num(valor: Decimal) -> str:
    """1500 -> '1.500,00' (formato argentino)."""
    s = f"{Decimal(valor):,.2f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def _cant(valor: Decimal) -> str:
    v = Decimal(valor).normalize()
    return f"{v:f}".replace(".", ",") if v == v.to_integral() or "." in f"{v:f}" else str(v)


def datos_documento(p) -> dict:
    """Texto del documento: estudio, cabecera, cliente, filas, total, condiciones y pie."""
    estudio = {k: v for k, v in settings.ESTUDIO_DATOS.items() if v}
    cliente = p.cliente
    cliente_lineas = []
    if cliente:
        cliente_lineas = [x for x in (cliente.nombre, cliente.relacion, cliente.email, cliente.telefono) if x]
    elif p.consulta:
        cliente_lineas = [x for x in (p.consulta.nombre, p.consulta.negocio) if x]
    filas = [
        {"descripcion": i.descripcion, "cantidad": _cant(i.cantidad), "precio": _num(i.precio_unitario),
         "subtotal": _num(i.subtotal)}
        for i in p.items.all()
    ]
    legales = " · ".join(x for x in (
        f"CUIT {estudio['cuit']}" if "cuit" in estudio else "", estudio.get("condicion_iva", "")) if x)
    contacto = " · ".join(x for x in (estudio.get("email"), estudio.get("telefono"), estudio.get("ciudad")) if x)
    doc = {
        "estudio": estudio, "etiqueta": "[ PRESUPUESTO ]", "numero": p.numero,
        "fecha": f"{p.fecha:%d/%m/%Y}", "cliente": cliente_lineas, "filas": filas,
        "total": f"{p.moneda} {_num(p.total)}",
        "validez": f"Válido por {p.validez_dias} días (hasta el {p.vigente_hasta:%d/%m/%Y}).",
        "notas": p.notas.strip(), "legales": legales, "contacto": contacto,
        "pie": estudio.get("web", ""), "firma": estudio.get("firma", ""),
    }
    lineas = [doc["etiqueta"], estudio.get("nombre", ""), f"N° {doc['numero']}", f"Fecha {doc['fecha']}",
              legales, contacto, *cliente_lineas]
    for f in filas:
        lineas += [f["descripcion"], f["cantidad"], f["precio"], f["subtotal"]]
    lineas += [f"Total {doc['total']}", doc["validez"], doc["notas"], doc["pie"], doc["firma"]]
    doc["lineas"] = [x for x in lineas if x]
    return doc


class _Pdf(FPDF):
    def __init__(self, doc: dict):
        super().__init__(format="A4", unit="mm")
        self.doc = doc
        self.set_margins(MARGEN, MARGEN, MARGEN)
        self.set_auto_page_break(True, margin=22)
        self.add_font("Geist", "", str(FUENTES / "Geist-Regular.ttf"))
        self.add_font("Geist", "B", str(FUENTES / "Geist-SemiBold.ttf"))
        self.add_font("GeistMono", "", str(FUENTES / "GeistMono-Regular.ttf"))
        self.add_font("GeistMono", "B", str(FUENTES / "GeistMono-Medium.ttf"))
        self.set_title(f"Presupuesto {doc['numero']}")
        self.set_author(doc["estudio"].get("nombre", ""))

    def header(self):
        d = self.doc
        self.set_fill_color(*BANDA)
        self.rect(0, 0, self.w, 40 if self.page == 1 else 14, style="F")
        if self.page == 1:
            self.set_xy(MARGEN, 12)
            self.set_font("GeistMono", "B", 9)
            self.set_text_color(*ACENTO)
            self.cell(0, 5, d["etiqueta"])
            self.set_xy(MARGEN, 19)
            self.set_font("Geist", "B", 20)
            self.set_text_color(255, 255, 255)
            self.cell(100, 9, d["estudio"].get("nombre", ""))
            self.set_xy(self.w - MARGEN - 60, 12)
            self.set_font("GeistMono", "B", 11)
            self.cell(60, 6, f"N° {d['numero']}", align=Align.R)
            self.set_xy(self.w - MARGEN - 60, 19)
            self.set_font("GeistMono", "", 9)
            self.set_text_color(200, 196, 225)
            self.cell(60, 5, d["fecha"], align=Align.R)
            self.set_y(50)
        else:
            self.set_xy(MARGEN, 4.5)
            self.set_font("GeistMono", "B", 8)
            self.set_text_color(*ACENTO)
            self.cell(0, 5, f"{d['etiqueta']}  N° {d['numero']}")
            self.set_y(24)

    def footer(self):
        d = self.doc
        self.set_y(-16)
        self.set_draw_color(*LINEA)
        self.line(MARGEN, self.get_y(), self.w - MARGEN, self.get_y())
        self.ln(2)
        self.set_font("GeistMono", "", 8)
        self.set_text_color(*GRIS)
        self.cell(90, 5, d["pie"])
        self.cell(0, 5, f"{self.page_no()}/{{nb}}", align=Align.R)


def generar_pdf(p) -> bytes:
    d = datos_documento(p)
    pdf = _Pdf(d)
    pdf.alias_nb_pages()
    pdf.add_page()
    ancho = pdf.w - 2 * MARGEN

    def etiqueta(texto: str):
        pdf.set_font("GeistMono", "B", 8)
        pdf.set_text_color(*GRIS)
        pdf.cell(0, 5, texto, new_x="LMARGIN", new_y="NEXT")

    # Emisor y cliente
    y = pdf.get_y()
    etiqueta("[ PARA ]")
    pdf.set_text_color(*TINTA)
    for i, linea in enumerate(d["cliente"] or ["(sin cliente asignado)"]):
        pdf.set_font("Geist", "B" if i == 0 else "", 12 if i == 0 else 9)
        pdf.cell(ancho / 2, 6 if i == 0 else 5, linea, new_x="LMARGIN", new_y="NEXT")
    y_fin = pdf.get_y()
    pdf.set_xy(MARGEN + ancho / 2, y)
    etiqueta("[ DE ]")
    pdf.set_x(MARGEN + ancho / 2)
    pdf.set_font("Geist", "", 9)
    pdf.set_text_color(*TINTA)
    for linea in (x for x in (d["estudio"].get("nombre"), d["legales"], d["contacto"]) if x):
        pdf.set_x(MARGEN + ancho / 2)
        pdf.multi_cell(ancho / 2, 5, linea, new_x="LMARGIN", new_y="NEXT")
    pdf.set_y(max(y_fin, pdf.get_y()) + 8)

    # Ítems
    pdf.set_font("Geist", "", 9)
    pdf.set_text_color(*TINTA)
    pdf.set_draw_color(*LINEA)
    with pdf.table(col_widths=(ancho - 85, 15, 33, 37), text_align=("LEFT", "RIGHT", "RIGHT", "RIGHT"),
                   line_height=5.5, borders_layout="HORIZONTAL_LINES", cell_fill_color=(246, 245, 251),
                   cell_fill_mode=TableCellFillMode.NONE, padding=(2, 1.5)) as tabla:
        cab = tabla.row()
        for t in ("DESCRIPCIÓN", "CANT.", f"PRECIO ({p.moneda})", f"SUBTOTAL ({p.moneda})"):
            cab.cell(t, style=_estilo_cabecera())
        for f in d["filas"]:
            fila = tabla.row()
            fila.cell(f["descripcion"])
            fila.cell(f["cantidad"])
            fila.cell(f["precio"])
            fila.cell(f["subtotal"])
    if not d["filas"]:
        pdf.set_font("Geist", "", 9)
        pdf.set_text_color(*GRIS)
        pdf.cell(0, 8, "Sin ítems cargados.", new_x="LMARGIN", new_y="NEXT")

    # Total
    pdf.ln(4)
    if pdf.get_y() > pdf.h - 60:
        pdf.add_page()
    pdf.set_fill_color(*BANDA)
    pdf.set_font("GeistMono", "B", 8)
    pdf.set_text_color(*ACENTO)
    pdf.cell(ancho - 80, 12, "", new_x="RIGHT")
    x = pdf.get_x()
    pdf.rect(x, pdf.get_y(), 80, 12, style="F")
    pdf.set_xy(x + 3, pdf.get_y() + 3.5)
    pdf.cell(20, 5, "TOTAL")
    pdf.set_font("Geist", "B", 12)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(54, 5, d["total"], align=Align.R, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(10)

    # Condiciones y validez
    etiqueta("[ CONDICIONES ]")
    pdf.set_font("Geist", "", 9)
    pdf.set_text_color(*TINTA)
    if d["notas"]:
        pdf.multi_cell(0, 5, d["notas"], new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)
    pdf.multi_cell(0, 5, d["validez"], new_x="LMARGIN", new_y="NEXT")

    if d["firma"]:
        pdf.ln(10)
        if pdf.get_y() > pdf.h - 40:
            pdf.add_page()
        pdf.set_font("Geist", "B", 14)
        pdf.set_text_color(*TINTA)
        pdf.cell(0, 7, d["firma"], new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("GeistMono", "", 8)
        pdf.set_text_color(*GRIS)
        pdf.cell(0, 5, d["estudio"].get("nombre", ""))
    return bytes(pdf.output())


def _estilo_cabecera():
    from fpdf.fonts import FontFace

    return FontFace(family="GeistMono", emphasis="BOLD", size_pt=8, color=GRIS)
