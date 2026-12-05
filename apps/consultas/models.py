from django.db import models


class Necesidad(models.TextChoices):
    WEB = "web", "Web o tienda"
    BOT = "bot", "Bot de WhatsApp"
    SISTEMA = "sistema", "Sistema a medida"
    ASISTENTE = "asistente", "Asistente"
    OTRA = "otra", "Otra"


class Estado(models.TextChoices):
    NUEVA = "nueva", "Nueva"
    PROCESANDO = "procesando", "Procesando"  # una tarea la tomó y está armando el plan
    PLAN_LISTO = "plan_listo", "Plan listo"
    PLAN_FALLIDO = "plan_fallido", "Plan fallido"
    CONTACTADA = "contactada", "Contactada"
    DESCARTADA = "descartada", "Descartada"


# Largos máximos de lo que manda la web (la vista recorta a estos valores).
MAX_LEN = {
    "nombre": 120,
    "negocio": 160,
    "detalle": 2000,
    "contacto": 160,
    "horario": 120,
    "canal": 40,
    "pagina": 200,
}


class Consulta(models.Model):
    nombre = models.CharField(max_length=MAX_LEN["nombre"])
    negocio = models.CharField(max_length=MAX_LEN["negocio"], blank=True)
    necesidad = models.CharField(max_length=10, choices=Necesidad.choices, default=Necesidad.OTRA)
    detalle = models.TextField(max_length=MAX_LEN["detalle"], blank=True)
    contacto = models.CharField(max_length=MAX_LEN["contacto"])
    horario = models.CharField(max_length=MAX_LEN["horario"], blank=True)
    instagram = models.CharField(max_length=30, blank=True)
    canal = models.CharField(max_length=MAX_LEN["canal"], blank=True)
    pagina = models.CharField(max_length=MAX_LEN["pagina"], blank=True)
    creado_cliente = models.DateTimeField(null=True, blank=True)
    recibida = models.DateTimeField(auto_now_add=True)
    ip_hash = models.CharField(max_length=64, blank=True)
    estado = models.CharField(max_length=14, choices=Estado.choices, default=Estado.NUEVA)
    plan_url = models.URLField(max_length=500, blank=True)
    plan_usd = models.DecimalField(max_digits=8, decimal_places=4, default=0)
    plan_generado = models.DateTimeField(null=True, blank=True)
    plan_error = models.TextField(blank=True)
    # El plan que devolvió Sonnet se guarda antes de publicarlo: si Notion falla, no se pierde lo pagado.
    plan_titulo = models.CharField(max_length=300, blank=True)
    plan_markdown = models.TextField(blank=True)
    # Desde cuándo la tiene una tarea (estado `procesando`) y cuántas veces se reencoló por trabada.
    procesando_desde = models.DateTimeField(null=True, blank=True)
    intentos = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["-recibida", "-id"]

    def __str__(self) -> str:
        return f"{self.nombre} — {self.necesidad} ({self.estado})"
