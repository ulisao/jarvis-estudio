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
    # Crítica automática del guion (critico.py): puntajes, problemas, veredicto y rondas.
    critica = models.JSONField(default=dict, blank=True)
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
        COMPETENCIA = "competencia", "Competencia directa"
        REFERENTE = "referente", "Referente del sector"
        # 2026-12: cuentas de otros rubros que aportan formatos y ganchos transferibles.
        NEGOCIOS = "negocios", "Contenido de negocios"
        MARKETING = "marketing", "Marketing y ventas"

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
    # Rendimiento relativo (2026-12, `radar.marcar_outliers`): con qué se comparó y cuánto creerle.
    metrica = models.CharField(max_length=12, blank=True)  # "vistas" | "interaccion"
    mediana_ref = models.FloatField(null=True, blank=True)
    muestra = models.PositiveSmallIntegerField(null=True, blank=True)
    confianza = models.CharField(max_length=5, blank=True)  # alta | media | baja
    motivo = models.CharField(max_length=200, blank=True)
    # Portada (URL firmada del CDN de Instagram, vence en días) y duración del video si la hay.
    imagen_url = models.URLField(max_length=1000, blank=True)
    duracion_s = models.FloatField(null=True, blank=True)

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


class AnalisisPost(models.Model):
    """Desarme de un post que rindió mucho más de lo normal para su cuenta (2026-12, `analisis.py`).

    Lo escribe Haiku con el caption y la portada. Es una hipótesis sobre por qué funcionó, no una
    verdad: los patrones salen de juntar muchos análisis de cuentas distintas."""

    post = models.OneToOneField(PostReferencia, on_delete=models.CASCADE, related_name="analisis")
    gancho = models.CharField(max_length=300, blank=True)
    tipo_gancho = models.CharField(max_length=30, blank=True)
    estructura = models.CharField(max_length=30, blank=True)
    intencion = models.CharField(max_length=20, blank=True)
    cta = models.CharField(max_length=20, blank=True)
    formato_visual = models.CharField(max_length=30, blank=True)
    recursos = models.JSONField(default=list, blank=True)  # recursos visuales/narrativos (lista corta)
    estilo_visual = models.TextField(blank=True)  # composición, tipografía, color, de la portada
    tema = models.CharField(max_length=80, blank=True)
    por_que = models.TextField(blank=True)
    adaptacion = models.TextField(blank=True)  # cómo lo usaría Estudio Baretta, sin copiar
    con_imagen = models.BooleanField(default=False)
    datos = models.JSONField(default=dict, blank=True)  # salida completa validada
    usd = models.DecimalField(max_digits=8, decimal_places=4, default=0)
    error = models.CharField(max_length=200, blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado"]
        verbose_name = "análisis de post"
        verbose_name_plural = "análisis de posts"

    def __str__(self) -> str:
        return f"Análisis {self.post}"

    @property
    def legible(self) -> dict[str, str]:
        """Las categorías con nombre para el panel ("perdida" → "Plata o tiempo que se pierde")."""
        from .analisis import etiquetas

        return etiquetas(self)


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


# --- Contenido completo (2026-12): guiones de reels, videos editados y entrega en Drive ------------


class GuionReel(models.Model):
    """Guion de un reel donde Ulises sale hablando (los graba él; el agente solo escribe el guion)."""

    semana = models.DateField(db_index=True)  # lunes de la semana
    numero = models.PositiveSmallIntegerField(default=1)
    titulo = models.CharField(max_length=200)
    gancho = models.CharField(max_length=300, blank=True)
    guion = models.TextField()  # Markdown: gancho, desarrollo por tomas, cierre, texto en pantalla
    caption = models.TextField(blank=True)
    duracion_s = models.PositiveSmallIntegerField(null=True, blank=True)
    usd = models.DecimalField(max_digits=8, decimal_places=4, default=0)
    grabado = models.BooleanField(default=False)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-semana", "numero"]
        constraints = [models.UniqueConstraint(fields=["semana", "numero"], name="guion_reel_semana_numero")]
        verbose_name = "guion de reel"
        verbose_name_plural = "guiones de reels"

    def __str__(self) -> str:
        return f"{self.semana:%Y-%m-%d} #{self.numero} {self.titulo}"


class VideoEditado(models.Model):
    """Un video crudo (de la carpeta Entrada de Drive o subido a mano) y su versión editada:
    vertical 1080x1920, sin silencios, audio normalizado y subtítulos quemados."""

    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        PROCESANDO = "procesando", "Procesando"
        LISTO = "listo", "Listo"
        FALLIDO = "fallido", "Fallido"

    origen_drive_id = models.CharField(max_length=200, blank=True, db_index=True)
    nombre = models.CharField(max_length=255)
    estado = models.CharField(max_length=12, choices=Estado.choices, default=Estado.PENDIENTE)
    semana = models.DateField(null=True, blank=True)
    duracion_original_s = models.FloatField(null=True, blank=True)
    duracion_final_s = models.FloatField(null=True, blank=True)
    # Rutas relativas a MEDIA_ROOT (video/<id>/...): editado.mp4, subtitulos.srt, transcripcion.txt
    archivos = models.JSONField(default=list, blank=True)
    transcripcion = models.TextField(blank=True)
    caption = models.TextField(blank=True)
    drive_link = models.URLField(max_length=500, blank=True)
    error = models.TextField(blank=True)
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-creado"]
        verbose_name = "video editado"
        verbose_name_plural = "videos editados"

    def __str__(self) -> str:
        return f"{self.nombre} ({self.estado})"


class EntregaSemanal(models.Model):
    """La carpeta de Drive de una semana (brief, ideas, guiones, piezas y videos)."""

    semana = models.DateField(unique=True)  # lunes
    carpeta_id = models.CharField(max_length=200, blank=True)
    link = models.URLField(max_length=500, blank=True)
    # {clave: drive_file_id} de lo ya subido, para no duplicar si se corre dos veces
    subidos = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True)
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-semana"]
        verbose_name = "entrega semanal"
        verbose_name_plural = "entregas semanales"

    def __str__(self) -> str:
        return f"Entrega {self.semana:%Y-%m-%d}"


class SlotPublicacion(models.Model):
    """Un lugar del plan semanal: qué formato sale qué día y a qué hora, y por qué."""

    class Formato(models.TextChoices):
        REEL = "reel", "Reel"
        CARRUSEL = "carrusel", "Carrusel"
        HISTORIA = "historia", "Historia"
        POST = "post", "Post"

    class Estado(models.TextChoices):
        SUGERIDO = "sugerido", "Sugerido"
        LISTO = "listo", "Listo"
        PUBLICADO = "publicado", "Publicado"
        SALTEADO = "salteado", "Salteado"

    semana = models.DateField(db_index=True)  # lunes
    fecha = models.DateField()
    hora = models.TimeField()
    formato = models.CharField(max_length=10, choices=Formato.choices)
    pilar = models.CharField(max_length=20, blank=True)
    motivo = models.CharField(max_length=300, blank=True)
    pieza = models.ForeignKey(
        "estudio.PiezaContenido", null=True, blank=True, on_delete=models.SET_NULL, related_name="slots"
    )
    guion = models.ForeignKey(GuionReel, null=True, blank=True, on_delete=models.SET_NULL, related_name="slots")
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.SUGERIDO)
    avisado = models.DateTimeField(null=True, blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["fecha", "hora"]
        verbose_name = "lugar del plan"
        verbose_name_plural = "plan de publicación"

    def __str__(self) -> str:
        return f"{self.fecha:%a %d/%m} {self.hora:%H:%M} {self.formato}"


class Tendencia(models.Model):
    """Lo que está explotando en el nicho (por hashtag) y los sonidos que se repiten en esos reels."""

    class Tipo(models.TextChoices):
        POST = "post", "Post"
        REEL = "reel", "Reel"
        SONIDO = "sonido", "Sonido"

    semana = models.DateField(db_index=True)
    tipo = models.CharField(max_length=8, choices=Tipo.choices)
    fuente = models.CharField(max_length=120, blank=True)  # #hashtag
    shortcode = models.CharField(max_length=40, blank=True)
    url = models.URLField(max_length=300, blank=True)
    cuenta = models.CharField(max_length=60, blank=True)
    caption = models.TextField(blank=True)
    fecha = models.DateTimeField(null=True, blank=True)
    likes = models.IntegerField(null=True, blank=True)
    comentarios = models.IntegerField(null=True, blank=True)
    vistas = models.IntegerField(null=True, blank=True)
    puntaje = models.FloatField(default=0)  # interacción por día desde que salió
    audio_id = models.CharField(max_length=60, blank=True)
    cancion = models.CharField(max_length=200, blank=True)
    artista = models.CharField(max_length=200, blank=True)
    usos = models.PositiveIntegerField(default=0)  # sonidos: en cuántos reels virales aparece
    idea = models.TextField(blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-semana", "tipo", "-puntaje"]
        constraints = [
            models.UniqueConstraint(
                fields=["semana", "tipo", "shortcode", "audio_id"], name="tendencia_semana_tipo_unica"
            )
        ]
        verbose_name = "tendencia"
        verbose_name_plural = "tendencias"

    def __str__(self) -> str:
        if self.tipo == self.Tipo.SONIDO:
            return f"♪ {self.cancion} — {self.artista} ({self.usos})"
        return f"{self.tipo} @{self.cuenta} {self.puntaje:.0f}"


class PublicacionProgramada(models.Model):
    """Una pieza aprobada por Ulises que Jarvis sube a Instagram (2026-12).

    Se crea solo al aprobar un render (`pipeline.aprobar`): sin aprobación no hay publicación.
    `cuando` = día y hora del plan (null: espera el botón "Publicar ahora"). La sube
    `publicar.publicar_pendientes()` cada 5 minutos si `IG_PUBLICAR_ACTIVO=true`.
    """

    class Estado(models.TextChoices):
        PROGRAMADA = "programada", "Programada"
        PUBLICANDO = "publicando", "Publicando"
        PUBLICADA = "publicada", "Publicada"
        ERROR = "error", "Error"
        CANCELADA = "cancelada", "Cancelada"

    render = models.OneToOneField(RenderPieza, on_delete=models.CASCADE, related_name="publicacion")
    pieza = models.ForeignKey("estudio.PiezaContenido", on_delete=models.CASCADE, related_name="programadas_ig")
    cuando = models.DateTimeField(null=True, blank=True, db_index=True)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PROGRAMADA)
    media_id = models.CharField(max_length=40, blank=True)
    permalink = models.URLField(max_length=300, blank=True)
    error = models.TextField(blank=True)
    intentos = models.PositiveSmallIntegerField(default=0)
    publicada_en = models.DateTimeField(null=True, blank=True)
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = [models.F("cuando").asc(nulls_last=True), "id"]
        verbose_name = "publicación programada"
        verbose_name_plural = "publicaciones programadas"

    def __str__(self) -> str:
        return f"{self.pieza} ({self.estado})"


class CredencialTikTok(models.Model):
    """La cuenta de TikTok del estudio conectada desde el panel (una sola fila, pk=1), tokens cifrados.

    El access token dura ~2 h y se renueva solo con el refresh token (~180 días, rota en cada renovación).
    """

    access_enc = models.TextField()
    refresh_enc = models.TextField()
    open_id = models.CharField(max_length=100, blank=True)
    nombre = models.CharField(max_length=150, blank=True)  # display_name de la cuenta
    scope = models.CharField(max_length=200, blank=True)
    vence_access = models.DateTimeField()
    vence_refresh = models.DateTimeField()
    conectado = models.DateTimeField(auto_now_add=True)
    renovado = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "credencial de TikTok"
        verbose_name_plural = "credencial de TikTok"

    def __str__(self) -> str:
        return f"TikTok ({self.nombre or self.open_id})"


class EnvioTikTok(models.Model):
    """Una publicación aprobada que Jarvis mandó como borrador a la bandeja de TikTok (2026-12).

    Modo borrador (`video.upload`, sin auditoría): TikTok le avisa a Ulises y él toca Publicar en la app.
    Solo reels (video) y carruseles/posts (fotos); las historias no van a TikTok.
    """

    class Estado(models.TextChoices):
        ENVIANDO = "enviando", "Enviando"
        EN_BANDEJA = "en_bandeja", "En tu bandeja de TikTok"
        PUBLICADO = "publicado", "Publicado"
        ERROR = "error", "Error"
        DESCARTADO = "descartado", "Descartado"

    class Tipo(models.TextChoices):
        VIDEO = "video", "Video"
        FOTOS = "fotos", "Fotos"

    publicacion = models.OneToOneField(PublicacionProgramada, on_delete=models.CASCADE, related_name="tiktok")
    tipo = models.CharField(max_length=5, choices=Tipo.choices)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.ENVIANDO)
    publish_id = models.CharField(max_length=64, blank=True)
    error = models.TextField(blank=True)
    intentos = models.PositiveSmallIntegerField(default=0)
    enviado_en = models.DateTimeField(null=True, blank=True)
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-creado"]
        verbose_name = "envío a TikTok"
        verbose_name_plural = "envíos a TikTok"

    def __str__(self) -> str:
        return f"TikTok: {self.publicacion.pieza} ({self.estado})"


class Ignorado(models.Model):
    """Lo que Ulises le dijo al radar que no mire más: una cuenta (de los virales) o un hashtag."""

    class Tipo(models.TextChoices):
        CUENTA = "cuenta", "Cuenta"
        HASHTAG = "hashtag", "Hashtag"

    tipo = models.CharField(max_length=8, choices=Tipo.choices)
    valor = models.CharField(max_length=100)  # usuario sin @ o hashtag sin #, en minúsculas
    motivo = models.CharField(max_length=300, blank=True)
    fuente = models.CharField(max_length=120, blank=True)  # cuentas: el hashtag que la trajo
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado"]
        verbose_name = "ignorado del radar"
        verbose_name_plural = "ignorados del radar"
        constraints = [models.UniqueConstraint(fields=["tipo", "valor"], name="marketing_ignorado_tipo_valor_uniq")]

    def __str__(self) -> str:
        return ("@" if self.tipo == self.Tipo.CUENTA else "#") + self.valor
