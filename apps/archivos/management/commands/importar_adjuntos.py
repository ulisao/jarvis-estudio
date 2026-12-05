"""Importa los paquetes de Instagram (zip o carpeta) como adjuntos de las piezas (S2).

Uso: ``python manage.py importar_adjuntos <ruta> [<ruta> ...]``

Estructuras reconocidas (en cualquier profundidad):
- Paquete plan: ``AAAA-MM-DD_Dia_Formato_Tema/`` -> clave ``plan-AAAA-MM-DD-formato-tema``.
- Paquete redes: ``carruseles/C1``, ``reels/R1``, ``secuencias/S1`` y ``historias/H1*.{png,txt}``
  -> clave ``redes-C1``, ``redes-R1``, ``redes-S1``, ``redes-H1``.
- ``00_Perfil_y_destacadas`` y ``destacadas``: se omiten (se suben a mano).
Los reels ya no están en el catálogo: si no existe la pieza se crea (formato reel, programado).
Idempotente: no duplica (pieza + nombre + tamaño). No pisa un caption ya cargado.
"""

from __future__ import annotations

import copy
import re
import struct
import tempfile
import unicodedata
import zipfile
from datetime import date
from pathlib import Path

from django.core.files import File
from django.core.management.base import BaseCommand, CommandError

from apps.archivos import servicios
from apps.estudio.models import PiezaContenido

PLAN_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})_([^_]+)_([^_]+)_(.+)$")
REDES_RE = re.compile(r"^([CRSH])(\d+)")
PADRES_REDES = {"carruseles", "reels", "secuencias"}
OMITIR = {"00_perfil_y_destacadas", "destacadas"}
FORMATO_REDES = {"C": "carrusel", "R": "reel", "S": "historia", "H": "historia"}
FORMATOS = {"carrusel", "historia", "reel", "post"}
ADJUNTOS_IMPORT_MAX_GB = 2  # tope del tamaño total descomprimido de un zip


def slug(texto: str) -> str:
    ascii_ = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_).strip("-")


def _archivos(carpeta: Path) -> list[Path]:
    return sorted((p for p in carpeta.iterdir() if p.is_file() and not p.is_symlink()), key=lambda p: p.name.lower())


def _grupo(clave, formato, fecha, tema, archivos, origen):
    return {"clave": clave, "formato": formato, "fecha": fecha, "tema": tema, "archivos": archivos, "origen": origen}


def escanear(raiz: Path, grupos: list, notas: list, sin_pieza: list) -> None:
    """Recorre `raiz` y agrega a `grupos` los grupos de archivos reconocidos."""
    if not raiz.is_dir() or raiz.name.startswith("__MACOSX"):
        return
    nombre = raiz.name
    m = PLAN_RE.match(nombre)
    if nombre.lower() in OMITIR:
        notas.append(f"Omitida {nombre}: perfil y destacadas se suben a mano.")
        return
    if m:
        fecha, _dia, formato, tema = m.groups()
        formato = formato.lower()
        formato = formato[:-1] if formato.endswith("s") else formato
        try:
            f = date.fromisoformat(fecha)
        except ValueError:
            f = None
        if formato in FORMATOS and f is not None:
            grupos.append(_grupo(f"plan-{fecha}-{formato}-{slug(tema)}", formato, f, tema.replace("_", " "),
                                 _archivos(raiz), nombre))
        else:
            sin_pieza.append(nombre)
        return
    if raiz.parent.name in PADRES_REDES and (r := REDES_RE.match(nombre)):
        letra, n = r.groups()
        grupos.append(_grupo(f"redes-{letra}{n}", FORMATO_REDES[letra], None, f"{letra}{n}", _archivos(raiz), nombre))
        return
    if nombre == "historias":
        por_clave: dict[str, list[Path]] = {}
        for p in _archivos(raiz):
            if r := REDES_RE.match(p.name):
                por_clave.setdefault(f"redes-H{r.group(2)}", []).append(p)
        for clave, archivos in por_clave.items():
            grupos.append(_grupo(clave, "historia", None, clave.removeprefix("redes-"), archivos, f"historias/{clave[6:]}"))
        return
    for hijo in sorted(p for p in raiz.iterdir() if p.is_dir() and not p.is_symlink()):
        escanear(hijo, grupos, notas, sin_pieza)


def _nombre_local(z: zipfile.ZipFile, info: zipfile.ZipInfo) -> str:
    """Nombre del header local de la entrada (UTF-8 si su flag lo marca, si no cp437)."""
    z.fp.seek(info.header_offset)
    header = z.fp.read(30)
    flags, largo = struct.unpack("<H", header[6:8])[0], struct.unpack("<H", header[26:28])[0]
    crudo = z.fp.read(largo)
    return crudo.decode("utf-8" if flags & 0x800 else "cp437", errors="replace")


def _extraer(z: zipfile.ZipFile, destino: str) -> None:
    """`extractall` tolerante: zips de Windows/Mac traen nombres con tildes mal escritos en el índice
    central ("Empez+í" contra "Empezá" del header local: BadZipFile "differ"). Ahí se usa el nombre
    del header local, que es el bueno; `extract` sigue limpiando rutas absolutas y ".."."""
    for info in z.infolist():
        local = _nombre_local(z, info)
        if local != info.orig_filename:
            info = copy.copy(info)
            info.orig_filename = local
            info.filename = local.replace("\\", "/")
        z.extract(info, destino)


class Command(BaseCommand):
    help = "Importa zips o carpetas de los paquetes de Instagram como adjuntos de las piezas (idempotente)."

    def add_arguments(self, parser):
        parser.add_argument("rutas", nargs="+", help="Zip o carpeta extraída de un paquete.")

    def handle(self, *args, **opts):
        self.stats = {"encontradas": 0, "creadas": 0, "adjuntados": 0, "existentes": 0, "omitidos": 0,
                      "captions": 0}
        self.sin_pieza: list[str] = []
        for ruta in opts["rutas"]:
            ruta = Path(ruta)
            if ruta.is_file() and zipfile.is_zipfile(ruta):
                with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(ruta) as z:
                    total = sum(i.file_size for i in z.infolist())
                    if total > ADJUNTOS_IMPORT_MAX_GB * 1024**3:
                        raise CommandError(
                            f"{ruta.name}: tamaño descomprimido {total / 1024**3:.2f} GB "
                            f"supera el tope de {ADJUNTOS_IMPORT_MAX_GB} GB.")
                    _extraer(z, tmp)
                    self._importar(ruta.name, Path(tmp))
            elif ruta.is_dir():
                self._importar(ruta.name, ruta)
            else:
                raise CommandError(f"{ruta}: no es un zip ni una carpeta.")
        s = self.stats
        self.stdout.write(
            f"Resumen: piezas encontradas: {s['encontradas']}, creadas: {s['creadas']}; "
            f"archivos adjuntados: {s['adjuntados']}, ya existentes: {s['existentes']}, omitidos: {s['omitidos']}; "
            f"captions cargados: {s['captions']}; carpetas sin pieza: {len(self.sin_pieza)}")
        for nombre in self.sin_pieza:
            self.stdout.write(f"  sin pieza: {nombre}")

    def _importar(self, origen: str, raiz: Path) -> None:
        grupos, notas, sin_pieza = [], [], []
        escanear(raiz, grupos, notas, sin_pieza)
        self.sin_pieza += sin_pieza
        self.stdout.write(f"== {origen}: {len(grupos)} carpetas de piezas")
        for nota in notas:
            self.stdout.write(f"  {nota}")
        for g in grupos:
            self._grupo(g)

    def _pieza(self, g) -> PiezaContenido | None:
        pieza = PiezaContenido.objects.filter(clave_catalogo=g["clave"]).first()
        if pieza is not None:
            self.stats["encontradas"] += 1
            return pieza
        if g["formato"] != "reel":
            self.sin_pieza.append(f"{g['origen']} ({g['clave']})")
            return None
        self.stats["creadas"] += 1
        return PiezaContenido.objects.create(
            clave_catalogo=g["clave"], formato="reel", estado=PiezaContenido.Estado.PROGRAMADO,
            idea=f"Reel {g['tema']}"[:300], tema=g["tema"][:40], fecha=g["fecha"])

    def _grupo(self, g) -> None:
        pieza = self._pieza(g)
        if pieza is None:
            return
        existentes = {(a.nombre, a.tamano) for a in servicios.adjuntos_de(pieza)}
        for ruta in g["archivos"]:
            tamano = ruta.stat().st_size
            if (ruta.name, tamano) in existentes:
                self.stats["existentes"] += 1
                continue
            try:
                with open(ruta, "rb") as fh:
                    servicios.crear_adjunto(pieza, File(fh, name=ruta.name), nombre=ruta.name)
            except servicios.ArchivoInvalido as exc:
                self.stats["omitidos"] += 1
                self.stdout.write(f"  omitido: {exc}")
                continue
            self.stats["adjuntados"] += 1
        if not pieza.caption:
            caption = next((p for p in g["archivos"] if p.name == "caption.txt" or p.name.endswith("_caption.txt")), None)
            if caption is not None:
                texto = caption.read_text(encoding="utf-8", errors="replace").strip()
                if texto:
                    pieza.caption = texto
                    pieza.save(update_fields=["caption"])
                    self.stats["captions"] += 1
