"""Catálogo local: plantas (CSV) y enfermedades del libro (JSON). Búsqueda sin tildes."""
import json
from concurrent.futures import ThreadPoolExecutor
import re
import unicodedata
from functools import lru_cache

import pandas as pd

import config
from fuentes import http, taxonomia

RUTA_PLANTAS = config.DATA / "plantas_peru.csv"
RUTA_ENFERMEDADES = config.DATA / "enfermedades_libro.json"
CITA_PENDIENTE = "Sin cita registrada"


def normalizar(texto: str) -> str:
    t = unicodedata.normalize("NFKD", str(texto or ""))
    return " ".join("".join(c for c in t if not unicodedata.combining(c)).lower().split())


@lru_cache(maxsize=1)
def _leer_csv() -> pd.DataFrame:
    df = pd.read_csv(RUTA_PLANTAS, dtype=str, keep_default_na=False, encoding="utf-8")
    df = df.apply(lambda col: col.str.strip())
    df["lista_enfermedades"] = df["enfermedades"].apply(lambda s: [e for e in s.split("|") if e])
    return df


def cargar_plantas() -> pd.DataFrame:
    df = _leer_csv()
    return df[~df["nombre_cientifico"].apply(normalizar).duplicated()]


def plantas_repetidas() -> list[str]:
    nombres = _leer_csv()["nombre_cientifico"]
    repetidas = nombres[nombres.apply(normalizar).duplicated()]
    return sorted(set(repetidas))


@lru_cache(maxsize=1)
def _datos_libro() -> dict:
    with open(RUTA_ENFERMEDADES, encoding="utf-8") as f:
        return json.load(f)


def nombre_libro() -> str:
    return _datos_libro()["libro"]


def cargar_enfermedades() -> list[dict]:
    return _datos_libro()["enfermedades"]


def enfermedad(clave: str) -> dict | None:
    return next((e for e in cargar_enfermedades() if e["clave"] == clave), None)


def etiqueta_enfermedad(e: dict) -> str:
    # Código del libro (13.xx) cuando el tema pertenece al libro
    return f"{e['codigo']} {e['nombre']}" if e.get("codigo") else e["nombre"]


def fuente_enfermedad(e: dict, libro: str) -> str:
    if e.get("codigo"):
        return f"Fuente: «{libro}», capítulo 13, tema {e['codigo']}."
    return "Tema agregado al catálogo; no figura en el libro."


def sistemas() -> list[str]:
    return _datos_libro().get("sistemas", [])


CATEGORIA_ONCOLOGICA = "Oncológicas"


def categorias() -> list[str]:
    # Categorías del catálogo, en el orden del JSON; solo las que tienen algún tema
    usadas = {e.get("categoria") for e in cargar_enfermedades()}
    return [c for c in _datos_libro().get("categorias", []) if c in usadas]


def enfermedades_por_categoria(categoria: str | None) -> list[dict]:
    return [e for e in cargar_enfermedades() if not categoria or e.get("categoria") == categoria]


def buscar_enfermedades(texto: str, categoria: str | None = None) -> list[dict]:
    # Por nombre común, sinónimos o nombre médico en inglés; sin tildes ni mayúsculas
    q = normalizar(texto)
    temas = enfermedades_por_categoria(categoria)
    if not q:
        return temas
    return [e for e in temas if any(q in normalizar(n) for n in
                                    [e["nombre"], e.get("nombre_medico", ""), e["clave"]] + e.get("sinonimos", []))]


def es_oncologica(e: dict | None) -> bool:
    # Se consulta el catálogo actual para que también los resultados guardados lleven el aviso
    actual = enfermedad((e or {}).get("clave", "")) or e or {}
    return actual.get("categoria") == CATEGORIA_ONCOLOGICA


def nombre_enfermedad(clave: str) -> str:
    e = enfermedad(clave)
    return e["nombre"] if e else clave.replace("_", " ").capitalize()


def planta_en_catalogo(nombre_cientifico: str) -> dict | None:
    df = cargar_plantas()
    fila = df[df["nombre_cientifico"].apply(normalizar) == normalizar(nombre_cientifico)]
    return fila.iloc[0].to_dict() if len(fila) else None


def terminos_catalogo(nombre_cientifico: str) -> list[str]:
    fila = planta_en_catalogo(nombre_cientifico) or {}
    return [t.strip() for t in (fila.get("terminos_pubmed") or "").split("|") if t.strip()]


def terminos_alternativos(nombre_cientifico: str, clave_gbif: int | None) -> list[str]:
    terminos = terminos_catalogo(nombre_cientifico)
    if clave_gbif:
        try:
            terminos += taxonomia.sinonimos(clave_gbif)
        except http.ErrorFuente:
            pass
    vistos, salida = {nombre_cientifico.lower()}, []
    for t in terminos:
        if t.lower() not in vistos:
            vistos.add(t.lower())
            salida.append(t)
    return salida


def plantas_por_enfermedad(clave: str) -> pd.DataFrame:
    # Un tema agregado puede evaluar las plantas de temas afines del libro («temas_relacionados»)
    claves = {clave, *((enfermedad(clave) or {}).get("temas_relacionados") or [])}
    df = cargar_plantas()
    return df[df["lista_enfermedades"].apply(lambda l: bool(claves & set(l)))]


def id_foto_principal(fila: dict | None) -> int | None:
    valor = str((fila or {}).get("foto_principal") or "").strip()
    return int(valor) if valor.isdigit() else None


def cita_libro(fila: dict | None) -> str:
    return (fila or {}).get("cita_libro") or CITA_PENDIENTE


def nombres_exactos(nombre_comun: str) -> set[str]:
    """Formas normalizadas que cuentan como coincidencia exacta de un nombre común.

    «Kion (jengibre)» → {"kion (jengibre)", "kion", "jengibre"}: el alias entre paréntesis
    también es un nombre de la planta.
    """
    completo = normalizar(nombre_comun)
    nombres = {completo}
    if "(" in completo and completo.endswith(")"):
        base, alias = completo[:-1].split("(", 1)
        nombres |= {n.strip() for n in [base, *re.split(r"[,/]", alias)] if n.strip()}
    return nombres


def buscar_en_catalogo(texto: str) -> pd.DataFrame:
    q = normalizar(texto)
    if not q:
        return cargar_plantas().iloc[0:0]
    df = cargar_plantas()
    comun = df["nombre_comun"].apply(normalizar)
    cient = df["nombre_cientifico"].apply(normalizar)
    exacto = df["nombre_comun"].apply(lambda n: q in nombres_exactos(n)) | (cient == q)
    if exacto.any():
        return df[exacto]
    return df[comun.str.contains(q, regex=False) | cient.str.contains(q, regex=False)]


def resolver_nombre(texto: str) -> list[dict]:
    candidatos, vistos = [], set()

    def agregar(cientifico, comun, origen, familia="", clave_gbif=None):
        clave = normalizar(cientifico)
        if clave and clave not in vistos:
            vistos.add(clave)
            candidatos.append({"nombre_cientifico": cientifico, "nombre_comun": comun,
                               "familia": familia, "origen": origen, "clave_gbif": clave_gbif})

    for _, f in buscar_en_catalogo(texto).iterrows():
        agregar(f["nombre_cientifico"], f["nombre_comun"], "Catálogo", f["familia"])
    if candidatos and any(normalizar(texto) in nombres_exactos(c["nombre_comun"]) or
                          normalizar(c["nombre_cientifico"]) == normalizar(texto) for c in candidatos):
        return candidatos[:1]
    del_catalogo = len(candidatos)
    caidas = []  # fuentes que no respondieron: sin candidatos, es un fallo de red y no «sin resultados»

    try:
        t = taxonomia.buscar_taxon(texto)
        if t["tipo_coincidencia"] in ("EXACT", "FUZZY") and t["rango"] in ("SPECIES", "SUBSPECIES", "VARIETY"):
            if t["tipo_coincidencia"] == "EXACT" and not candidatos:
                return [{"nombre_cientifico": t["nombre_cientifico"], "nombre_comun": "",
                         "familia": t["familia"], "origen": "GBIF (nombre científico, exacto)",
                         "clave_gbif": t["clave_gbif"]}]
            agregar(t["nombre_cientifico"], "", f"GBIF (nombre científico, {t['tipo_coincidencia'].lower()})",
                    t["familia"], t["clave_gbif"])
    except http.ErrorFuente:
        caidas.append("GBIF")
    except KeyError:
        pass
    try:
        for c in taxonomia.buscar_inaturalist(texto):
            agregar(c["nombre_cientifico"], c["nombre_comun"], "iNaturalist (nombre común)")
    except http.ErrorFuente:
        caidas.append("iNaturalist")
    try:
        for c in taxonomia.buscar_por_nombre_comun(texto):
            agregar(c["nombre_cientifico"], c["nombres_comunes"], "GBIF (nombre común)", c["familia"],
                    c.get("clave_gbif"))
    except http.ErrorFuente:
        caidas.append("GBIF (nombres comunes)")
    if not candidatos and caidas:
        raise http.ErrorFuente(f"No se pudo consultar {', '.join(caidas)}: la búsqueda no está completa.")

    externos = candidatos[del_catalogo:][:12]

    def completar(c: dict) -> None:
        try:
            if not c["clave_gbif"] or not c["familia"]:
                t = taxonomia.buscar_taxon(c["nombre_cientifico"])
                c["clave_gbif"] = c["clave_gbif"] or t.get("clave_gbif")
                c["familia"] = c["familia"] or t.get("familia", "")
            c["registros_peru"] = taxonomia.registros_peru(c["clave_gbif"]) if c["clave_gbif"] else 0
        except (http.ErrorFuente, KeyError):
            c["registros_peru"] = 0

    with ThreadPoolExecutor(max_workers=6) as grupo:
        list(grupo.map(completar, externos))
    externos.sort(key=lambda c: -c.get("registros_peru", 0))
    return (candidatos[:del_catalogo] + externos)[:10]
