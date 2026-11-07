"""Limpieza: borrar un Adjunto borra su archivo; borrar el objeto padre borra sus adjuntos."""

from django.apps import apps
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models.signals import post_delete

from . import servicios
from .models import Adjunto


def _adjunto_borrado(sender, instance, **kwargs):
    nombre = instance.archivo.name
    # Recién al commit: un rollback no debe dejar la fila apuntando a un archivo ya borrado.
    transaction.on_commit(lambda: servicios.borrar_archivo(nombre))


def _padre_borrado(sender, instance, **kwargs):
    ct = ContentType.objects.get_for_model(sender)
    for adjunto in Adjunto.objects.filter(content_type=ct, object_id=instance.pk):
        adjunto.delete()  # dispara _adjunto_borrado


def conectar():
    post_delete.connect(_adjunto_borrado, sender=Adjunto, dispatch_uid="archivos_adjunto_borrado")
    for app_label, modelo in servicios.MODELOS.values():
        post_delete.connect(_padre_borrado, sender=apps.get_model(app_label, modelo),
                            dispatch_uid=f"archivos_padre_{app_label}_{modelo}")
