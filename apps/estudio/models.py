"""Modelos del negocio que antes vivían en Notion (11.E1).

Cada modelo importable tiene `notion_page_id` (único, nulo) para que `importar_notion`
sea idempotente. Los valores de los `TextChoices` son los que usa el panel.
"""

from datetime import date, timedelta
from decimal import Decimal

from django.db import models, transaction
from django.utils import timezone


class Tarea(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        EN_CURSO = "en_curso", "En curso"
        HECHA = "hecha", "Hecha"

    titulo = models.CharField(max_length=300)
    fecha = models.DateField(null=True, blank=True)
    hora = models.TimeField(null=True, blank=True)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PENDIENTE)
    lugar = models.CharField(max_length=120, blank=True)
    notas = models.TextField(blank=True)
    creada = models.DateTimeField(auto_now_add=True)
    actualizada = models.DateTimeField(auto_now=True)
    notion_page_id = models.CharField(max_length=32, unique=True, null=True, blank=True)

    class Meta:
        ordering = [
            models.F("fecha").asc(nulls_last=True),
            models.F("hora").asc(nulls_last=True),
            "id",
        ]

    def __str__(self) -> str:
        return self.titulo


class Compromiso(models.Model):
    titulo = models.CharField(max_length=300)
    inicio = models.DateTimeField()
    todo_el_dia = models.BooleanField(default=False)
    lugar = models.CharField(max_length=120, blank=True)
    notas = models.TextField(blank=True)
    notion_page_id = models.CharField(max_length=32, unique=True, null=True, blank=True)

    class Meta:
        ordering = ["inicio", "id"]

    def __str__(self) -> str:
        return self.titulo


class Idea(models.Model):
    titulo = models.CharField(max_length=300)
    notas = models.TextField(blank=True)
    etiqueta = models.CharField(max_length=60, blank=True)
    creada = models.DateTimeField(auto_now_add=True)
    notion_page_id = models.CharField(max_length=32, unique=True, null=True, blank=True)

    class Meta:
        ordering = ["-creada", "-id"]

    def __str__(self) -> str:
        return self.titulo


class Proyecto(models.Model):
    class Estado(models.TextChoices):
        IDEA = "idea", "Idea"
        ACTIVO = "activo", "Activo"
        PAUSADO = "pausado", "Pausado"
        HECHO = "hecho", "Hecho"

    nombre = models.CharField(max_length=200)
    area = models.CharField(max_length=60, blank=True)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.IDEA)
    proximo_paso = models.CharField("próximo paso", max_length=300, blank=True)
    notas = models.TextField(blank=True)
    # Para quién es el proyecto (S4). Al borrar el contacto el proyecto queda sin cliente.
    cliente = models.ForeignKey(
        "Contacto", null=True, blank=True, on_delete=models.SET_NULL, related_name="proyectos"
    )
    actualizado = models.DateTimeField(auto_now=True)
    notion_page_id = models.CharField(max_length=32, unique=True, null=True, blank=True)

    class Meta:
        ordering = ["-actualizado", "-id"]

    def __str__(self) -> str:
        return self.nombre


class Contacto(models.Model):
    nombre = models.CharField(max_length=200)
    relacion = models.CharField("relación", max_length=120, blank=True)
    telefono = models.CharField("teléfono", max_length=50, blank=True)
    email = models.CharField(max_length=200, blank=True)
    instagram = models.CharField(max_length=30, blank=True)
    cumpleanos = models.DateField("cumpleaños", null=True, blank=True)
    notas = models.TextField(blank=True)
    lead = models.ForeignKey("leads.Lead", null=True, blank=True, on_delete=models.SET_NULL)
    consulta = models.ForeignKey(
        "consultas.Consulta", null=True, blank=True, on_delete=models.SET_NULL, related_name="contactos_estudio"
    )
    notion_page_id = models.CharField(max_length=32, unique=True, null=True, blank=True)
    # Web del cliente que vigila el monitor (S6). `web_estado`: "" = nunca chequeada, "up" o "down".
    web = models.CharField("web del cliente", max_length=300, blank=True)
    web_estado = models.CharField(max_length=4, blank=True, editable=False)
    web_chequeada = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["nombre", "id"]

    def __str__(self) -> str:
        return self.nombre


class Movimiento(models.Model):
    class Tipo(models.TextChoices):
        INGRESO = "ingreso", "Ingreso"
        GASTO = "gasto", "Gasto"

    class Moneda(models.TextChoices):
        ARS = "ARS", "ARS"
        USD = "USD", "USD"

    concepto = models.CharField(max_length=300)
    tipo = models.CharField(max_length=7, choices=Tipo.choices)
    monto = models.DecimalField(max_digits=12, decimal_places=2)
    moneda = models.CharField(max_length=3, choices=Moneda.choices, default=Moneda.ARS)
    categoria = models.CharField("categoría", max_length=120, blank=True)
    fecha = models.DateField()
    proyecto = models.ForeignKey(Proyecto, null=True, blank=True, on_delete=models.SET_NULL)
    # De qué cliente es el movimiento (S4); si no se indica y hay proyecto con cliente, lo hereda al guardar.
    cliente = models.ForeignKey(
        Contacto, null=True, blank=True, on_delete=models.SET_NULL, related_name="movimientos"
    )
    notas = models.TextField(blank=True)
    notion_page_id = models.CharField(max_length=32, unique=True, null=True, blank=True)

    class Meta:
        ordering = ["-fecha", "-id"]

    def save(self, *args, **kwargs):
        if self.cliente_id is None and self.proyecto_id:
            self.cliente_id = Proyecto.objects.filter(pk=self.proyecto_id).values_list("cliente_id", flat=True).first()
            update_fields = kwargs.get("update_fields")
            if update_fields is not None:
                kwargs["update_fields"] = {*update_fields, "cliente"}
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.concepto} ({self.tipo} {self.monto} {self.moneda})"


class PiezaContenido(models.Model):
    """Una pieza del plan de Instagram del estudio."""

    class Estado(models.TextChoices):
        IDEA = "idea", "Idea"
        BORRADOR = "borrador", "Borrador"
        PROGRAMADO = "programado", "Programado"
        PUBLICADO = "publicado", "Publicado"

    class Pilar(models.TextChoices):
        EDUCACION = "educacion", "Educación"
        DEMOSTRACION = "demostracion", "Demostración"
        PERSONA = "persona", "Persona y proceso"
        CONFIANZA = "confianza", "Confianza y oferta"

    class Formato(models.TextChoices):
        REEL = "reel", "Reel"
        CARRUSEL = "carrusel", "Carrusel"
        HISTORIA = "historia", "Historia"
        POST = "post", "Post"

    class Semana(models.TextChoices):
        LANZAMIENTO = "lanzamiento", "Lanzamiento"
        S1 = "s1", "Semana 1"
        S2 = "s2", "Semana 2"
        S3 = "s3", "Semana 3"
        S4 = "s4", "Semana 4"
        BANCO = "banco", "Banco"

    class Objetivo(models.TextChoices):
        DESCUBRIMIENTO = "descubrimiento", "Descubrimiento"
        UTILIDAD = "utilidad", "Utilidad"
        CONFIANZA = "confianza", "Confianza"
        NEGOCIO = "negocio", "Negocio"

    idea = models.CharField(max_length=300)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.IDEA)
    pilar = models.CharField(max_length=12, choices=Pilar.choices, blank=True)
    formato = models.CharField(max_length=8, choices=Formato.choices, blank=True)
    semana = models.CharField(max_length=11, choices=Semana.choices, blank=True)
    objetivo = models.CharField(max_length=14, choices=Objetivo.choices, blank=True)
    rubro = models.CharField(max_length=120, blank=True)
    fecha = models.DateField(null=True, blank=True)
    # Hora de publicación (Córdoba); sin hora, PUBLICACION_HORA_DEFAULT.
    hora = models.TimeField(null=True, blank=True)
    # Cuándo se mandó la publicación del día a Telegram (null = todavía no).
    enviada_telegram = models.DateTimeField(null=True, blank=True)
    texto = models.TextField(blank=True)
    cta = models.CharField(max_length=300, blank=True)
    es_demo = models.BooleanField(default=False)
    link = models.URLField(max_length=500, blank=True)
    resultado = models.TextField(blank=True)
    # Texto final para pegar en Instagram (se edita en la ficha, con botón Copiar).
    caption = models.TextField(blank=True)
    notion_page_id = models.CharField(max_length=32, unique=True, null=True, blank=True)
    # Tema corto (antisaturación) y clave estable de importación (importar_adjuntos; el catálogo viejo se borró en 2026-12).
    tema = models.CharField(max_length=40, blank=True)
    clave_catalogo = models.CharField(max_length=80, unique=True, null=True, blank=True)
    # Métricas cargadas a mano en el panel.
    likes = models.PositiveIntegerField(null=True, blank=True)
    comentarios = models.PositiveIntegerField(null=True, blank=True)
    guardados = models.PositiveIntegerField(null=True, blank=True)
    compartidos = models.PositiveIntegerField(null=True, blank=True)
    alcance = models.PositiveIntegerField(null=True, blank=True)
    consultas = models.PositiveIntegerField(null=True, blank=True)
    metricas_actualizadas = models.DateTimeField(null=True, blank=True)

    METRICAS = ("likes", "comentarios", "guardados", "compartidos", "alcance", "consultas")

    class Meta:
        ordering = [models.F("fecha").asc(nulls_last=True), "id"]
        verbose_name = "pieza de contenido"
        verbose_name_plural = "piezas de contenido"

    def __str__(self) -> str:
        return self.idea

    def puntaje(self) -> float | None:
        """Puntaje de engagement, o None si no hay métricas cargadas.

        guardados*3 + compartidos*3 + comentarios*2 + consultas*5 + likes; con
        alcance > 0 se normaliza a puntos cada 100 personas alcanzadas.
        """
        if all(getattr(self, campo) is None for campo in self.METRICAS):
            return None
        bruto = (
            (self.guardados or 0) * 3
            + (self.compartidos or 0) * 3
            + (self.comentarios or 0) * 2
            + (self.consultas or 0) * 5
            + (self.likes or 0)
        )
        if self.alcance:
            return bruto * 100 / self.alcance
        return float(bruto)


class PlanTrabajo(models.Model):
    """Plan de trabajo de una consulta (antes, una página de la base "Planes")."""

    class Estado(models.TextChoices):
        NUEVO = "nuevo", "Nuevo"
        REVISADO = "revisado", "Revisado"
        ENVIADO = "enviado", "Enviado"
        DESCARTADO = "descartado", "Descartado"
        INCOMPLETO = "incompleto", "Incompleto"

    titulo = models.CharField(max_length=300)
    markdown = models.TextField(blank=True)
    propiedades = models.JSONField(default=dict, blank=True)
    consulta = models.ForeignKey(
        "consultas.Consulta", null=True, blank=True, on_delete=models.SET_NULL, related_name="planes"
    )
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.NUEVO)
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)
    notion_page_id = models.CharField(max_length=32, unique=True, null=True, blank=True)

    class Meta:
        ordering = ["-creado", "-id"]
        verbose_name = "plan de trabajo"
        verbose_name_plural = "planes de trabajo"

    def __str__(self) -> str:
        return self.titulo


class Presupuesto(models.Model):
    """Presupuesto para un cliente (S5). Se arma a mano o desde el plan de trabajo de una consulta."""

    class Estado(models.TextChoices):
        BORRADOR = "borrador", "Borrador"
        ENVIADO = "enviado", "Enviado"
        ACEPTADO = "aceptado", "Aceptado"
        RECHAZADO = "rechazado", "Rechazado"
        VENCIDO = "vencido", "Vencido"

    cliente = models.ForeignKey(Contacto, null=True, blank=True, on_delete=models.SET_NULL, related_name="presupuestos")
    consulta = models.ForeignKey(
        "consultas.Consulta", null=True, blank=True, on_delete=models.SET_NULL, related_name="presupuestos"
    )
    proyecto = models.ForeignKey(Proyecto, null=True, blank=True, on_delete=models.SET_NULL, related_name="presupuestos")
    # `AAAA-NNN`, correlativo por año de `fecha`; se asigna al crear (ver `save`).
    numero = models.CharField("número", max_length=12, unique=True, blank=True)
    fecha = models.DateField(default=timezone.localdate)
    validez_dias = models.PositiveSmallIntegerField("validez (días)", default=15)
    moneda = models.CharField(max_length=3, choices=Movimiento.Moneda.choices, default=Movimiento.Moneda.ARS)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.BORRADOR)
    notas = models.TextField("notas y condiciones", blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-fecha", "-id"]

    def __str__(self) -> str:
        return f"Presupuesto {self.numero}"

    @staticmethod
    def siguiente_numero(anio: int) -> str:
        ultimo = 0
        for n in Presupuesto.objects.filter(numero__startswith=f"{anio}-").values_list("numero", flat=True):
            sufijo = n.split("-", 1)[1]
            if sufijo.isdigit():
                ultimo = max(ultimo, int(sufijo))
        return f"{anio}-{ultimo + 1:03d}"

    def save(self, *args, **kwargs):
        if not self.numero:
            with transaction.atomic():
                self.numero = self.siguiente_numero(self.fecha.year)
                return super().save(*args, **kwargs)
        return super().save(*args, **kwargs)

    @property
    def total(self) -> Decimal:
        return sum((i.subtotal for i in self.items.all()), Decimal(0))

    @property
    def vigente_hasta(self) -> date:
        return self.fecha + timedelta(days=self.validez_dias)


class PresupuestoItem(models.Model):
    presupuesto = models.ForeignKey(Presupuesto, on_delete=models.CASCADE, related_name="items")
    descripcion = models.CharField("descripción", max_length=300)
    cantidad = models.DecimalField(max_digits=8, decimal_places=2, default=1)
    precio_unitario = models.DecimalField("precio unitario", max_digits=12, decimal_places=2, default=0)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return self.descripcion

    @property
    def subtotal(self) -> Decimal:
        return (self.cantidad * self.precio_unitario).quantize(Decimal("0.01"))


class Cobro(models.Model):
    """Un cobro (cuota) de un proyecto. Al marcarlo cobrado se crea el ingreso en Finanzas."""

    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        COBRADO = "cobrado", "Cobrado"

    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name="cobros")
    presupuesto = models.ForeignKey(Presupuesto, null=True, blank=True, on_delete=models.SET_NULL, related_name="cobros")
    descripcion = models.CharField("descripción", max_length=200)
    monto = models.DecimalField(max_digits=12, decimal_places=2)
    moneda = models.CharField(max_length=3, choices=Movimiento.Moneda.choices, default=Movimiento.Moneda.ARS)
    vencimiento = models.DateField()
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PENDIENTE)
    cobrado_el = models.DateField(null=True, blank=True)
    movimiento = models.ForeignKey(Movimiento, null=True, blank=True, on_delete=models.SET_NULL, related_name="cobros")

    class Meta:
        ordering = ["vencimiento", "id"]

    def __str__(self) -> str:
        return f"{self.descripcion} ({self.monto} {self.moneda})"

    @property
    def cliente(self):
        return self.proyecto.cliente

    def es_vencido(self, hoy: date | None = None) -> bool:
        return self.estado == self.Estado.PENDIENTE and self.vencimiento < (hoy or timezone.localdate())

    @classmethod
    def vencidos(cls, hoy: date | None = None):
        return cls.objects.filter(estado=cls.Estado.PENDIENTE, vencimiento__lt=hoy or timezone.localdate())

    def marcar_cobrado(self, fecha: date | None = None) -> Movimiento:
        """Pasa a cobrado y crea el ingreso; si ya estaba cobrado devuelve el mismo movimiento (idempotente)."""
        with transaction.atomic():
            actual = Cobro.objects.select_for_update().get(pk=self.pk)
            if actual.estado == self.Estado.COBRADO and actual.movimiento_id:
                self.refresh_from_db()
                return self.movimiento
            fecha = fecha or timezone.localdate()
            mov = Movimiento.objects.create(
                concepto=f"{self.descripcion} — {self.proyecto.nombre}"[:300], tipo=Movimiento.Tipo.INGRESO,
                monto=self.monto, moneda=self.moneda, categoria="Cobro", fecha=fecha,
                proyecto=self.proyecto, cliente=self.proyecto.cliente,
            )
            self.estado, self.cobrado_el, self.movimiento = self.Estado.COBRADO, fecha, mov
            self.save(update_fields=["estado", "cobrado_el", "movimiento"])
            return mov


class RegistroHoras(models.Model):
    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name="registros_horas")
    fecha = models.DateField(default=timezone.localdate)
    horas = models.DecimalField(max_digits=5, decimal_places=2)
    nota = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-fecha", "-id"]
        verbose_name = "registro de horas"
        verbose_name_plural = "registros de horas"

    def __str__(self) -> str:
        return f"{self.horas} h — {self.proyecto}"


class Seguimiento(models.Model):
    """Borrador de seguimiento por WhatsApp (S6). Solo se guarda y se muestra a Ulises: nunca se manda.
    Su existencia es lo que evita redactar dos veces al mismo lead/consulta dentro de la ventana."""

    class Tipo(models.TextChoices):
        LEAD = "lead", "Lead"
        CONSULTA = "consulta", "Consulta"

    tipo = models.CharField(max_length=8, choices=Tipo.choices)
    objeto_id = models.PositiveIntegerField()
    texto = models.TextField()
    creado = models.DateTimeField(default=timezone.now)
    # Ulises lo marcó como hecho (lo mandó o decidió no mandarlo) desde la bandeja del panel.
    resuelto = models.BooleanField(default=False)

    class Meta:
        ordering = ["-creado", "-id"]
        indexes = [models.Index(fields=["tipo", "objeto_id", "creado"], name="estudio_seg_obj_idx")]

    def __str__(self) -> str:
        return f"{self.tipo} #{self.objeto_id}"
