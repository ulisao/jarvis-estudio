"""Chequeo de zona (10.D2): ¿el comercio está en el pueblo y la provincia buscados?

Cuando un pueblo chico tiene pocos resultados, Google Maps rellena con otras ciudades
("General Roca, Córdoba" devuelve General Roca, Río Negro). Se compara por
componentes, nunca por substring: "Paso Córdoba, General Roca, Río Negro" contiene
"general roca" y "córdoba" pero no está en General Roca, Córdoba.
"""

from __future__ import annotations

import re
import unicodedata

__all__ = ["en_zona", "listado_sin_negocio", "normalizar"]

_CP = re.compile(r"^[a-z]?\d{4}[a-z]{0,3}\s+")  # "x2580 ", "5900 ", "r8332abc "
_PLUS_CODE = re.compile(r"^[0-9a-z]{4,8}\+[0-9a-z]{2,3}$")  # "8vrg+fg"
_PAISES = {"argentina"}


def normalizar(texto: str) -> str:
    """Minúsculas, sin acentos, espacios colapsados y sin sufijos de provincia."""
    base = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    base = re.sub(r"\s+", " ", base.lower()).strip()
    base = re.sub(r"^(provincia de|province of)\s+", "", base)
    return re.sub(r"\s+(province|provincia)$", "", base)


def _objetivo(localidad: str) -> tuple[str, str]:
    partes = [normalizar(p) for p in str(localidad or "").split(",") if p.strip()]
    if not partes:
        return "", ""
    return partes[0], (partes[-1] if len(partes) > 1 else "")


def _componentes(address: str) -> list[str]:
    comps = [normalizar(c) for c in str(address or "").split(",") if c.strip()]
    if comps and comps[-1] in _PAISES:
        comps.pop()
    return comps


def _sin_cp(componente: str) -> str:
    return _CP.sub("", componente)


def _por_direccion(town: str, prov: str, address: str) -> bool:
    comps = _componentes(address)
    if prov:
        # Formato AR: "..., <CP> <Pueblo>, <Provincia>[, Argentina]".
        return len(comps) >= 2 and comps[-1] == prov and _sin_cp(comps[-2]) == town
    # Sin provincia: el pueblo tiene que ser un componente (sin contar la calle).
    return any(_sin_cp(c) == town for c in comps[1:] if not _PLUS_CODE.match(c))


def en_zona(localidad: str, *, city: str = "", state: str = "", address: str = "") -> tuple[bool, str]:
    """Devuelve `(está_en_zona, motivo)`. Sin localidad objetivo no se filtra.

    Acepta si coinciden `city`+`state` (campos del actor) o si coincide la dirección.
    Ubicación desconocida o no parseable cuenta como fuera de zona.
    """
    town, prov = _objetivo(localidad)
    if not town:
        return True, ""
    c, s = normalizar(city), normalizar(state)
    if c == town and (not prov or s == prov):
        return True, ""
    if _por_direccion(town, prov, address):
        return True, ""
    if not (c or s or str(address or "").strip()):
        return False, "ubicación desconocida"
    visto = ", ".join(x for x in (city, state) if x) or str(address)
    return False, f"fuera de zona ({visto})"


def listado_sin_negocio(nombre: str, localidad: str, categoria: str = "") -> bool:
    """Listado que es el pueblo mismo, sin categoría: no es un comercio."""
    town, _ = _objetivo(localidad)
    return bool(town) and not str(categoria or "").strip() and normalizar(nombre) == town
