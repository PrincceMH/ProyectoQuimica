"""Bases bibliográficas autorizadas: PubMed (siempre), ScienceDirect (Elsevier) y Web of Science (Starter API).

Cada conector se activa solo si su clave está en .env / st.secrets (PubMed funciona sin clave).
El registro de estado (cache/estado_bases.json) guarda por base: estado, última consulta exitosa,
consultas del día, consultas restantes (si la API las informa) y si la respuesta salió de la caché.
Nunca se guardan ni se muestran las claves.
"""
import datetime as dt
import hashlib
import json
import re
import threading

import config
from fuentes import http, sjr

PUBMED, SCIENCEDIRECT, WOS = "PubMed", "ScienceDirect", "Web of Science"
BASES = (PUBMED, SCIENCEDIRECT, WOS)
ACTIVA, SIN_CLAVE, ERROR, LIMITE = "Activa", "Sin clave", "Error de conexión", "Límite de consultas alcanzado"
CLAVES = {SCIENCEDIRECT: "ELSEVIER_API_KEY", WOS: "WOS_API_KEY"}
NO_REPORTADO = "No reportado en el artículo"
CACHE = config.RAIZ / "cache" / "bases"
REGISTRO = config.RAIZ / "cache" / "estado_bases.json"
# Leer-modificar-escribir del registro: lo usan a la vez la ficha (hilos en paralelo) y varias sesiones
_candado_registro = threading.Lock()
SD_URL = "https://api.elsevier.com/content/search/sciencedirect"
WOS_URL = "https://api.clarivate.com/apis/wos-starter/v1/documents"


# --- Registro de estado de los conectores ---
def tiene_clave(base: str) -> bool:
    return base == PUBMED or bool(config.ajustes().get(CLAVES.get(base, ""), ""))


def _leer_registro() -> dict:
    try:
        return json.loads(REGISTRO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _guardar_registro(datos: dict) -> None:
    try:
        REGISTRO.parent.mkdir(parents=True, exist_ok=True)
        REGISTRO.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass  # sin disco escribible (p. ej. en la nube) el registro solo vive en esta consulta


def _entrada(registro: dict, base: str) -> dict:
    e = registro.setdefault(base, {})
    hoy = dt.date.today().isoformat()
    if e.get("fecha") != hoy:  # el contador de consultas es diario
        e.update({"fecha": hoy, "consultas": 0})
    return e


def consultas_hoy(base: str) -> int:
    e = _leer_registro().get(base) or {}
    return e.get("consultas", 0) if e.get("fecha") == dt.date.today().isoformat() else 0


def limite_wos() -> int:
    return int(config.ajustes().get("WOS_DAILY_LIMIT") or 50)


def contar_consulta(base: str) -> None:
    # Se cuenta cada petición real a la API (las respuestas de la caché no cuentan)
    with _candado_registro:
        registro = _leer_registro()
        _entrada(registro, base)["consultas"] += 1
        _guardar_registro(registro)


def registrar(base: str, estado: str, restantes: int | None = None, desde_cache: bool = False,
              detalle: str = "") -> None:
    with _candado_registro:
        registro = _leer_registro()
        e = _entrada(registro, base)
        e.update({"estado": estado, "detalle": detalle,
                  "cache": "Respuesta desde caché" if desde_cache else "Consulta en línea"})
        if estado == ACTIVA:
            e["ultima_ok"] = dt.datetime.now().isoformat(timespec="minutes")
        if restantes is not None:
            e["restantes"] = restantes
        _guardar_registro(registro)


def estado_conectores() -> dict[str, dict]:
    # Estado legible por base; el estado efectivo depende de la clave presente al arrancar
    registro = _leer_registro()
    salida = {}
    for base in BASES:
        e = registro.get(base) or {}
        hoy = e.get("fecha") == dt.date.today().isoformat()
        consultas = e.get("consultas", 0) if hoy else 0
        restantes = e.get("restantes")
        if base == WOS:
            locales = max(limite_wos() - consultas, 0)
            restantes = locales if restantes is None else min(restantes, locales)
        if not tiene_clave(base):
            estado = SIN_CLAVE
        elif base == WOS and consultas >= limite_wos():
            estado = LIMITE
        elif e.get("estado") in (ERROR, LIMITE) and hoy:
            estado = e["estado"]
        else:
            estado = ACTIVA
        salida[base] = {"estado": estado, "detalle": e.get("detalle", "") if estado != ACTIVA else "",
                        "ultima_ok": e.get("ultima_ok", ""), "consultas": consultas,
                        "restantes": restantes, "cache": e.get("cache", "Sin consultas todavía")}
    return salida


def estado() -> dict[str, str]:
    return {b: d["estado"] for b, d in estado_conectores().items()}


def activas() -> list[str]:
    # Bases con clave (PubMed siempre): solo en estas se intenta buscar
    return [b for b in BASES if tiene_clave(b)]


def motivo(e: http.ErrorFuente) -> str:
    # Motivo corto del error, sin URL ni claves
    codigo = getattr(e, "codigo", None)
    if codigo == 401:
        return "autenticación (clave inválida o vencida)"
    if codigo == 403:
        return "acceso denegado (sin permiso o suscripción)"
    if codigo == 429:
        return "límite de consultas de la API"
    if codigo:
        return f"HTTP {codigo}"
    return "conexión (red o tiempo límite)"


def _estado_error(e: http.ErrorFuente) -> str:
    return LIMITE if getattr(e, "codigo", None) == 429 else ERROR


def restantes_cabeceras(cabeceras) -> int | None:
    # Cuota restante si la API la informa (X-RateLimit-Remaining, de preferencia la diaria)
    valores = {k.lower(): str(v).strip() for k, v in (cabeceras or {}).items()
               if k.lower().startswith("x-ratelimit-remaining")}
    for k, v in sorted(valores.items(), key=lambda kv: ("day" not in kv[0], kv[0] != "x-ratelimit-remaining")):
        if v.isdigit() and ("day" in k or k == "x-ratelimit-remaining"):
            return int(v)
    return None


# --- Caché de consultas ---
def _cache_leer(clave: str):
    ruta = CACHE / f"{hashlib.sha1(clave.encode()).hexdigest()[:20]}.json"
    try:
        return json.loads(ruta.read_text(encoding="utf-8")), ruta
    except (OSError, ValueError):
        return None, ruta


def _cache_guardar(ruta, datos) -> None:
    try:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


# --- Esquema único del artículo (trazabilidad) ---
def _paper(**campos) -> dict:
    base = {"pmid": "", "titulo": "", "autores": [], "revista": "", "revista_abrev": "", "volumen": "",
            "numero": "", "paginas": "", "anio": None, "idioma": "Inglés", "tipos_publicacion": [], "mesh": [],
            "tipo_estudio": "Sin clasificar", "nivel_evidencia": "Baja", "resumen": "", "doi": "", "pmcid": "",
            "url_pubmed": "", "url_doi": "", "url_pmc": "", "issn": [], "bases": []}
    base.update(campos)
    if base["doi"] and not base["url_doi"]:
        base["url_doi"] = f"https://doi.org/{base['doi']}"
    return base


def normalizar_articulo(a: dict) -> dict:
    # Completa el esquema común sin pisar datos y fija el enlace directo y el origen del dato
    for k, v in _paper().items():
        a.setdefault(k, v)
    if a["doi"] and not a["url_doi"]:
        a["url_doi"] = f"https://doi.org/{a['doi']}"
    a["enlace"] = a.get("url_doi") or a.get("url_pubmed") or a.get("url_sciencedirect") or a.get("url_wos") or ""
    a.setdefault("origen_dato", "resumen" if a.get("resumen") else NO_REPORTADO)
    return a


def trazabilidad(a: dict) -> dict[str, str]:
    # Metadatos de trazabilidad para mostrar; lo que falta se marca «No reportado en el artículo»
    def v(x) -> str:
        if isinstance(x, (list, tuple)):
            x = ", ".join(str(i) for i in x if i)
        return str(x) if x not in (None, "") else NO_REPORTADO

    return {"Título original": v(a.get("titulo")), "Autores": v(a.get("autores")), "Año": v(a.get("anio")),
            "Revista": v(a.get("revista")), "ISSN": v(a.get("issn")),
            "Cuartil": v(a.get("cuartil")), "Fuente del cuartil": v(a.get("cuartil_fuente")),
            "Año del cuartil": v(a.get("cuartil_anio")), "Categoría": v(a.get("cuartil_categoria")),
            "DOI": v(a.get("doi")), "PMID": v(a.get("pmid")), "Bases de procedencia": v(a.get("bases")),
            "Enlace directo": v(a.get("enlace") or a.get("url_doi") or a.get("url_pubmed")),
            "Tipo de estudio": v(a.get("tipo_estudio")), "Origen del dato": v(a.get("origen_dato"))}


# --- Conectores ---
def _fallo(base: str, e: http.ErrorFuente) -> http.ErrorFuente:
    registrar(base, _estado_error(e), detalle=motivo(e))
    return e


# Conexión con ScienceDirect: Elsevier Search API (requiere ELSEVIER_API_KEY)
def buscar_sciencedirect(consulta: str, anio_desde: int, anio_hasta: int, maximo: int = 25) -> list[dict]:
    clave = config.ajustes().get("ELSEVIER_API_KEY")
    if not clave:
        return []
    cuerpo = {"qs": consulta, "date": f"{anio_desde}-{anio_hasta}",
              "display": {"offset": 0, "show": maximo, "sortBy": "relevance"}}
    guardado, ruta = _cache_leer(f"sd|{json.dumps(cuerpo, sort_keys=True)}")
    if guardado is not None:
        registrar(SCIENCEDIRECT, ACTIVA, desde_cache=True)
        return guardado
    contar_consulta(SCIENCEDIRECT)
    try:
        r = http.pedir("PUT", SD_URL, json=cuerpo, headers={"X-ELS-APIKey": clave, "Accept": "application/json"})
        d = r.json()
    except http.ErrorFuente as e:
        raise _fallo(SCIENCEDIRECT, e)
    except ValueError:
        raise _fallo(SCIENCEDIRECT, http.ErrorFuente("Respuesta no válida de ScienceDirect"))
    salida = []
    for x in d.get("results", []):
        doi = x.get("doi") or ""
        anio = str(x.get("publicationDate") or "")[:4]
        salida.append(_paper(
            titulo=x.get("title") or "", autores=[a.get("name", "") for a in x.get("authors", [])],
            revista=x.get("sourceTitle") or "", anio=int(anio) if anio.isdigit() else None, doi=doi,
            paginas=x.get("first-page") or "", bases=[SCIENCEDIRECT], idioma="",
            url_sciencedirect=x.get("uri") or (f"https://doi.org/{doi}" if doi else "")))
    _cache_guardar(ruta, salida)
    registrar(SCIENCEDIRECT, ACTIVA, restantes=restantes_cabeceras(r.headers))
    return salida


# Conexión con Web of Science: Starter API (requiere WOS_API_KEY; tope local WOS_DAILY_LIMIT por día)
def buscar_wos(consulta: str, anio_desde: int, anio_hasta: int, maximo: int = 25) -> list[dict]:
    clave = config.ajustes().get("WOS_API_KEY")
    if not clave:
        return []
    ts = consulta if consulta.lstrip().upper().startswith("TS=") else f"TS=({consulta})"
    q = f"{ts} AND PY={anio_desde}-{anio_hasta}"
    guardado, ruta = _cache_leer(f"wos|{q}|{maximo}")
    if guardado is not None:
        registrar(WOS, ACTIVA, desde_cache=True)
        return guardado
    if consultas_hoy(WOS) >= limite_wos():
        registrar(WOS, LIMITE, detalle=f"tope local de {limite_wos()} consultas por día")
        raise http.ErrorFuente(LIMITE, 429)
    contar_consulta(WOS)
    try:
        r = http.pedir("GET", WOS_URL, params={"q": q, "db": "WOS", "limit": maximo, "page": 1},
                       headers={"X-ApiKey": clave})
        d = r.json()
    except http.ErrorFuente as e:
        raise _fallo(WOS, e)
    except ValueError:
        raise _fallo(WOS, http.ErrorFuente("Respuesta no válida de Web of Science"))
    salida = []
    for h in d.get("hits", []):
        fuente, ident = h.get("source") or {}, h.get("identifiers") or {}
        doi = ident.get("doi") or ""
        salida.append(_paper(
            titulo=h.get("title") or "",
            autores=[a.get("displayName", "") for a in (h.get("names") or {}).get("authors", [])],
            revista=fuente.get("sourceTitle") or "", volumen=fuente.get("volume") or "",
            numero=fuente.get("issue") or "", paginas=(fuente.get("pages") or {}).get("range") or "",
            anio=fuente.get("publishYear"), doi=doi, bases=[WOS], idioma="",
            pmid=str(ident.get("pmid") or ""),
            issn=[i for i in (ident.get("issn"), ident.get("eissn")) if i],
            url_wos=(h.get("links") or {}).get("record") or ""))
    _cache_guardar(ruta, salida)
    registrar(WOS, ACTIVA, restantes=restantes_cabeceras(r.headers))
    return salida


# --- Sellos de origen ---
def es_sciencedirect(doi: str) -> bool:
    # Los DOI de Elsevier empiezan con 10.1016/ (no prueba que ScienceDirect lo haya devuelto)
    return (doi or "").lower().startswith("10.1016/")


def marcar_origen(papers: list[dict]) -> list[dict]:
    # Solo se sella una base si la base devolvió el artículo; el resto queda «sin verificar»
    for p in papers:
        bases = list(dict.fromkeys(p.get("bases") or ([PUBMED] if p.get("pmid") else [])))
        p["bases"] = [b for b in bases if b]
        if SCIENCEDIRECT in p["bases"] and not p.get("url_sciencedirect") and p.get("doi"):
            p["url_sciencedirect"] = f"https://doi.org/{p['doi']}"
        p["sciencedirect"] = ("verificado" if SCIENCEDIRECT in p["bases"]
                              else "sin verificar" if es_sciencedirect(p.get("doi")) else "")
        p["wos"] = "verificado" if WOS in p["bases"] else "sin verificar"
        normalizar_articulo(p)
    return papers


def sellos(a: dict) -> list[tuple[str, str]]:
    # (texto, color) de los sellos de origen; se calcula de bases y DOI para servir también a cachés antiguas
    bases = [b for b in (a.get("bases") or []) if b in BASES]
    salida = [(b, "blue") for b in bases]
    if SCIENCEDIRECT not in bases and es_sciencedirect(a.get("doi")):
        salida.append(("Elsevier — ScienceDirect sin verificar", "gray"))
    if WOS not in bases:
        salida.append(("WoS: sin verificar", "gray"))
    return salida


# --- Duplicados ---
def _normalizar_titulo(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def _claves(p: dict) -> list[str]:
    # Orden de identificación: DOI, luego PMID, luego título normalizado
    claves = []
    if p.get("doi"):
        claves.append("doi:" + p["doi"].lower().strip())
    if p.get("pmid"):
        claves.append("pmid:" + str(p["pmid"]).strip())
    if _normalizar_titulo(p.get("titulo")):
        claves.append("titulo:" + _normalizar_titulo(p.get("titulo")))
    return claves


def _compatibles(a: dict, b: dict) -> bool:
    # Dos registros con DOI o PMID distintos nunca son el mismo artículo (aunque compartan título)
    for campo in ("doi", "pmid"):
        x, y = str(a.get(campo) or "").lower().strip(), str(b.get(campo) or "").lower().strip()
        if x and y and x != y:
            return False
    return True


def fusionar(principal: list[dict], otras: list[dict]) -> list[dict]:
    # Elimina duplicados (DOI → PMID → título) y acumula los sellos de origen
    indice: dict[str, dict] = {}
    salida = []
    for o in list(principal) + list(otras):
        existente = next((indice[k] for k in _claves(o) if k in indice and _compatibles(indice[k], o)), None)
        if existente is None:
            salida.append(o)
            existente = o
        else:
            existente["bases"] = list(dict.fromkeys((existente.get("bases") or []) + (o.get("bases") or [])))
            if o.get("secciones"):  # secciones de búsqueda que encontraron el artículo
                existente["secciones"] = list(dict.fromkeys((existente.get("secciones") or []) + o["secciones"]))
            for campo in ("url_wos", "url_sciencedirect", "doi", "pmid", "issn"):
                if o.get(campo) and not existente.get(campo):
                    existente[campo] = o[campo]
            if existente.get("doi") and not existente.get("url_doi"):
                existente["url_doi"] = f"https://doi.org/{existente['doi']}"
        for k in _claves(existente):
            indice.setdefault(k, existente)
    return salida


# --- Cuartil SJR ---
def asignar_cuartil(papers: list[dict], crossref: bool = True) -> list[dict]:
    # Cuartil SJR por ISSN (si falta, Crossref por DOI; luego nombre de la revista) con fuente, año y categoría
    for p in papers:
        issns = p.get("issn") or []
        if not issns and crossref and p.get("doi") and sjr.disponible():
            issns = sjr.issn_por_doi(p["doi"])
            p["issn"] = issns
        p.update(sjr.info(issns, p.get("revista") or ""))
    return papers
