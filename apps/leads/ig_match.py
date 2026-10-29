"""¿El perfil de Instagram es el del comercio? (leads-ig). Puro: sin red ni base.

    ev = evaluar(lead, perfil, fuente="google")   # Evaluacion(puntos, estado, senales, similitud)

`lead` es un `Lead` (o algo con `nombre`, `rubro`, `localidad`, `telefono`, `web`, `types`);
`perfil`, un `instagram.PerfilIG`; `fuente`: de dónde salió el usuario (`web`/`maps` = lo enlaza el
propio comercio; `google`).

Puntos (las constantes de abajo; los casos están en `tests/test_ig_match.py`):

- nombre: `PESO_NOMBRE` × similitud entre el nombre del lead y el nombre/usuario del perfil, sin
  acentos, sin relleno ("la", "de", "SRL") y sin las palabras de rubro ("Panadería", "Bar"); por
  debajo de `SIMILITUD_PISO` no suma nada. Si el nombre del lead es solo rubro ("Gimnasio"), vale
  `FACTOR_NOMBRE_GENERICO`: no distingue a un comercio de otro.
- localidad: el pueblo aparece en la bio, el nombre o el usuario.
- teléfono: los últimos `DIGITOS_TELEFONO` dígitos del lead están en la bio o en la web del perfil
  (un link de WhatsApp cuenta).
- web: la web del perfil es la del lead (mismo dominio; en redes, la misma página).
- rubro: la categoría, la bio, el nombre o el usuario hablan del rubro.
- enlace propio: la web del comercio (o su ficha de Maps) enlaza a este perfil.
- otra zona: la bio o el nombre mencionan otra provincia (o una ciudad grande de otra) y no el
  pueblo ni la provincia del lead. Una calle ("Salta 450", "Av. Mendoza") no cuenta.

Estado: `confirmado` desde `UMBRAL_CONFIRMADO`, `dudoso` desde `UMBRAL_DUDOSO`, si no
`no_encontrado`. Con los pesos elegidos, el nombre solo (aun con el rubro) no confirma: necesita el
pueblo; un enlace fuerte (teléfono, web o enlace propio) tampoco: necesita una señal más.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import lru_cache
from typing import Any, Iterable
from urllib.parse import urlsplit

from core.contracts import types as ct

from .instagram import PerfilIG
from .zona import normalizar

__all__ = [
    "CONFIRMADO",
    "DUDOSO",
    "NO_ENCONTRADO",
    "Evaluacion",
    "evaluar",
    "similitud_nombre",
]

CONFIRMADO = "confirmado"
DUDOSO = "dudoso"
NO_ENCONTRADO = "no_encontrado"
FUENTES_PROPIAS = ("web", "maps")

PESO_NOMBRE = 50
SIMILITUD_PISO = 0.4  # por debajo, los nombres no se parecen (dos strings cualquiera dan ~0,3)
FACTOR_NOMBRE_GENERICO = 0.5
PUNTOS_LOCALIDAD = 20
PUNTOS_TELEFONO = 55
PUNTOS_WEB = 55
PUNTOS_ENLACE_PROPIO = 55
PUNTOS_RUBRO = 10
PENALIDAD_OTRA_ZONA = 30
UMBRAL_CONFIRMADO = 65
UMBRAL_DUDOSO = 40
DIGITOS_TELEFONO = 6  # el número de abonado; el área y el 15 se escriben de mil maneras
SIMILITUD_TOKEN = 0.85  # dos palabras "son la misma" (plural, una letra de más)
SOBRANTE_CORTO = 3  # en un usuario, lo que queda al lado del nombre con hasta esto se ignora ("mj")

_RELLENO = frozenset({
    "la", "el", "los", "las", "lo", "de", "del", "y", "e", "en", "al", "a", "un", "una", "the", "and",
    "of", "by", "sa", "srl", "sas", "s", "hnos", "cia", "co",
})
_UNIVERSALES = frozenset({"oficial", "official", "ok", "ar", "arg", "store", "shop", "tienda", "local", "online"})
# Palabras que describen el tipo de comercio, no cuál es: en el nombre del lead no distinguen.
_GENERICAS = frozenset({
    "local", "tienda", "negocio", "comercio", "casa", "centro", "oficial", "store", "shop", "market",
    "estudio", "asociados", "consultora", "servicios", "grupo", "agencia",
    "bar", "cafe", "cafeteria", "coffee", "resto", "restaurante", "restaurant", "parrilla", "pizzeria",
    "heladeria", "panaderia", "confiteria", "rotiseria", "cerveceria", "bodegon", "comedor",
    "pasteleria", "sushi", "burger", "hamburgueseria", "food", "gastronomia",
    "ropa", "indumentaria", "boutique", "moda", "showroom", "calzado", "zapateria",
    "cosmetica", "cosmeticos", "perfumeria", "belleza", "beauty",
    "gimnasio", "gym", "fitness", "crossfit",
    "abogado", "abogados", "abogada", "juridico", "legal",
    "arquitecto", "arquitecta", "arquitectos", "arquitectura",
    "inmobiliaria", "propiedades", "bazar", "regaleria", "regalos", "muebleria", "muebles", "deco", "hogar",
    "suplementos", "deportivos", "nutricion",
    "ferreteria", "farmacia", "libreria", "kiosco", "maxikiosco", "almacen", "despensa", "verduleria",
    "carniceria", "polirrubro", "dietetica", "peluqueria", "barberia", "estetica", "spa", "optica",
    "veterinaria", "taller", "lavadero", "hotel", "hostel",
})
# Rubro (normalizado, como en `SearchTarget`) -> palabras que lo delatan en la categoría o la bio.
_PISTAS_RUBRO: dict[str, tuple[str, ...]] = {
    "gastronomia": (
        "restaurant", "restaurante", "resto", "cafe", "coffee", "bar", "pizza", "pizzeria", "food",
        "comida", "cocina", "bakery", "panaderia", "pasteleria", "parrilla", "cerveza", "cerveceria",
        "heladeria", "sushi", "burger", "hamburguesa", "delivery", "picada", "picadas", "rotiseria",
        "confiteria",
    ),
    "ropa": ("clothing", "fashion", "boutique", "apparel", "indumentaria", "moda", "ropa", "showroom", "jeans", "calzado"),
    "inmobiliaria": ("real estate", "inmobiliaria", "propiedades", "alquiler", "alquileres", "inmuebles", "corredor"),
    "gimnasio": ("gym", "fitness", "gimnasio", "crossfit", "entrenamiento", "training", "musculacion", "funcional"),
    "cosmeticos": ("beauty", "cosmetics", "cosmetica", "cosmeticos", "maquillaje", "makeup", "skincare", "perfumeria", "belleza"),
    "estudio de abogados": ("lawyer", "law", "legal", "abogado", "abogada", "abogados", "juridico", "derecho"),
    "estudio de arquitectura": (
        "architect", "architectural", "arquitecto", "arquitecta", "arquitectura", "interior design",
        "construccion", "diseno",
    ),
    "bazar": ("bazar", "home", "kitchen", "hogar", "cocina", "regalos", "deco"),
    "suplementos deportivos": ("supplement", "supplements", "suplementos", "nutrition", "nutricion", "proteina", "whey"),
    "regaleria": ("gift", "gifts", "regalos", "regaleria", "deco", "bazar"),
    "muebleria": ("furniture", "muebles", "muebleria", "home decor", "deco", "carpinteria", "amoblamientos"),
}
# Otra zona: provincias y algunas ciudades grandes, con su provincia.
_ZONAS: dict[str, str] = {
    **{p: p for p in (
        "buenos aires", "catamarca", "chaco", "chubut", "cordoba", "corrientes", "entre rios", "formosa",
        "jujuy", "la pampa", "la rioja", "mendoza", "misiones", "neuquen", "rio negro", "salta",
        "san juan", "san luis", "santa cruz", "santa fe", "santiago del estero", "tierra del fuego", "tucuman",
    )},
    "caba": "buenos aires", "capital federal": "buenos aires", "mar del plata": "buenos aires",
    "la plata": "buenos aires", "bahia blanca": "buenos aires", "rosario": "santa fe",
}
# "Salta 450", "Av. Mendoza", "calle Tucumán": calles, no lugares.
_NO_CALLE = r"(?<!calle )(?<!av )(?<!av\. )(?<!avenida )(?<!bv )(?<!bv\. )(?<!bulevar )(?<!pasaje )(?<!pje )(?<!pje\. )"
_TELEFONO_RE = re.compile(r"\+?\d[\d\s().\-]{5,}\d")
_HOSTS_SOCIALES = ("facebook.com", "fb.com", "instagram.com", "linktr.ee", "wa.me", "api.whatsapp.com", "tiktok.com")


@dataclass
class Evaluacion:
    puntos: int
    estado: str
    senales: list[str] = field(default_factory=list)
    similitud: float = 0.0


# --- texto -------------------------------------------------------------------------------


def _tokens(texto: Any) -> list[str]:
    return re.findall(r"[a-z0-9]+", normalizar(str(texto or "")))


def _compacto(texto: Any) -> str:
    return "".join(_tokens(texto))


def _menciona(texto: str, frase: str) -> bool:
    """`frase` (normalizada) aparece entera en `texto` (normalizado)."""
    return bool(frase) and re.search(rf"(?<![a-z0-9]){re.escape(frase)}(?![a-z0-9])", texto) is not None


def _ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio() if a and b else 0.0


def _partes_localidad(localidad: str) -> tuple[str, str]:
    """`("marcos juarez", "cordoba")` de `"Marcos Juárez, Córdoba"`."""
    partes = [normalizar(p) for p in str(localidad or "").split(",") if p.strip()]
    if not partes:
        return "", ""
    return partes[0], (partes[-1] if len(partes) > 1 else "")


@dataclass(frozen=True)
class _Nombre:
    """El nombre del lead partido para comparar."""

    tokens: tuple[str, ...]  # sin relleno
    claves: tuple[str, ...]  # lo que distingue al comercio (sin rubro ni palabras genéricas)
    ignorables: frozenset[str]  # lo que puede sobrar en el perfil sin que cambie el nombre
    pueblo: frozenset[str]  # palabras del pueblo ("marcos", "juarez", "marcosjuarez")

    @property
    def generico(self) -> bool:
        return not self.claves

    @property
    def base(self) -> str:
        return "".join(self.claves or self.tokens)


def _nombre(lead: Any) -> _Nombre:
    rubro = set(_tokens(getattr(lead, "rubro", "")))
    for tipo in getattr(lead, "types", None) or []:
        rubro.update(_tokens(tipo))
    pueblo, _ = _partes_localidad(getattr(lead, "localidad", ""))
    tokens = tuple(t for t in _tokens(getattr(lead, "nombre", "")) if t not in _RELLENO)
    genericos = {t for t in tokens if t in _GENERICAS or t in rubro}
    claves = tuple(t for t in tokens if t not in genericos and (len(t) >= 3 or not t.isdigit()))
    del_pueblo = {w for w in (*_tokens(pueblo), pueblo.replace(" ", "")) if w}
    ignorables = _RELLENO | _UNIVERSALES | genericos | rubro | del_pueblo
    return _Nombre(tokens, claves, frozenset(ignorables), frozenset(del_pueblo))


def _tokens_en_comun(a: Iterable[str], b: Iterable[str]) -> float:
    a, b = list(a), list(b)
    if not a or not b:
        return 0.0
    iguales = sum(1 for x in a if any(x == y or _ratio(x, y) >= SIMILITUD_TOKEN for y in b))
    return iguales / max(len(a), len(b))


def _solo_ignorables(resto: str, ignorables: frozenset[str]) -> bool:
    """`resto` (parte de un usuario compacto) se arma solo con palabras que no cambian el nombre."""
    palabras = tuple(sorted((w for w in ignorables if len(w) > 1), key=len, reverse=True))

    @lru_cache(maxsize=None)
    def armable(s: str) -> bool:
        if not s or (len(s) <= SOBRANTE_CORTO and s not in _GENERICAS):  # "mj" sí; "gym" o "bar" de otro rubro no
            return True
        return any(s.startswith(w) and armable(s[len(w):]) for w in palabras)

    return armable(resto)


def _similitud_usuario(nombre: _Nombre, usuario: str) -> float:
    compacto = re.sub(r"[^a-z0-9]", "", str(usuario or "").lower())
    base = nombre.base
    if not compacto or not base:
        return 0.0
    if len(base) >= 3 and base in compacto:
        antes, despues = compacto.split(base, 1)
        if _solo_ignorables(antes, nombre.ignorables) and _solo_ignorables(despues, nombre.ignorables):
            return 1.0
        return 0.6 + 0.3 * len(base) / len(compacto)  # el nombre está, pero con algo más
    return _ratio(base, compacto)


def _similitud_visible(nombre: _Nombre, visible: str) -> float:
    if not visible:
        return 0.0
    tokens = _tokens(visible)
    if nombre.generico:  # "Gimnasio" contra "Gimnasio Leones": se compara el rubro, sin el pueblo
        resto = [t for t in tokens if t not in _RELLENO and t not in _UNIVERSALES and t not in nombre.pueblo]
        return _tokens_en_comun(nombre.tokens, resto)
    return _tokens_en_comun(nombre.claves, [t for t in tokens if t not in nombre.ignorables])


def similitud_nombre(lead: Any, *, nombre_perfil: str = "", usuario: str = "") -> float:
    """0..1: cuánto se parece el nombre del lead al nombre visible o al usuario del perfil."""
    nombre = _nombre(lead)
    return max(_similitud_visible(nombre, nombre_perfil), _similitud_usuario(nombre, usuario))


# --- señales -----------------------------------------------------------------------------


def _telefono_coincide(telefono: str, *textos: str) -> bool:
    propio = ct.normalize_phone(telefono)
    if len(propio) < 8:
        return False
    cola = propio[-DIGITOS_TELEFONO:]
    for texto in textos:
        for match in _TELEFONO_RE.finditer(texto or ""):
            digitos = re.sub(r"\D", "", match.group())
            if len(digitos) >= DIGITOS_TELEFONO and digitos.endswith(cola):
                return True
    return False


def _clave_web(url: str) -> str:
    """Dominio sin `www.`; en una red social, dominio + página (`facebook.com/negocio`)."""
    texto = str(url or "").strip()
    if not texto:
        return ""
    if "://" not in texto:
        texto = "https://" + texto.lstrip("/")
    try:
        partes = urlsplit(texto)
        host = (partes.hostname or "").lower()
    except ValueError:
        return ""
    host = host.removeprefix("www.").removeprefix("m.")
    if any(host == h or host.endswith("." + h) for h in _HOSTS_SOCIALES):
        pagina = partes.path.strip("/").split("/")[0].lower() if partes.path.strip("/") else ""
        return f"{host}/{pagina}" if pagina else ""
    return host


def _misma_web(web_lead: str, web_perfil: str) -> bool:
    a, b = _clave_web(web_lead), _clave_web(web_perfil)
    return bool(a) and a == b


def _pistas_rubro(lead: Any) -> set[str]:
    rubro = normalizar(getattr(lead, "rubro", ""))
    pistas = set(_PISTAS_RUBRO.get(rubro, ()))
    for texto in [getattr(lead, "rubro", ""), *(getattr(lead, "types", None) or [])]:
        pistas.update(t for t in _tokens(texto) if len(t) >= 4 and t not in _RELLENO)
    return pistas


def _otra_zona(texto: str, pueblo: str, provincia: str) -> bool:
    if not provincia or _menciona(texto, pueblo) or _menciona(texto, provincia):
        return False
    for zona, su_provincia in _ZONAS.items():
        if su_provincia == provincia:
            continue
        if re.search(rf"{_NO_CALLE}(?<![a-z0-9]){re.escape(zona)}(?![a-z0-9])(?!\s*\d)", texto):
            return True
    return False


# --- evaluación --------------------------------------------------------------------------


def evaluar(lead: Any, perfil: PerfilIG, fuente: str) -> Evaluacion:
    """Puntúa el perfil contra el lead (ver el docstring del módulo)."""
    nombre = _nombre(lead)
    sim = similitud_nombre(lead, nombre_perfil=perfil.nombre, usuario=perfil.usuario)
    puntos = PESO_NOMBRE * max(0.0, (sim - SIMILITUD_PISO) / (1 - SIMILITUD_PISO))
    senales = [f"nombre {sim:.2f}"]
    if nombre.generico:
        puntos *= FACTOR_NOMBRE_GENERICO
        senales.append("nombre genérico")

    pueblo, provincia = _partes_localidad(getattr(lead, "localidad", ""))
    texto = normalizar(f"{perfil.nombre} {perfil.bio}")
    usuario = re.sub(r"[^a-z0-9]", "", perfil.usuario.lower())
    if pueblo and (_menciona(texto, pueblo) or pueblo.replace(" ", "") in usuario):
        puntos += PUNTOS_LOCALIDAD
        senales.append("localidad")
    if _telefono_coincide(getattr(lead, "telefono", ""), perfil.bio, perfil.web):
        puntos += PUNTOS_TELEFONO
        senales.append("teléfono")
    if _misma_web(getattr(lead, "web", ""), perfil.web):
        puntos += PUNTOS_WEB
        senales.append("web")
    todo = normalizar(f"{perfil.nombre} {perfil.bio} {perfil.categoria} {perfil.usuario.replace('.', ' ').replace('_', ' ')}")
    if any(_menciona(todo, normalizar(p)) for p in _pistas_rubro(lead)):
        puntos += PUNTOS_RUBRO
        senales.append("rubro")
    if fuente in FUENTES_PROPIAS:
        puntos += PUNTOS_ENLACE_PROPIO
        senales.append("enlace propio")
    if _otra_zona(texto, pueblo, provincia):
        puntos -= PENALIDAD_OTRA_ZONA
        senales.append("otra zona")

    total = round(puntos)
    if total >= UMBRAL_CONFIRMADO:
        estado = CONFIRMADO
    elif total >= UMBRAL_DUDOSO:
        estado = DUDOSO
    else:
        estado = NO_ENCONTRADO
    return Evaluacion(total, estado, senales, round(sim, 3))
