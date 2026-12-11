"""Cuartil de las revistas según SCImago (SJR Best Quartile), cruzado por ISSN."""
import csv
import functools
import json
import re

import config
from fuentes import http

ARCHIVO = config.DATA / "sjr.csv"
URL = "https://www.scimagojr.com/journalrank.php?out=xls"
ISSN_DOI = config.RAIZ / "cache" / "issn_doi.json"
SIN_CUARTIL = "Sin cuartil"


def normalizar_issn(issn: str) -> str:
    return re.sub(r"[^0-9X]", "", (issn or "").upper())


@functools.lru_cache(maxsize=1)
def _tabla() -> dict[str, str]:
    # Tabla ISSN -> cuartil leída de data/sjr.csv (separado por «;», columna «Issn» con varios ISSN)
    if not ARCHIVO.exists():
        return {}
    texto = ARCHIVO.read_text(encoding="utf-8-sig", errors="replace")
    if texto.lstrip().startswith("<"):
        return {}
    tabla = {}
    for fila in csv.DictReader(texto.splitlines(), delimiter=";"):
        cuartil = (fila.get("SJR Best Quartile") or "").strip()
        if cuartil not in ("Q1", "Q2", "Q3", "Q4"):
            continue
        for issn in re.split(r"[,\s]+", fila.get("Issn") or ""):
            issn = normalizar_issn(issn)
            if len(issn) == 8:
                tabla.setdefault(issn, cuartil)
    return tabla


def recargar() -> None:
    _tabla.cache_clear()


def disponible() -> bool:
    return bool(_tabla())


def cuartil(issns: list[str]) -> str:
    # Mejor cuartil entre los ISSN (impreso y electrónico) de la revista
    tabla = _tabla()
    encontrados = [tabla[i] for i in map(normalizar_issn, issns or []) if i in tabla]
    return min(encontrados) if encontrados else SIN_CUARTIL


def _leer_issn_doi() -> dict:
    try:
        return json.loads(ISSN_DOI.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def issn_por_doi(doi: str) -> list[str]:
    # Conexión con Crossref: ISSN de la revista a partir del DOI
    if not doi:
        return []
    guardado = _leer_issn_doi()
    if doi in guardado:
        return guardado[doi]
    try:
        d = http.get_json(f"https://api.crossref.org/works/{doi}")
        issns = [normalizar_issn(i) for i in d.get("message", {}).get("ISSN", [])]
    except http.ErrorFuente:
        return []
    guardado[doi] = issns
    try:
        ISSN_DOI.parent.mkdir(parents=True, exist_ok=True)
        ISSN_DOI.write_text(json.dumps(guardado), encoding="utf-8")
    except OSError:
        pass
    return issns


def descargar() -> str:
    # Descarga la lista oficial; SCImago puede exigir verificación de navegador
    texto = http.get_text(URL)
    if texto.lstrip().startswith("<"):
        raise http.ErrorFuente("SCImago pidió verificación de navegador: descarga el archivo manualmente "
                               f"desde {URL} y guárdalo como data/sjr.csv")
    ARCHIVO.write_text(texto, encoding="utf-8")
    recargar()
    return str(ARCHIVO)
