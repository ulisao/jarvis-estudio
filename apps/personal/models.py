import re

from django.core.exceptions import ValidationError
from django.db import models

_NOTION_ID = re.compile(r"([0-9a-fA-F]{32}|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})")


def normalize_database_id(value: str) -> str:
    """Acepta el id suelto (con o sin guiones) o la URL entera de la base.

    `https://www.notion.so/mi-espacio/Academico-0123...cdef?v=9876...` → `0123...cdef`
    (el id de la base es el bloque de 32 caracteres antes de `?v=`; lo de después es la vista).
    """
    value = (value or "").strip()
    if not value:
        return ""
    path = value.split("?", 1)[0].rstrip("/")
    tail = path.rsplit("/", 1)[-1]
    matches = _NOTION_ID.findall(tail)
    if not matches:
        raise ValidationError("No encuentro un id de Notion (32 caracteres hexadecimales) en eso.")
    return matches[-1].replace("-", "").lower()


class NotionSource(models.Model):
    """Una base de "Mi Vida - Jarvis" que se lee para el contexto personal (4.P1)."""

    nombre = models.CharField(
        max_length=80, unique=True,
        help_text='Nombre que se muestra en el brief (ej. "Académico"). Es el `Item.base`.',
    )
    database_id = models.CharField(
        max_length=255, blank=True,
        help_text=(
            "Id de la base de Notion. Abrí la base como página completa y copiá el link: "
            "https://www.notion.so/&lt;espacio&gt;/&lt;Nombre&gt;-<b>0123456789abcdef0123456789abcdef</b>?v=... "
            "— el id son los 32 caracteres antes de <code>?v=</code>. Podés pegar la URL entera: "
            "se guarda solo el id. La base tiene que estar compartida con la integración."
        ),
    )
    prop_titulo = models.CharField(
        max_length=100, default="Nombre",
        help_text='Propiedad título ("Nombre" / "Name"). Si no existe se usa la propiedad de tipo título.',
    )
    prop_fecha = models.CharField(
        max_length=100, default="Fecha",
        help_text="Propiedad de tipo fecha (o fórmula que devuelva fecha). Los rangos usan inicio y fin.",
    )
    prop_estado = models.CharField(
        max_length=100, default="Estado", blank=True,
        help_text="Propiedad de estado (status, select o checkbox). Vacío = no se filtra por estado.",
    )
    estados_hechos = models.CharField(
        max_length=300, default="Hecho, Hecha, Listo, Completado, Terminado, Done",
        blank=True,
        help_text="Valores del estado que cuentan como terminado, separados por coma (sin distinguir "
        "mayúsculas). Un checkbox tildado siempre cuenta como terminado.",
    )
    activo = models.BooleanField(default=False, help_text="Solo se leen las bases activas con id.")
    orden = models.PositiveSmallIntegerField(default=0, help_text="Desempate al ordenar items de la misma hora.")
    escribible = models.BooleanField(
        default=False,
        help_text="Ulisao puede crear páginas en esta base (4.P3: Ideas, Compromisos y agenda, Académico). "
        'Solo crea: nunca edita ni borra. Para escribir alcanza con el id; "activo" es para leerla en el brief.',
    )

    class Meta:
        ordering = ["orden", "nombre"]
        verbose_name = "fuente de Notion"
        verbose_name_plural = "fuentes de Notion"

    def __str__(self) -> str:
        return self.nombre

    def estados_hechos_set(self) -> set[str]:
        return {v.strip().casefold() for v in self.estados_hechos.split(",") if v.strip()}

    def clean(self) -> None:
        self.database_id = normalize_database_id(self.database_id)
        if self.activo and not self.database_id:
            raise ValidationError({"activo": "Para activarla completá el id de la base."})


class GoogleCredential(models.Model):
    """Credencial OAuth de la única cuenta de Google (4.P2). Una sola fila (pk=1).

    Los tokens se guardan cifrados con Fernet (`apps.personal.calendar.encrypt`);
    la alta la hace `manage.py google_calendar_auth --code ...`.
    """

    refresh_token_enc = models.TextField()
    access_token_enc = models.TextField(blank=True, default="")
    expires_at = models.DateTimeField(null=True, blank=True)
    scopes = models.CharField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "credencial de Google Calendar"
        verbose_name_plural = "credencial de Google Calendar"

    def __str__(self) -> str:
        return "Google Calendar (autorizado)"
