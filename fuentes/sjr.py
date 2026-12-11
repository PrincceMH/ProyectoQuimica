"""Cuartil de las revistas según SCImago (SJR Best Quartile), cruzado por ISSN y, si falta, por nombre."""
import csv
import functools
import json
import re

import config
from fuentes import http

ARCHIVO = config.DATA / "sjr.csv"
ARCHIVO_ANIO = config.DATA / "sjr_anio.txt"   # año de la edición SJR descargada (el CSV no lo trae)
URL = "https://www.scimagojr.com/journalrank.php?out=xls"
ISSN_DOI = config.RAIZ / "cache" / "issn_doi.json"
SIN_CUARTIL = "Sin cuartil"
FUENTE = "SCImago Journal Rank"
NO_DISPONIBLE = "No disponible en SJR"


def normalizar_issn(issn: str) -> str:
    return re.sub(r"[^0-9X]", "", (issn or "").upper())


def normalizar_revista(nombre: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (nombre or "").lower().replace("&", " and ")).strip()


@functools.lru_cache(maxsize=1)
def _tabla() -> dict[str, dict]:
    # Tabla ISSN -> {cuartil, categoria} leída de data/sjr.csv (separado por «;», columna «Issn» con varios
    # ISSN). Las claves «t:<nombre normalizado>» permiten buscar por nombre de revista si falta el ISSN.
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
        dato = {"cuartil": cuartil, "categoria": (fila.get("Categories") or "").strip()}
        for issn in re.split(r"[,\s]+", fila.get("Issn") or ""):
            issn = normalizar_issn(issn)
            if len(issn) == 8:
                tabla.setdefault(issn, dato)
        if fila.get("Title"):
            tabla.setdefault("t:" + normalizar_revista(fila["Title"]), dato)
    return tabla


def recargar() -> None:
    _tabla.cache_clear()


def disponible() -> bool:
    return bool(_tabla())


def anio_lista() -> int | None:
    # Año de la edición SJR (guardado al descargar); None si se desconoce
    try:
        texto = ARCHIVO_ANIO.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return int(texto) if texto.isdigit() else None


def _buscar(issns: list[str], revista: str = "") -> dict | None:
    tabla = _tabla()
    encontrados = [tabla[i] for i in map(normalizar_issn, issns or []) if i in tabla]
    if encontrados:
        return min(encontrados, key=lambda d: d["cuartil"])  # mejor cuartil entre ISSN impreso y electrónico
    if revista:
        return tabla.get("t:" + normalizar_revista(revista))
    return None


def cuartil(issns: list[str], revista: str = "") -> str:
    d = _buscar(issns, revista)
    return d["cuartil"] if d else SIN_CUARTIL


def info(issns: list[str], revista: str = "") -> dict:
    # Cuartil con trazabilidad: fuente, año de la edición SJR y categoría temática
    d = _buscar(issns, revista)
    anio = anio_lista()
    return {"cuartil": d["cuartil"] if d else SIN_CUARTIL,
            "cuartil_fuente": FUENTE,
            "cuartil_anio": anio if anio else NO_DISPONIBLE,
            "cuartil_categoria": (d["categoria"] or NO_DISPONIBLE) if d else NO_DISPONIBLE}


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


def descargar(anio: int | None = None) -> str:
    # Descarga la lista oficial (con «Categories»); SCImago puede exigir verificación de navegador
    r = http.pedir("GET", URL + (f"&year={anio}" if anio else ""))
    r.encoding = r.encoding or "utf-8"
    texto = r.text
    if texto.lstrip().startswith("<"):
        raise http.ErrorFuente("SCImago pidió verificación de navegador: descarga el archivo manualmente "
                               f"desde {URL} y guárdalo como data/sjr.csv")
    # El año de la edición viene en el nombre del archivo («scimagojr 2024.csv») o en el parámetro pedido
    m = re.search(r"(\d{4})", r.headers.get("Content-Disposition", ""))
    anio = anio or (int(m.group(1)) if m else None)
    ARCHIVO.write_text(texto, encoding="utf-8")
    if anio:
        ARCHIVO_ANIO.write_text(str(anio), encoding="utf-8")
    recargar()
    return str(ARCHIVO)
