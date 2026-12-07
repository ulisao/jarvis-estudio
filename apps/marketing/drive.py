"""Google Drive mínimo (API v3 con httpx) para la entrega semanal y la carpeta de videos crudos.

Usa la misma credencial OAuth de Google que el calendario (`apps.personal.calendar`, una sola cuenta,
refresh token cifrado). Desde 2026-12 el consentimiento pide también el scope `drive`: hay que volver a
correr `manage.py google_calendar_auth` una vez para sumarlo (si no, Drive responde 403).

Estructura en el Drive de Ulises (se crea sola):

    <DRIVE_CARPETA_RAIZ>/                      "Jarvis · Estudio Baretta"
        Entrada/                               subí acá los videos crudos (celular)
            procesados/                        Jarvis los mueve acá después de editarlos
        Semana 2026-12-07/                     una por semana (lunes)
            Brief del radar  · Ideas · Guiones de reels   (Google Docs)
            Piezas/<idea>/01.png …
            Videos/<nombre>-editado.mp4 + .srt

Nunca borra nada en Drive (el backup manda a la papelera solo sus copias viejas). Los errores no incluyen tokens.
"""

from __future__ import annotations

import json
import logging
import mimetypes
from pathlib import Path
from typing import Any

import httpx
from django.conf import settings

log = logging.getLogger(__name__)

API = "https://www.googleapis.com/drive/v3"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
CARPETA = "application/vnd.google-apps.folder"
DOC = "application/vnd.google-apps.document"
TIMEOUT = httpx.Timeout(60.0, connect=10.0)
TIMEOUT_SUBIDA = httpx.Timeout(900.0, connect=15.0)
CAMPOS = "id,name,mimeType,webViewLink,size,parents"


class DriveError(RuntimeError):
    """Drive respondió mal o no hay credencial. Nunca incluye tokens."""


def _token(forzar: bool = False) -> str:
    from apps.personal import calendar as gcal

    try:
        return gcal.access_token(force_refresh=forzar)
    except gcal.CalendarError as exc:
        raise DriveError("Google sin autorizar: corré manage.py google_calendar_auth (ahora incluye Drive)") from exc


def configurado() -> bool:
    from apps.personal.models import GoogleCredential

    cred = GoogleCredential.objects.filter(pk=1).first()
    return bool(cred and cred.refresh_token_enc and "auth/drive" in (cred.scopes or ""))


def raiz_nombre() -> str:
    return str(getattr(settings, "DRIVE_CARPETA_RAIZ", "") or "Jarvis · Estudio Baretta")


def _q(texto: str) -> str:
    return texto.replace("\\", "\\\\").replace("'", "\\'")


class Drive:
    def __init__(self, *, http: httpx.Client | None = None) -> None:
        self.http = http or httpx.Client(timeout=TIMEOUT)

    # --- requests -------------------------------------------------------------------------------

    def _req(self, method: str, url: str, **kw: Any) -> httpx.Response:
        token = _token()
        for intento in range(2):
            headers = {**kw.pop("headers", {}), "Authorization": f"Bearer {token}"}
            try:
                resp = self.http.request(method, url, headers=headers, **kw)
            except httpx.HTTPError as exc:
                raise DriveError(f"Drive: error de red ({type(exc).__name__})") from None
            if resp.status_code == 401 and intento == 0:
                token = _token(forzar=True)
                kw["headers"] = {k: v for k, v in headers.items() if k != "Authorization"}
                continue
            if resp.status_code >= 400:
                detalle = ""
                try:
                    detalle = str((resp.json().get("error") or {}).get("message") or "")[:200]
                except ValueError:
                    pass
                if resp.status_code == 403 and "scope" in detalle.lower():
                    detalle = "falta el permiso de Drive: corré manage.py google_calendar_auth de nuevo"
                raise DriveError(f"Drive respondió {resp.status_code}: {detalle}")
            return resp
        raise DriveError("Drive: sin autorización")

    def _json(self, method: str, url: str, **kw: Any) -> dict[str, Any]:
        data = self._req(method, url, **kw).json()
        return data if isinstance(data, dict) else {}

    # --- carpetas y archivos --------------------------------------------------------------------

    def buscar(self, nombre: str, padre: str | None, *, mime: str | None = None) -> dict[str, Any] | None:
        q = [f"name = '{_q(nombre)}'", "trashed = false"]
        if padre:
            q.append(f"'{_q(padre)}' in parents")
        if mime:
            q.append(f"mimeType = '{mime}'")
        data = self._json("GET", f"{API}/files", params={"q": " and ".join(q), "fields": f"files({CAMPOS})", "pageSize": 10})
        archivos = data.get("files") or []
        return archivos[0] if archivos else None

    def carpeta(self, nombre: str, padre: str | None = None) -> dict[str, Any]:
        """La carpeta `nombre` dentro de `padre` (la crea si no existe)."""
        existente = self.buscar(nombre, padre, mime=CARPETA)
        if existente:
            return existente
        meta: dict[str, Any] = {"name": nombre, "mimeType": CARPETA}
        if padre:
            meta["parents"] = [padre]
        return self._json("POST", f"{API}/files", params={"fields": CAMPOS}, json=meta)

    def raiz(self) -> dict[str, Any]:
        return self.carpeta(raiz_nombre())

    def listar(self, padre: str, *, solo_videos: bool = False) -> list[dict[str, Any]]:
        q = [f"'{_q(padre)}' in parents", "trashed = false", f"mimeType != '{CARPETA}'"]
        if solo_videos:
            q.append("mimeType contains 'video/'")
        data = self._json(
            "GET", f"{API}/files",
            params={"q": " and ".join(q), "fields": f"files({CAMPOS},createdTime)", "pageSize": 50, "orderBy": "createdTime"},
        )
        return [f for f in data.get("files") or [] if isinstance(f, dict) and f.get("id")]

    def subir_texto_como_doc(self, nombre: str, texto: str, padre: str, *, reemplazar: str | None = None) -> dict[str, Any]:
        """Sube texto plano convertido a Google Doc (se lee cómodo en el celular)."""
        meta = {"name": nombre, "mimeType": DOC, "parents": [padre]}
        cuerpo = texto.encode("utf-8")
        if reemplazar:
            return self._multipart("PATCH", f"{UPLOAD}/{reemplazar}", {"name": nombre}, cuerpo, "text/plain")
        return self._multipart("POST", UPLOAD, meta, cuerpo, "text/plain")

    def _multipart(self, method: str, url: str, meta: dict[str, Any], cuerpo: bytes, mime: str) -> dict[str, Any]:
        limite = "jarvis-limite-7b1f"
        partes = (
            f"--{limite}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(meta)}\r\n"
            f"--{limite}\r\nContent-Type: {mime}\r\n\r\n"
        ).encode() + cuerpo + f"\r\n--{limite}--".encode()
        return self._json(
            method, url, params={"uploadType": "multipart", "fields": CAMPOS},
            headers={"Content-Type": f"multipart/related; boundary={limite}"}, content=partes,
        )

    def subir_archivo(self, ruta: Path, padre: str, nombre: str | None = None) -> dict[str, Any]:
        """Subida resumable (sirve para videos grandes): un POST para la sesión y un PUT con el archivo."""
        nombre = nombre or ruta.name
        mime = mimetypes.guess_type(nombre)[0] or "application/octet-stream"
        existente = self.buscar(nombre, padre)
        if existente:
            return existente
        sesion = self._req(
            "POST", UPLOAD, params={"uploadType": "resumable", "fields": CAMPOS},
            headers={"X-Upload-Content-Type": mime, "Content-Type": "application/json; charset=UTF-8"},
            json={"name": nombre, "parents": [padre]},
        )
        destino = sesion.headers.get("Location")
        if not destino:
            raise DriveError("Drive no devolvió la URL de subida")
        with ruta.open("rb") as fh:
            try:
                resp = self.http.put(destino, content=fh, headers={"Content-Type": mime}, timeout=TIMEOUT_SUBIDA)
            except httpx.HTTPError as exc:
                raise DriveError(f"Drive: se cortó la subida ({type(exc).__name__})") from None
        if resp.status_code >= 400:
            raise DriveError(f"Drive respondió {resp.status_code} al subir {nombre}")
        return resp.json()

    def bajar(self, archivo_id: str, destino: Path) -> Path:
        token = _token()
        destino.parent.mkdir(parents=True, exist_ok=True)
        try:
            with self.http.stream(
                "GET", f"{API}/files/{archivo_id}", params={"alt": "media"},
                headers={"Authorization": f"Bearer {token}"}, timeout=TIMEOUT_SUBIDA,
            ) as resp:
                if resp.status_code >= 400:
                    raise DriveError(f"Drive respondió {resp.status_code} al bajar el video")
                with destino.open("wb") as fh:
                    for chunk in resp.iter_bytes(1024 * 1024):
                        fh.write(chunk)
        except httpx.HTTPError as exc:
            raise DriveError(f"Drive: se cortó la descarga ({type(exc).__name__})") from None
        return destino

    def papelera(self, archivo_id: str) -> None:
        """Manda a la papelera de Drive (se recupera 30 días). Solo lo usa el backup con sus propios archivos."""
        self._req("PATCH", f"{API}/files/{archivo_id}", params={"fields": "id"}, json={"trashed": True})

    def mover(self, archivo_id: str, de: str, a: str) -> None:
        self._req("PATCH", f"{API}/files/{archivo_id}", params={"addParents": a, "removeParents": de, "fields": "id"}, json={})

    def link(self, archivo: dict[str, Any]) -> str:
        if archivo.get("webViewLink"):
            return str(archivo["webViewLink"])
        if archivo.get("mimeType") == CARPETA:
            return f"https://drive.google.com/drive/folders/{archivo.get('id')}"
        return f"https://drive.google.com/file/d/{archivo.get('id')}/view"
