"""Almacenamiento local en disco de fichas, análisis y fotos."""
import datetime as dt
import json
import re
from concurrent.futures import ThreadPoolExecutor

import config
from fuentes import http, imagenes
from servicios import catalogo, enfermedades, ficha

CARPETA = config.RAIZ / "cache"
DIAS_VIGENCIA = 7


def _nombre_archivo(texto: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", catalogo.normalizar(texto)).strip("_") or "sin_nombre"


def _ruta(tipo: str, clave: str):
    return CARPETA / tipo / f"{_nombre_archivo(clave)}.json"


# Caché local en archivos JSON con vigencia de 7 días
def _leer(ruta, dias: int) -> dict | None:
    if not ruta.exists():
        return None
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        generado = dt.datetime.fromisoformat(datos["generado"])
    except (ValueError, KeyError, json.JSONDecodeError):
        return None
    if dt.datetime.now() - generado > dt.timedelta(days=dias):
        return None
    return datos


def _guardar(ruta, datos: dict) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")


def obtener_ficha(nombre_cientifico: str, n_papers: int = 8, anios_recientes: int = config.ANIOS_DEFECTO,
                  forzar: bool = False, progreso=None, dias: int = DIAS_VIGENCIA) -> tuple[dict, bool]:
    ruta = _ruta("fichas", nombre_cientifico)
    if not forzar:
        datos = _leer(ruta, dias)
        # Una ficha de una versión anterior se sigue leyendo (fotos, listado), pero se regenera al abrirla
        if datos and datos.get("criterios") and vigente(datos, ficha.VERSION_CACHE):
            return datos, True
    f = ficha.construir_ficha(nombre_cientifico, n_papers, anios_recientes, progreso=progreso)
    f.setdefault("version", ficha.VERSION_CACHE)
    f["en_cache"] = bool(f.get("taxonomia")) and not ia_fallo(f) and not f.get("incompleto")
    if f["en_cache"]:
        _guardar(ruta, f)
    return f, False


def vigente(datos: dict, version: int) -> bool:
    # Sin «version» = formato 1 (anterior a las referencias verificadas)
    return (datos.get("version") or 1) >= version


def ia_fallo(datos: dict) -> bool:
    return "ia_avisos" in datos and "ia" in (datos.get("errores") or {})


def obtener_enfermedad(clave: str, papers_por_planta: int = 3, anios_recientes: int = config.ANIOS_DEFECTO,
                       forzar: bool = False, progreso=None, dias: int = DIAS_VIGENCIA) -> tuple[dict, bool]:
    ruta = _ruta("enfermedades", clave)
    if not forzar:
        datos = _leer(ruta, dias)
        if datos and datos.get("criterios") and vigente(datos, enfermedades.VERSION_CACHE):
            return datos, True
    r = enfermedades.analizar_enfermedad(clave, papers_por_planta, anios_recientes, progreso=progreso)
    r.setdefault("version", enfermedades.VERSION_CACHE)
    r["en_cache"] = not ia_fallo(r) and not r.get("incompleto")
    if r["en_cache"]:
        _guardar(ruta, r)
    return r, False


def fichas_disponibles(dias: int = DIAS_VIGENCIA) -> list[dict]:
    salida = []
    for ruta in sorted((CARPETA / "fichas").glob("*.json")):
        datos = _leer(ruta, dias)
        if datos and datos.get("taxonomia") and datos.get("criterios"):
            cat = datos.get("catalogo") or {}
            salida.append({"nombre_cientifico": datos["nombre_consultado"],
                           "nombre_comun": cat.get("nombre_comun") or "",
                           "generado": datos.get("generado")})
    return salida


def fotos_catalogo(dias: int = 30) -> dict[str, dict | None]:
    ruta = CARPETA / "fotos_catalogo.json"
    try:
        guardadas = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        guardadas = {}
    ahora = dt.datetime.now()
    salida, pendientes = {}, []
    for fila in catalogo.cargar_plantas().to_dict("records"):
        nombre, id_foto = fila["nombre_cientifico"], catalogo.id_foto_principal(fila)
        datos = _leer(_ruta("fichas", nombre), DIAS_VIGENCIA)
        fotos = ficha.fotos_ordenadas(datos) if datos else []
        if fotos and (not id_foto or str(fotos[0].get("id")) == str(id_foto)
                      or str(fotos[0].get("enlace", "")).endswith(f"/{id_foto}")):
            salida[nombre] = {**fotos[0], "url": fotos[0].get("miniatura") or fotos[0]["url"]}
            continue
        previa = guardadas.get(nombre)
        if previa and previa.get("foto") and previa.get("foto_principal") == id_foto and \
                ahora - dt.datetime.fromisoformat(previa["guardado"]) < dt.timedelta(days=dias):
            salida[nombre] = previa.get("foto")
            continue
        pendientes.append((nombre, id_foto))

    def buscar(par):
        try:
            return par, imagenes.foto_catalogo(*par), True
        except http.ErrorFuente:
            return par, None, False

    if pendientes:
        with ThreadPoolExecutor(max_workers=3) as grupo:
            for (nombre, id_foto), foto, ok in grupo.map(buscar, pendientes):
                salida[nombre] = foto
                if ok:
                    guardadas[nombre] = {"foto": foto, "foto_principal": id_foto,
                                         "guardado": ahora.isoformat(timespec="minutes")}
        _guardar(ruta, guardadas)
    return salida


def fecha_legible(iso: str) -> str:
    try:
        return dt.datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError):
        return str(iso)
