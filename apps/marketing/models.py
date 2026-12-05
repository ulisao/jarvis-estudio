"""Renders de las piezas de Instagram (12.M2): una fila por intento de generar una pieza."""

from django.db import models


class RenderPieza(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        RENDERIZANDO = "renderizando", "Renderizando"
        LISTO = "listo", "Listo"
        FALLIDO = "fallido", "Fallido"
        APROBADO = "aprobado", "Aprobado"
        RECHAZADO = "rechazado", "Rechazado"

    pieza = models.ForeignKey("estudio.PiezaContenido", on_delete=models.CASCADE, related_name="renders")
    version = models.PositiveIntegerField()
    guion = models.JSONField(default=dict, blank=True)
    estado = models.CharField(max_length=12, choices=Estado.choices, default=Estado.PENDIENTE)
    # Rutas relativas a MEDIA_ROOT, en orden (reel.mp4 o 01.png..NN.png).
    archivos = models.JSONField(default=list, blank=True)
    usd = models.DecimalField(max_digits=8, decimal_places=4, default=0)
    error = models.TextField(blank=True)
    motivo_rechazo = models.TextField(blank=True)
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["pieza_id", "-version"]
        constraints = [models.UniqueConstraint(fields=["pieza", "version"], name="render_pieza_version_unica")]
        verbose_name = "render de pieza"
        verbose_name_plural = "renders de piezas"

    def __str__(self) -> str:
        return f"{self.pieza_id} v{self.version} ({self.estado})"


# --- Radar de competencia y métricas de Instagram (2026-12) ----------------------------------------


class CuentaReferencia(models.Model):
    """Cuenta de Instagram que mira el radar semanal (competencia directa o referente)."""

    class Tipo(models.TextChoices):
        COMPETENCIA = "competencia", "Competencia"
        REFERENTE = "referente", "Referente"

    usuario = models.CharField(max_length=30, unique=True)
    nombre = models.CharField(max_length=120, blank=True)
    tipo = models.CharField(max_length=11, choices=Tipo.choices, default=Tipo.COMPETENCIA)
    activa = models.BooleanField(default=True)
    notas = models.TextField(blank=True)
    seguidores = models.PositiveIntegerField(null=True, blank=True)
    ultima_lectura = models.DateTimeField(null=True, blank=True)
    # Último problema al leerla ("privada", "no existe"...); vacío = la última lectura anduvo.
    error = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["usuario"]
        verbose_name = "cuenta de referencia"
        verbose_name_plural = "cuentas de referencia"

    def __str__(self) -> str:
        return f"@{self.usuario}"


class PostReferencia(models.Model):
    """Un post de una cuenta de referencia, con lo que Apify ve de afuera (likes, comentarios, vistas)."""

    cuenta = models.ForeignKey(CuentaReferencia, on_delete=models.CASCADE, related_name="posts")
    shortcode = models.CharField(max_length=40, unique=True)
    url = models.URLField(max_length=300, blank=True)
    tipo = models.CharField(max_length=20, blank=True)  # Image, Video, Sidecar
    es_reel = models.BooleanField(default=False)
    caption = models.TextField(blank=True)
    fecha = models.DateTimeField(null=True, blank=True)
    likes = models.IntegerField(null=True, blank=True)  # None si la cuenta oculta los likes
    comentarios = models.IntegerField(null=True, blank=True)
    vistas = models.IntegerField(null=True, blank=True)
    # Interacción contra la mediana de la cuenta (2.0 = el doble). Lo calcula `radar.marcar_outliers`.
    factor = models.FloatField(null=True, blank=True)
    es_outlier = models.BooleanField(default=False)
    leido = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-fecha", "-id"]
        verbose_name = "post de referencia"
        verbose_name_plural = "posts de referencia"

    def __str__(self) -> str:
        return f"@{self.cuenta.usuario} {self.shortcode}"

    def interaccion(self) -> int | None:
        """likes + 2 × comentarios (los comentarios cuestan más); None sin datos."""
        if self.likes is None and self.comentarios is None:
            return None
        return max(self.likes or 0, 0) + 2 * max(self.comentarios or 0, 0)


class BriefSemanal(models.Model):
    """Brief de mercado de una semana: lo escribe Sonnet con los datos del radar y tus métricas."""

    semana = models.DateField(unique=True)  # lunes de la semana
    markdown = models.TextField(blank=True)
    datos = models.JSONField(default=dict, blank=True)  # lo que se le pasó al modelo
    usd = models.DecimalField(max_digits=8, decimal_places=4, default=0)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-semana"]
        verbose_name = "brief semanal"
        verbose_name_plural = "briefs semanales"

    def __str__(self) -> str:
        return f"Brief {self.semana:%Y-%m-%d}"


class PublicacionIG(models.Model):
    """Una publicación del Instagram del estudio con sus métricas de la API de Instagram."""

    ig_id = models.CharField(max_length=40, unique=True)
    permalink = models.URLField(max_length=300, blank=True)
    shortcode = models.CharField(max_length=40, blank=True, db_index=True)
    tipo = models.CharField(max_length=20, blank=True)  # IMAGE, VIDEO, CAROUSEL_ALBUM
    producto = models.CharField(max_length=10, blank=True)  # FEED, REELS
    fecha = models.DateTimeField(null=True, blank=True)
    caption = models.TextField(blank=True)
    likes = models.PositiveIntegerField(null=True, blank=True)
    comentarios = models.PositiveIntegerField(null=True, blank=True)
    alcance = models.PositiveIntegerField(null=True, blank=True)
    guardados = models.PositiveIntegerField(null=True, blank=True)
    compartidos = models.PositiveIntegerField(null=True, blank=True)
    vistas = models.PositiveIntegerField(null=True, blank=True)
    interacciones = models.PositiveIntegerField(null=True, blank=True)
    tiempo_medio_ms = models.PositiveIntegerField(null=True, blank=True)  # solo reels
    pieza = models.ForeignKey(
        "estudio.PiezaContenido", null=True, blank=True, on_delete=models.SET_NULL, related_name="publicaciones_ig"
    )
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-fecha", "-id"]
        verbose_name = "publicación de Instagram"
        verbose_name_plural = "publicaciones de Instagram"

    def __str__(self) -> str:
        return self.permalink or self.ig_id


class CredencialInstagram(models.Model):
    """Token largo de la API de Instagram (una sola fila, pk=1), cifrado. Se renueva solo cada semana."""

    token_enc = models.TextField()
    vence = models.DateTimeField(null=True, blank=True)
    renovado = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "credencial de Instagram"
        verbose_name_plural = "credencial de Instagram"

    def __str__(self) -> str:
        return "Instagram (API)"
