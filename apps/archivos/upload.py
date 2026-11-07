"""Tope de tamaño al vuelo: un archivo que pasa `max_bytes()` se descarta sin guardarlo entero."""

from __future__ import annotations

from django.core.files.uploadhandler import FileUploadHandler, SkipFile

from . import servicios


class TopeArchivoHandler(FileUploadHandler):
    """Primer handler de la cadena. Corta (SkipFile) el archivo que excede el tope; no toca el resto del POST."""

    def __init__(self, request=None):
        super().__init__(request)
        self.excedidos: list[str] = []
        self._vistos = 0

    def new_file(self, field_name, file_name, *args, **kwargs):
        super().new_file(field_name, file_name, *args, **kwargs)
        self._vistos = 0

    def receive_data_chunk(self, raw_data, start):
        self._vistos += len(raw_data)
        if self._vistos > servicios.max_bytes():
            self.excedidos.append(self.file_name)
            raise SkipFile
        return raw_data

    def file_complete(self, file_size):
        return None
