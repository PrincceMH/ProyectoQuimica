"""Bases bibliográficas: PubMed (siempre), ScienceDirect (Elsevier) y Web of Science (Starter API)."""
import hashlib
import json

import config
from fuentes import http, sjr

PUBMED, SCIENCEDIRECT, WOS = "PubMed", "ScienceDirect", "Web of Science"
CACHE = config.RAIZ / "cache" / "bases"
SD_URL = "https://api.elsevier.com/content/search/sciencedirect"
WOS_URL = "https://api.clarivate.com/apis/wos-starter/v1/documents"


def estado() -> dict[str, str]:
    a = config.ajustes()
    return {PUBMED: "Activa",
            SCIENCEDIRECT: "Activa" if a["ELSEVIER_API_KEY"] else "Sin clave",
            WOS: "Activa" if a["WOS_API_KEY"] else "Sin clave"}


def activas() -> list[str]:
    return [b for b, e in estado().items() if e == "Activa"]


def _cache_leer(clave: str):
    ruta = CACHE / f"{hashlib.sha1(clave.encode()).hexdigest()[:20]}.json"
    try:
        return json.loads(ruta.read_text(encoding="utf-8")), ruta
    except (OSError, ValueError):
        return None, ruta


def _cache_guardar(ruta, datos) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")


def _paper(**campos) -> dict:
    base = {"pmid": "", "titulo": "", "autores": [], "revista": "", "revista_abrev": "", "volumen": "",
            "numero": "", "paginas": "", "anio": None, "idioma": "Inglés", "tipos_publicacion": [], "mesh": [],
            "tipo_estudio": "Sin clasificar", "nivel_evidencia": "Baja", "resumen": "", "doi": "", "pmcid": "",
            "url_pubmed": "", "url_doi": "", "url_pmc": "", "issn": [], "bases": []}
    base.update(campos)
    if base["doi"] and not base["url_doi"]:
        base["url_doi"] = f"https://doi.org/{base['doi']}"
    return base


# Conexión con ScienceDirect: Elsevier Search API (requiere ELSEVIER_API_KEY)
def buscar_sciencedirect(consulta: str, anio_desde: int, anio_hasta: int, maximo: int = 25) -> list[dict]:
    clave = config.ajustes()["ELSEVIER_API_KEY"]
    if not clave:
        return []
    cuerpo = {"qs": consulta, "date": f"{anio_desde}-{anio_hasta}",
              "display": {"offset": 0, "show": maximo, "sortBy": "relevance"}}
    guardado, ruta = _cache_leer(f"sd|{json.dumps(cuerpo, sort_keys=True)}")
    if guardado is not None:
        return guardado
    d = http.put_json(SD_URL, cuerpo, {"X-ELS-APIKey": clave, "Accept": "application/json"})
    salida = []
    for r in d.get("results", []):
        doi = r.get("doi") or ""
        anio = str(r.get("publicationDate") or "")[:4]
        salida.append(_paper(
            titulo=r.get("title") or "", autores=[a.get("name", "") for a in r.get("authors", [])],
            revista=r.get("sourceTitle") or "", anio=int(anio) if anio.isdigit() else None, doi=doi,
            paginas=r.get("first-page") or "", bases=[SCIENCEDIRECT],
            url_sciencedirect=r.get("uri") or (f"https://doi.org/{doi}" if doi else "")))
    _cache_guardar(ruta, salida)
    return salida


# Conexión con Web of Science: Starter API (requiere WOS_API_KEY; plan gratuito de 50 consultas por día)
def buscar_wos(consulta: str, anio_desde: int, anio_hasta: int, maximo: int = 25) -> list[dict]:
    clave = config.ajustes()["WOS_API_KEY"]
    if not clave:
        return []
    q = f"TS=({consulta}) AND PY={anio_desde}-{anio_hasta}"
    guardado, ruta = _cache_leer(f"wos|{q}|{maximo}")
    if guardado is not None:
        return guardado
    d = http.get_json(WOS_URL, {"q": q, "db": "WOS", "limit": maximo, "page": 1}, {"X-ApiKey": clave})
    salida = []
    for h in d.get("hits", []):
        fuente, ident = h.get("source") or {}, h.get("identifiers") or {}
        doi = ident.get("doi") or ""
        salida.append(_paper(
            titulo=h.get("title") or "",
            autores=[a.get("displayName", "") for a in (h.get("names") or {}).get("authors", [])],
            revista=fuente.get("sourceTitle") or "", volumen=fuente.get("volume") or "",
            numero=fuente.get("issue") or "", paginas=(fuente.get("pages") or {}).get("range") or "",
            anio=fuente.get("publishYear"), doi=doi, bases=[WOS],
            issn=[i for i in (ident.get("issn"), ident.get("eissn")) if i],
            url_wos=(h.get("links") or {}).get("record") or ""))
    _cache_guardar(ruta, salida)
    return salida


def es_sciencedirect(doi: str) -> bool:
    # Los DOI de Elsevier empiezan con 10.1016/
    return (doi or "").lower().startswith("10.1016/")


def marcar_origen(papers: list[dict]) -> list[dict]:
    # Sellos de origen: PubMed, ScienceDirect (por DOI de Elsevier o conector) y WoS (sin verificar sin clave)
    activa_wos = estado()[WOS] == "Activa"
    for p in papers:
        bases = list(dict.fromkeys(p.get("bases") or [PUBMED if p.get("pmid") else ""]))
        bases = [b for b in bases if b]
        if es_sciencedirect(p.get("doi")) and SCIENCEDIRECT not in bases:
            bases.append(SCIENCEDIRECT)
        if SCIENCEDIRECT in bases and not p.get("url_sciencedirect") and p.get("doi"):
            p["url_sciencedirect"] = f"https://doi.org/{p['doi']}"
        p["bases"] = bases
        p["wos"] = "verificado" if WOS in bases else ("sin verificar" if not activa_wos else "no indexado")
    return papers


def fusionar(principal: list[dict], otras: list[dict]) -> list[dict]:
    # Elimina duplicados por DOI y acumula los sellos de origen
    por_doi = {p["doi"].lower(): p for p in principal if p.get("doi")}
    salida = list(principal)
    for o in otras:
        d = (o.get("doi") or "").lower()
        if d and d in por_doi:
            existente = por_doi[d]
            existente["bases"] = list(dict.fromkeys((existente.get("bases") or []) + o["bases"]))
            for campo in ("url_wos", "url_sciencedirect"):
                if o.get(campo) and not existente.get(campo):
                    existente[campo] = o[campo]
            if not existente.get("issn") and o.get("issn"):
                existente["issn"] = o["issn"]
        else:
            salida.append(o)
            if d:
                por_doi[d] = o
    return salida


def asignar_cuartil(papers: list[dict]) -> list[dict]:
    # Cuartil SJR por ISSN; si falta el ISSN se consulta Crossref por DOI
    for p in papers:
        issns = p.get("issn") or []
        if not issns and p.get("doi") and sjr.disponible():
            issns = sjr.issn_por_doi(p["doi"])
            p["issn"] = issns
        p["cuartil"] = sjr.cuartil(issns)
    return papers
