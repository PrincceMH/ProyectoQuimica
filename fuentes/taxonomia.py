"""GBIF e iNaturalist: taxonomía, nombres comunes y registros en el Perú."""
import functools
import json
import statistics
import unicodedata

import config
from fuentes import http

GBIF = "https://api.gbif.org/v1"
PLACE_PERU_INAT = 7513
BACKBONE = "d7dddbf4-2cf0-4f39-9b2a-bb099caae36c"

DEPARTAMENTOS = [
    "Amazonas", "Áncash", "Apurímac", "Arequipa", "Ayacucho", "Cajamarca", "Callao",
    "Cusco", "Huancavelica", "Huánuco", "Ica", "Junín", "La Libertad", "Lambayeque",
    "Lima", "Loreto", "Madre de Dios", "Moquegua", "Pasco", "Piura", "Puno",
    "San Martín", "Tacna", "Tumbes", "Ucayali",
]


def _sin_tildes(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in t if not unicodedata.combining(c)).lower().strip()


_ALIAS = {_sin_tildes(d): d for d in DEPARTAMENTOS}
_ALIAS.update({"cuzco": "Cusco", "ancash": "Áncash", "lima province": "Lima",
               "provincia constitucional del callao": "Callao", "el callao": "Callao"})


def normalizar_departamento(nombre: str) -> str | None:
    t = _sin_tildes(nombre)
    for prefijo in ("departamento de ", "departamento del ", "region ", "región ", "dpto. "):
        if t.startswith(prefijo):
            t = t[len(prefijo):]
    t = t.replace(" region", "").replace(" department", "").strip()
    if t in _ALIAS:
        return _ALIAS[t]
    for clave, oficial in _ALIAS.items():
        if clave in t:
            return oficial
    return None


GADM_PERU = {
    1: "Amazonas", 2: "Áncash", 3: "Apurímac", 4: "Arequipa", 5: "Ayacucho", 6: "Cajamarca",
    7: "Callao", 8: "Cusco", 9: "Huancavelica", 10: "Huánuco", 11: "Ica", 12: "Junín",
    13: "La Libertad", 14: "Lambayeque", 15: "Lima", 16: "Lima", 17: "Loreto",
    18: "Madre de Dios", 19: "Moquegua", 20: "Pasco", 21: "Piura", 22: "Puno",
    23: "San Martín", 24: "Tacna", 25: "Tumbes", 26: "Ucayali",
}


def departamento_gadm(gid: str) -> str | None:
    try:
        return GADM_PERU.get(int(gid.split(".")[1].split("_")[0]))
    except (IndexError, ValueError, AttributeError):
        return None


# Conexión con GBIF: taxonomía verificada
def buscar_taxon(nombre_cientifico: str) -> dict:
    d = http.get_json(f"{GBIF}/species/match",
                      {"name": nombre_cientifico, "kingdom": "Plantae", "verbose": "false"})
    if d.get("matchType") == "NONE" or not d.get("usageKey"):
        raise http.ErrorFuente(f"GBIF no reconoce el nombre '{nombre_cientifico}'")
    clave = d.get("acceptedUsageKey") or d.get("speciesKey") or d["usageKey"]
    detalle = {}
    try:
        detalle = http.get_json(f"{GBIF}/species/{d['usageKey']}")
    except http.ErrorFuente:
        pass
    return {
        "clave_gbif": clave,
        "clave_coincidencia": d["usageKey"],
        "nombre_cientifico": d.get("canonicalName") or nombre_cientifico,
        "nombre_con_autor": d.get("scientificName", ""),
        "autor": detalle.get("authorship", "").strip(),
        "estado": d.get("status", ""),
        "nombre_aceptado": detalle.get("accepted") or d.get("species") or d.get("canonicalName"),
        "rango": d.get("rank", ""),
        "tipo_coincidencia": d.get("matchType", ""),
        "confianza": d.get("confidence", 0),
        "reino": d.get("kingdom", ""),
        "filo": d.get("phylum", ""),
        "clase": d.get("class", ""),
        "orden": d.get("order", ""),
        "familia": d.get("family", ""),
        "genero": d.get("genus", ""),
        "especie": d.get("species", ""),
        "basionimo": detalle.get("basionym", ""),
        "url": f"https://www.gbif.org/species/{clave}",
    }


def buscar_por_nombre_comun(nombre_comun: str, limite: int = 8) -> list[dict]:
    d = http.get_json(f"{GBIF}/species/search", {
        "q": nombre_comun, "qField": "VERNACULAR", "datasetKey": BACKBONE,
        "rank": "SPECIES", "limit": limite,
    })
    salida = []
    for r in d.get("results", []):
        if r.get("kingdom") != "Plantae" or not r.get("canonicalName"):
            continue
        comunes = [v.get("vernacularName", "") for v in r.get("vernacularNames", [])]
        salida.append({
            "nombre_cientifico": r["canonicalName"],
            "familia": r.get("family", ""),
            "clave_gbif": r.get("nubKey") or r.get("key"),
            "nombres_comunes": ", ".join(sorted(set(comunes))[:5]),
        })
    return salida


# Conexión con iNaturalist: búsqueda por nombre común
def buscar_inaturalist(nombre_comun: str, limite: int = 8) -> list[dict]:
    d = http.get_json("https://api.inaturalist.org/v1/taxa/autocomplete", {
        "q": nombre_comun, "locale": "es", "preferred_place_id": PLACE_PERU_INAT,
        "per_page": 20, "is_active": "true"})
    salida = []
    for r in d.get("results", []):
        if r.get("iconic_taxon_name") != "Plantae" or r.get("rank") != "species":
            continue
        salida.append({"nombre_cientifico": r["name"],
                       "nombre_comun": r.get("matched_term") or r.get("preferred_common_name") or ""})
    return salida[:limite]


def registros_peru(clave_gbif: int) -> int:
    d = http.get_json(f"{GBIF}/occurrence/search", {"taxonKey": clave_gbif, "country": "PE", "limit": 0})
    return int(d.get("count", 0))


def sinonimos(clave_gbif: int, maximo: int = 15) -> list[str]:
    d = http.get_json(f"{GBIF}/species/{clave_gbif}/synonyms", {"limit": 100})
    nombres = []
    for r in d.get("results", []):
        n = r.get("canonicalName")
        if n and r.get("rank") == "SPECIES" and n not in nombres:
            nombres.append(n)
    return nombres[:maximo]


IDIOMAS = {"spa": "Español", "es": "Español", "eng": "Inglés", "en": "Inglés",
           "que": "Quechua", "qu": "Quechua", "quz": "Quechua", "aym": "Aimara", "por": "Portugués"}


def nombres_comunes(clave_gbif: int) -> dict[str, list[str]]:
    d = http.get_json(f"{GBIF}/species/{clave_gbif}/vernacularNames", {"limit": 200})
    grupos: dict[str, set] = {}
    for r in d.get("results", []):
        idioma = IDIOMAS.get((r.get("language") or "").lower())
        nombre = (r.get("vernacularName") or "").strip()
        if idioma and nombre:
            grupos.setdefault(idioma, set()).add(nombre[0].upper() + nombre[1:])
    return {k: sorted({n.lower(): n for n in v}.values()) for k, v in grupos.items()}


# Ubicación de cada registro: solo lo que el registro informa; el departamento puede estimarse por coordenadas
NO_REPORTADO = "No reportado"
DOCUMENTADA = "Presencia documentada"
ESTIMADA = "Presencia estimada"
INCERTIDUMBRE_MAX_M = 10_000
BASES_DOCUMENTADAS = {"HUMAN_OBSERVATION", "PRESERVED_SPECIMEN", "OBSERVATION"}
TIPOS_REGISTRO = {
    "HUMAN_OBSERVATION": "Observación (iNaturalist: grado de investigación)",
    "PRESERVED_SPECIMEN": "Espécimen de herbario", "OBSERVATION": "Observación",
    "MATERIAL_SAMPLE": "Muestra de material", "LIVING_SPECIMEN": "Espécimen vivo (cultivado)",
    "MACHINE_OBSERVATION": "Observación automática", "MATERIAL_CITATION": "Cita de material publicado",
    "FOSSIL_SPECIMEN": "Fósil", "OCCURRENCE": "Registro sin tipo especificado",
}


@functools.cache
def _poligonos_departamentos() -> list[tuple[str, list]]:
    geo = json.loads((config.DATA / "peru_departamentos.geojson").read_text(encoding="utf-8"))
    salida = []
    for ft in geo["features"]:
        g = ft["geometry"]
        salida.append((normalizar_departamento(ft["properties"]["NOMBDEP"]),
                       [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]))
    return salida


def _dentro(lon: float, lat: float, anillo: list) -> bool:
    # Ray casting: cuenta los cruces de un rayo horizontal con los lados del anillo
    dentro, j = False, len(anillo) - 1
    for i in range(len(anillo)):
        (xi, yi), (xj, yj) = anillo[i][:2], anillo[j][:2]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            dentro = not dentro
        j = i
    return dentro


def departamento_por_coordenadas(lat: float, lon: float) -> str | None:
    for nombre, poligonos in _poligonos_departamentos():
        for anillos in poligonos:
            if _dentro(lon, lat, anillos[0]) and not any(_dentro(lon, lat, h) for h in anillos[1:]):
                return nombre
    return None


def url_google_maps(lat: float, lon: float) -> str:
    return f"https://www.google.com/maps/search/?api=1&query={lat},{lon}"


def url_openstreetmap(lat: float, lon: float) -> str:
    return f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map=13/{lat}/{lon}"


def _decimales(x: float) -> int:
    texto = repr(float(x))
    return len(texto.split(".")[1].rstrip("0")) if "." in texto and "e" not in texto else 6


def clasificar_presencia(p: dict) -> tuple[str, str]:
    inc = p.get("incertidumbre_m")
    if isinstance(inc, (int, float)) and inc > INCERTIDUMBRE_MAX_M:
        return ESTIMADA, f"incertidumbre de ±{inc / 1000:.0f} km"
    if max(_decimales(p["lat"]), _decimales(p["lon"])) <= 1:
        return ESTIMADA, "coordenadas de baja precisión (un decimal o menos)"
    base = p.get("base_registro")
    if base and base not in BASES_DOCUMENTADAS:
        return ESTIMADA, f"tipo de registro: {TIPOS_REGISTRO.get(base, base).lower()}"
    return DOCUMENTADA, "" if base else "tipo de registro no guardado en la caché"


def normalizar_punto(p: dict) -> dict:
    # También sirve para fichas antiguas en caché: lo que falta queda vacío («No reportado» al mostrarse)
    q = {k: p.get(k) or "" for k in ("departamento", "provincia", "distrito", "localidad", "habitat",
                                     "base_registro", "fecha", "institucion", "altitud")}
    q.update(lat=float(p["lat"]), lon=float(p["lon"]), clave=p.get("clave"),
             incertidumbre_m=p.get("incertidumbre_m"), altitud_m=p.get("altitud_m"),
             precision_altitud_m=p.get("precision_altitud_m"), estimados=list(p.get("estimados") or []))
    if not q["departamento"]:
        q["departamento"] = departamento_por_coordenadas(q["lat"], q["lon"]) or ""
        if q["departamento"] and "departamento" not in q["estimados"]:
            q["estimados"].append("departamento")
    q["tipo_registro"] = TIPOS_REGISTRO.get(q["base_registro"], q["base_registro"]) or NO_REPORTADO
    q["presencia"], q["motivo_presencia"] = clasificar_presencia(q)
    return q


def punto_registro(r: dict) -> dict | None:
    # Registro de ocurrencia de GBIF → punto; los de iNaturalist traen su place_guess en verbatimLocality
    lat, lon = r.get("decimalLatitude"), r.get("decimalLongitude")
    if lat is None or lon is None:
        return None
    estimados = []
    departamento = normalizar_departamento(r.get("stateProvince") or "")
    if not departamento:
        departamento = departamento_gadm(((r.get("gadm") or {}).get("level1") or {}).get("gid", ""))
        if departamento:
            estimados.append("departamento")
    elev, inc, prec = r.get("elevation"), r.get("coordinateUncertaintyInMeters"), r.get("elevationAccuracy")
    numero = (int, float)
    return normalizar_punto({
        "lat": lat, "lon": lon, "clave": r.get("key"), "departamento": departamento or "",
        "provincia": r.get("county") or "", "distrito": r.get("municipality") or "",
        "localidad": r.get("locality") or r.get("verbatimLocality") or "",
        "habitat": (r.get("habitat") or "").strip(), "base_registro": r.get("basisOfRecord") or "",
        "incertidumbre_m": inc if isinstance(inc, numero) else None,
        "altitud_m": round(elev) if isinstance(elev, numero) else None,
        "precision_altitud_m": prec if isinstance(prec, numero) else None,
        "altitud": f"{round(elev)} m" if isinstance(elev, numero) else "",
        "fecha": str(r.get("eventDate") or "")[:10], "estimados": estimados,
        "institucion": r.get("institutionCode") or r.get("datasetName") or r.get("publisher") or ""})


def ocurrencias_peru(clave_gbif: int, max_puntos: int = 300) -> dict:
    f = http.get_json(f"{GBIF}/occurrence/search", {
        "taxonKey": clave_gbif, "country": "PE", "limit": 0,
        "facet": ["gadmLevel1Gid", "stateProvince"], "facetLimit": 100,
    })
    total_peru = f.get("count", 0)
    por_gadm: dict[str, int] = {}
    por_texto: dict[str, int] = {}
    for faceta in f.get("facets", []):
        for c in faceta.get("counts", []):
            if faceta.get("field") == "GADM_LEVEL_1_GID":
                nombre, destino = departamento_gadm(c["name"]), por_gadm
            else:
                nombre, destino = normalizar_departamento(c["name"]), por_texto
            if nombre:
                destino[nombre] = destino.get(nombre, 0) + c["count"]
    deptos = por_gadm if sum(por_gadm.values()) >= sum(por_texto.values()) else por_texto

    puntos, altitudes = [], []
    if total_peru:
        p = http.get_json(f"{GBIF}/occurrence/search", {
            "taxonKey": clave_gbif, "country": "PE", "hasCoordinate": "true",
            "hasGeospatialIssue": "false", "limit": max_puntos,
        })
        for r in p.get("results", []):
            punto = punto_registro(r)
            if punto:
                puntos.append(punto)
            elev = r.get("elevation")
            if isinstance(elev, (int, float)) and -50 < elev < 6800:
                altitudes.append(elev)

    altitud = None
    if altitudes:
        altitud = {"min": round(min(altitudes)), "max": round(max(altitudes)),
                   "mediana": round(statistics.median(altitudes)), "n": len(altitudes)}

    g = http.get_json(f"{GBIF}/occurrence/search", {
        "taxonKey": clave_gbif, "limit": 0, "facet": "country", "facetLimit": 8,
    })
    paises = [{"pais": c["name"], "registros": c["count"]}
              for fc in g.get("facets", []) for c in fc.get("counts", [])]

    return {
        "total_peru": total_peru,
        "total_mundo": g.get("count", 0),
        "departamentos": dict(sorted(deptos.items(), key=lambda x: -x[1])),
        "puntos": puntos,
        "altitud": altitud,
        "paises": paises,
        "url": f"https://www.gbif.org/occurrence/search?taxon_key={clave_gbif}&country=PE",
    }
