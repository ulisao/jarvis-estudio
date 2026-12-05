"""Almacén de fotos de Instagram en disco (puerto `InstagramPhotoStore`).

Archivos en `MEDIA_ROOT/instagram/<lead_id>/NN.<ext>` (NN = índice 0-based en la lista original). Reemplazo casi atómico: se
escribe en una carpeta temporal hermana y se intercambia; si algo falla se conserva
el set anterior. Con Pillow instalado se achica a 1600 px y ~1 MB; sin Pillow (o si
los bytes no se pueden decodificar) se guarda tal cual.

La foto de perfil (leads-ig) va aparte, en `MEDIA_ROOT/instagram/perfiles/<lead_id>.<ext>`
(`save_foto_perfil`): así reemplazar los posts no la borra y no se mezcla con las fotos que
usan otras partes del CRM.
"""

from __future__ import annotations

import io
import logging
import shutil
import uuid
from pathlib import Path

from django.conf import settings

logger = logging.getLogger(__name__)

MAX_PHOTOS = 9
MAX_RAW_BYTES = 5 * 1024 * 1024
TARGET_BYTES = 1_000_000
MAX_SIDE = 1600
_QUALITIES = (82, 70, 58, 46, 34)


def detect_extension(data: bytes) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return "jpg"


def _optimize(data: bytes) -> tuple[bytes, str]:
    """Devuelve (bytes, extensión). Achica con Pillow si está; si no, tal cual."""
    ext = detect_extension(data)
    try:
        from PIL import Image
    except ImportError:
        return data, ext
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.load()
            if max(img.size) <= MAX_SIDE and len(data) <= TARGET_BYTES:
                return data, ext
            img = img.copy()
        img.thumbnail((MAX_SIDE, MAX_SIDE))
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
        out = data
        for quality in _QUALITIES:
            buf = io.BytesIO()
            img.save(buf, "WEBP", quality=quality)
            out = buf.getvalue()
            if len(out) <= TARGET_BYTES:
                break
        return out, "webp"
    except Exception:  # noqa: BLE001 — bytes que Pillow no entiende: se guardan como vinieron
        logger.warning("No se pudo procesar una foto con Pillow; se guarda tal cual")
        return data, ext


def _write_file(path: Path, data: bytes) -> None:
    path.write_bytes(data)


def _move_dir(src: Path, dst: Path) -> None:
    src.rename(dst)


class DjangoInstagramPhotoStore:
    def __init__(self) -> None:
        pass

    @property
    def root(self) -> Path:
        media = getattr(settings, "MEDIA_ROOT", None) or (Path(settings.BASE_DIR) / "media")
        return Path(media)

    def _base(self) -> Path:
        return self.root / "instagram"

    def save_instagram_photos(self, lead_id: int, images: list[bytes]) -> list[str]:
        base = self._base()
        final = base / str(lead_id)
        # (índice original en `images`, bytes, ext): el nombre conserva el índice (huecos ok)
        processed: list[tuple[int, bytes, str]] = []
        for idx, raw in enumerate(images):
            if idx >= MAX_PHOTOS:  # el tope vale para las posiciones originales 0..8
                break
            if not raw or len(raw) > MAX_RAW_BYTES:
                continue
            data, ext = _optimize(raw)
            processed.append((idx, data, ext))

        if not processed:
            self._remove(final)
            return []

        base.mkdir(parents=True, exist_ok=True)
        token = uuid.uuid4().hex[:8]
        tmp = base / f".tmp-{lead_id}-{token}"
        old = base / f".old-{lead_id}-{token}"
        names: list[str] = []
        try:
            tmp.mkdir()
            for idx, data, ext in processed:
                name = f"{idx:02d}.{ext}"
                _write_file(tmp / name, data)
                names.append(name)
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise

        had_previous = final.exists()
        try:
            if had_previous:
                _move_dir(final, old)
            _move_dir(tmp, final)
        except BaseException:
            if had_previous and old.exists() and not final.exists():
                _move_dir(old, final)
            shutil.rmtree(tmp, ignore_errors=True)
            raise
        shutil.rmtree(old, ignore_errors=True)
        return [f"instagram/{lead_id}/{n}" for n in names]

    def save_foto_perfil(self, lead_id: int, data: bytes) -> str:
        """Guarda la foto de perfil del lead (reemplaza la anterior, aunque cambie la extensión) y
        devuelve su ruta relativa a `MEDIA_ROOT`; `""` si no hay bytes o pasan el tope."""
        if not data or len(data) > MAX_RAW_BYTES:
            return ""
        data, ext = _optimize(data)
        carpeta = self._base() / "perfiles"
        carpeta.mkdir(parents=True, exist_ok=True)
        final = carpeta / f"{lead_id}.{ext}"
        tmp = carpeta / f".tmp-{lead_id}-{uuid.uuid4().hex[:8]}.{ext}"
        try:
            _write_file(tmp, data)
            tmp.replace(final)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        for vieja in carpeta.glob(f"{lead_id}.*"):
            if vieja != final:
                vieja.unlink(missing_ok=True)
        return f"instagram/perfiles/{lead_id}.{ext}"

    def instagram_photos(self, lead_id: int) -> list[str]:
        folder = self._base() / str(lead_id)
        try:
            files = sorted(p for p in folder.iterdir() if p.is_file())
        except OSError:
            return []
        return [str(p) for p in files]

    @staticmethod
    def _remove(folder: Path) -> None:
        if folder.exists():
            shutil.rmtree(folder, ignore_errors=True)
