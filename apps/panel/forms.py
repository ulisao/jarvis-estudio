"""Formularios del panel (11.P3 / 11.P4): ModelForms con las clases CSS del panel."""

from __future__ import annotations

from django import forms

from apps.consultas.models import Consulta
from apps.estudio.models import (
    Cobro, Compromiso, Contacto, Idea, Movimiento, PiezaContenido, Presupuesto, PresupuestoItem, Proyecto,
    RegistroHoras, Tarea,
)
from apps.leads.models import Lead

FECHA = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
HORA = forms.TimeInput(attrs={"type": "time"}, format="%H:%M")
FECHA_HORA = forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")


ETIQUETAS = {
    "titulo": "Título", "todo_el_dia": "Todo el día", "cta": "CTA", "es_demo": "Es una demo (identificarla como demo)",
    "idea": "Idea", "proximo_paso": "Próximo paso", "lugar": "Lugar", "notas": "Notas", "resultado": "Resultado",
}


class PanelForm(forms.ModelForm):
    """Agrega la clase `input` a los controles (menos checkboxes) y achica los textareas."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for nombre, campo in self.fields.items():
            if nombre in ETIQUETAS:
                campo.label = ETIQUETAS[nombre]
            w = campo.widget
            if isinstance(w, forms.CheckboxInput):
                continue
            w.attrs["class"] = (w.attrs.get("class", "") + " input").strip()
            if isinstance(w, forms.Textarea):
                w.attrs.setdefault("rows", 3)

    def resumen_errores(self) -> str:
        """Texto corto con los errores para mostrar en un parcial HTMX."""
        partes = []
        for nombre, errores in self.errors.items():
            campo = self.fields[nombre].label if nombre in self.fields else nombre
            partes.append(f"{campo}: {' '.join(errores)}")
        return "Error. " + " · ".join(partes)


class TareaForm(PanelForm):
    class Meta:
        model = Tarea
        fields = ["titulo", "fecha", "hora", "estado", "lugar", "notas"]
        widgets = {"fecha": FECHA, "hora": HORA}


class TareaRapidaForm(TareaForm):
    class Meta(TareaForm.Meta):
        fields = ["titulo", "fecha", "hora"]


class CompromisoForm(PanelForm):
    class Meta:
        model = Compromiso
        fields = ["titulo", "inicio", "todo_el_dia", "lugar", "notas"]
        widgets = {"inicio": FECHA_HORA}


class IdeaForm(PanelForm):
    class Meta:
        model = Idea
        fields = ["titulo", "etiqueta", "notas"]


class IdeaRapidaForm(IdeaForm):
    class Meta(IdeaForm.Meta):
        fields = ["titulo", "etiqueta"]


class ProyectoForm(PanelForm):
    class Meta:
        model = Proyecto
        fields = ["nombre", "area", "estado", "cliente", "proximo_paso", "notas"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "cliente" in self.fields:
            self.fields["cliente"].queryset = Contacto.objects.only("id", "nombre").order_by("nombre")


class ProyectoRapidoForm(ProyectoForm):
    class Meta(ProyectoForm.Meta):
        fields = ["nombre", "area", "estado"]


class ContactoForm(PanelForm):
    class Meta:
        model = Contacto
        fields = ["nombre", "relacion", "telefono", "email", "instagram", "web", "cumpleanos", "lead", "consulta", "notas"]
        widgets = {"cumpleanos": FECHA}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "lead" in self.fields:
            self.fields["lead"].queryset = Lead.objects.only("id", "nombre", "localidad").order_by("nombre")
            self.fields["lead"].label_from_instance = lambda x: f"{x.nombre} · {x.localidad}" if x.localidad else x.nombre
        if "consulta" in self.fields:
            self.fields["consulta"].queryset = Consulta.objects.only("id", "nombre", "negocio").order_by("-recibida")
            self.fields["consulta"].label_from_instance = lambda x: f"{x.nombre} · {x.negocio}"


class ContactoRapidoForm(ContactoForm):
    class Meta(ContactoForm.Meta):
        fields = ["nombre", "relacion", "telefono"]


class MovimientoForm(PanelForm):
    class Meta:
        model = Movimiento
        fields = ["concepto", "tipo", "monto", "moneda", "categoria", "fecha", "proyecto", "cliente", "notas"]
        widgets = {"fecha": FECHA}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["monto"].widget.attrs.update({"step": "0.01", "min": "0"})
        if "cliente" in self.fields:
            self.fields["cliente"].queryset = Contacto.objects.only("id", "nombre").order_by("nombre")


class MovimientoRapidoForm(MovimientoForm):
    class Meta(MovimientoForm.Meta):
        fields = ["concepto", "tipo", "monto", "moneda", "categoria", "fecha"]


class PiezaForm(PanelForm):
    class Meta:
        model = PiezaContenido
        fields = ["idea", "estado", "pilar", "formato", "semana", "objetivo", "rubro", "fecha", "hora",
                  "texto", "cta", "es_demo", "link", "resultado"]
        widgets = {"fecha": FECHA, "hora": HORA}


class PublicadaForm(forms.Form):
    """"Marcar publicada": el link del post de Instagram (obligatorio)."""

    link = forms.URLField(label="Link de la publicación", max_length=500, assume_scheme="https",
                          widget=forms.URLInput(attrs={"class": "input", "placeholder": "https://www.instagram.com/p/…"}))


class MetricasForm(PanelForm):
    """Métricas de Instagram de una pieza, cargadas a mano, y su tema (antisaturación)."""

    class Meta:
        model = PiezaContenido
        fields = [*PiezaContenido.METRICAS, "tema"]
        widgets = {c: forms.NumberInput(attrs={"min": 0}) for c in PiezaContenido.METRICAS}


class GrabacionForm(forms.Form):
    """Grabación de pantalla cruda (12.M3). Extensión, peso y duración se validan al guardar
    (`apps.marketing.contexto.guardar_grabacion`)."""

    archivo = forms.FileField(
        label="Grabación (mp4 o mov, hasta 60 MB y 40 s)",
        widget=forms.ClearableFileInput(attrs={"accept": ".mp4,.mov,video/mp4,video/quicktime"}),
    )


class PiezaRapidaForm(PiezaForm):
    class Meta(PiezaForm.Meta):
        fields = ["idea", "pilar", "formato"]


class PresupuestoForm(PanelForm):
    class Meta:
        model = Presupuesto
        fields = ["cliente", "fecha", "validez_dias", "moneda", "notas"]
        widgets = {"fecha": FECHA}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["cliente"].queryset = Contacto.objects.only("id", "nombre").order_by("nombre")
        self.fields["validez_dias"].widget.attrs["min"] = "1"


class PresupuestoItemForm(PanelForm):
    class Meta:
        model = PresupuestoItem
        fields = ["descripcion", "cantidad", "precio_unitario"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in ("cantidad", "precio_unitario"):
            self.fields[campo].widget.attrs.update({"step": "0.01", "min": "0"})


class CobroForm(PanelForm):
    class Meta:
        model = Cobro
        fields = ["descripcion", "monto", "moneda", "vencimiento"]
        widgets = {"vencimiento": FECHA}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["monto"].widget.attrs.update({"step": "0.01", "min": "0.01"})

    def clean_monto(self):
        monto = self.cleaned_data["monto"]
        if monto <= 0:
            raise forms.ValidationError("Tiene que ser mayor que 0.")
        return monto


class HorasForm(PanelForm):
    class Meta:
        model = RegistroHoras
        fields = ["fecha", "horas", "nota"]
        widgets = {"fecha": FECHA}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["horas"].widget.attrs.update({"step": "0.25", "min": "0.25", "max": "24"})

    def clean_horas(self):
        horas = self.cleaned_data["horas"]
        if not (0 < horas <= 24):
            raise forms.ValidationError("Tiene que ser mayor que 0 y hasta 24.")
        return horas
