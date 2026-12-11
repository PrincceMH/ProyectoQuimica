"""Búsqueda de evidencia con criterios de calidad: bases, antigüedad y cuartil de la revista."""
import datetime as dt

import config
from fuentes import bases, consultas, http, pubmed, sjr

ORDEN_NIVEL = {"Alta": 0, "Media": 1, "Baja": 2}

# Cuartiles aceptados por módulo (antigüedad: config.ANIOS_DEFECTO, priorizando config.ANIOS_PRIORIDAD)
CRITERIOS_MODULO = {
    **{m: config.CUARTILES_FICHA for m in ("composicion", "regional", "geografia", "principios_activos",
                                            "terpenos", "aceites", "extraccion", "instrumentacion", "calidad")},
    **{m: config.CUARTILES_ENFERMEDAD for m in ("propiedades", "enfermedad")},
}


def criterio_modulo(modulo: str) -> dict:
    if modulo not in CRITERIOS_MODULO:
        raise ValueError(f"Módulo desconocido: {modulo}")
    return {"modulo": modulo, "cuartiles": CRITERIOS_MODULO[modulo], "anios": config.ANIOS_DEFECTO,
            "anios_prioridad": config.ANIOS_PRIORIDAD}


def anio_desde(anios: int) -> int:
    return dt.date.today().year - anios


def texto_criterios(c: dict) -> str:
    return (f"Sin publicaciones que cumplan los criterios ({'-'.join([c['cuartiles'][0], c['cuartiles'][-1]])}, "
            f"{c['anio_desde']}-{c['anio_hasta']})")


def _cuartil_ok(a: dict, cuartiles) -> bool:
    return a.get("cuartil") in cuartiles


def preparar(articulos: list[dict], fallback_crossref: bool = True) -> list[dict]:
    # Sellos de origen, esquema común de trazabilidad y cuartil SJR (ISSN → Crossref → nombre de la revista)
    bases.marcar_origen(articulos)
    return bases.asignar_cuartil(articulos, crossref=fallback_crossref)


def filtrar(articulos: list[dict], anios: int, cuartiles) -> list[dict]:
    # Sin cuartil verificado el artículo se excluye (los cuartiles son estrictos)
    desde = anio_desde(anios)
    return [a for a in articulos if (a.get("anio") or 0) >= desde and _cuartil_ok(a, cuartiles)]


def ventana_dinamica(articulos: list[dict], cuartiles, minimo: int, anios: int = config.ANIOS_DEFECTO,
                     prioridad: int = config.ANIOS_PRIORIDAD) -> tuple[list[dict], int]:
    # Prioriza los últimos `prioridad` años; amplía a `anios` solo si hay menos de `minimo` resultados
    corto = min(prioridad, anios)
    cumplen = filtrar(articulos, corto, cuartiles)
    if len(cumplen) >= minimo or corto == anios:
        return cumplen, corto
    return filtrar(articulos, anios, cuartiles), anios


def filtrar_modulo(articulos: list[dict], modulo: str, minimo: int) -> tuple[list[dict], int]:
    c = criterio_modulo(modulo)
    return ventana_dinamica(articulos, c["cuartiles"], minimo, c["anios"], c["anios_prioridad"])


def _buscar_pubmed(consulta: str, desde: int, candidatos: int) -> tuple[int, list[dict]]:
    # PubMed con registro de estado (Activa / Error de conexión / Límite de consultas alcanzado)
    bases.contar_consulta(bases.PUBMED)
    try:
        resultado = pubmed.buscar_candidatos(consulta, desde, candidatos)
    except http.ErrorFuente as e:
        bases.registrar(bases.PUBMED, bases.LIMITE if e.codigo == 429 else bases.ERROR, detalle=bases.motivo(e))
        raise
    bases.registrar(bases.PUBMED, bases.ACTIVA)
    return resultado


def _clave_orden(a: dict, claves_titulo: list[str]):
    titulo = (a.get("titulo") or "").lower()
    return (not any(t in titulo for t in claves_titulo), a.get("cuartil", "Q9"),
            ORDEN_NIVEL.get(a.get("nivel_evidencia"), 3), -(a.get("anio") or 0))


def buscar_evidencia(nombre: str, alternativos: list[str] | None, tema: str | None, tema_libre: str,
                     anios: int, cuartiles, maximo: int, candidatos: int = 100) -> dict:
    # Búsqueda en PubMed (y en ScienceDirect / Web of Science si hay clave), luego filtro por año y cuartil
    desde, hasta = anio_desde(anios), dt.date.today().year
    consulta = pubmed.consulta_planta(nombre, tema, alternativos)
    nombres = pubmed._bloque_nombres(nombre, alternativos)
    etapas = [("Coinciden con el nombre de la planta", pubmed.contar(f"{nombres} {pubmed.EXCLUSIONES}")),
              ("Además con el tema de búsqueda", pubmed.contar(
                  f"{nombres} AND {tema or pubmed.FILTRO_PERTINENCIA} {pubmed.EXCLUSIONES}")),
              ("Además en inglés", pubmed.contar(consulta))]
    n_anio, papers = _buscar_pubmed(consulta, desde, candidatos)
    etapas.append((f"Publicados desde {desde}", n_anio))

    libre = f'"{nombre}" AND ({tema_libre})' if tema_libre else f'"{nombre}"'
    errores, consultadas = {}, [bases.PUBMED]
    for base, funcion in ((bases.SCIENCEDIRECT, bases.buscar_sciencedirect), (bases.WOS, bases.buscar_wos)):
        if base in bases.activas():  # solo bases con clave: nunca se afirma una búsqueda que no ocurrió
            try:
                papers = bases.fusionar(papers, funcion(libre, desde, hasta))
                consultadas.append(base)
            except http.ErrorFuente as e:
                errores[base] = f"{bases.motivo(e)}: {e}" if str(e) != bases.LIMITE else bases.LIMITE
    papers = bases.fusionar(papers, [])  # duplicados también dentro de una misma base
    preparar(papers)
    cumplen, anios_usados = ventana_dinamica(papers, cuartiles, maximo, anios)
    etapas.append((f"Revista {'-'.join([cuartiles[0], cuartiles[-1]])}", len(cumplen)))

    claves = [t.lower() for t in [nombre, nombre.split(" ")[0]] + (alternativos or []) if t]
    cumplen.sort(key=lambda a: _clave_orden(a, claves))
    top = cumplen[:maximo]
    if nombre:
        pubmed.marcar_termino_alternativo(top, nombre, alternativos)
    top.sort(key=lambda a: (-(a.get("anio") or 0), ORDEN_NIVEL.get(a.get("nivel_evidencia"), 3)))
    return {
        "total": len(cumplen), "consulta": consulta, "articulos": top,
        "url_busqueda": f"https://pubmed.ncbi.nlm.nih.gov/?term={pubmed.quote_plus(consulta)}",
        "criterios": criterios(consulta, anios_usados, cuartiles, n_anio, len(papers),
                               len(cumplen), etapas, errores, consultadas),
    }


# Búsquedas especializadas de composición: secciones afines unidas para limitar las llamadas (3 por base)
GRUPOS_COMPOSICION = {
    "composicion": ("composicion", "principios_activos", "terpenos", "aceites"),
    "metodos": ("extraccion", "instrumentacion", "calidad"),
    "geografia": ("geografia",),
}


def _pubmed_en_cache(consulta: str, desde: int, candidatos: int) -> list[dict]:
    # Las búsquedas por sección se guardan en la caché de consultas de las bases
    guardado, ruta = bases._cache_leer(f"pm|{consulta}|{desde}|{candidatos}")
    if guardado is not None:
        return guardado
    _, papers = _buscar_pubmed(consulta, desde, candidatos)
    bases._cache_guardar(ruta, papers)
    return papers


def buscar_secciones(nombre: str, sinonimos: list[str] | None, grupos: dict | None = None,
                     modulo: str = "composicion", minimo: int = 6, candidatos: int = 40) -> dict:
    # Consultas de consultas.consulta_seccion en PubMed y, si tienen clave, ScienceDirect y Web of Science;
    # duplicados unidos con bases.fusionar y filtro Q1-Q3 / 5→7 años del módulo
    grupos = grupos or GRUPOS_COMPOSICION
    c = criterio_modulo(modulo)
    desde, hasta = anio_desde(c["anios"]), dt.date.today().year
    papers, errores, consultadas, usadas, etapas = [], {}, [], {}, []
    for grupo, secciones in grupos.items():
        q = consultas.consultas_seccion(nombre, sinonimos, secciones)
        usadas[grupo] = q[bases.PUBMED]
        encontrados = []
        try:
            encontrados = _pubmed_en_cache(q[bases.PUBMED], desde, candidatos)
            consultadas.append(bases.PUBMED)
        except http.ErrorFuente as e:
            errores[bases.PUBMED] = bases.motivo(e)
        for base, funcion in ((bases.SCIENCEDIRECT, bases.buscar_sciencedirect), (bases.WOS, bases.buscar_wos)):
            if base in bases.activas():
                try:
                    encontrados += funcion(q[base], desde, hasta)
                    consultadas.append(base)
                except http.ErrorFuente as e:
                    errores[base] = bases.motivo(e)
        for a in encontrados:
            a["secciones"] = list(dict.fromkeys((a.get("secciones") or []) + [grupo]))
        etapas.append((f"Sección «{grupo}»", len(encontrados)))
        papers = bases.fusionar(papers, encontrados)
    preparar(papers)
    cumplen, anios = filtrar_modulo(papers, modulo, minimo)
    etapas.append((f"Revista {'-'.join([c['cuartiles'][0], c['cuartiles'][-1]])}", len(cumplen)))
    return {"total": len(cumplen), "articulos": cumplen, "consultas": usadas,
            "criterios": criterios(usadas.get("composicion") or next(iter(usadas.values()), ""), anios,
                                   c["cuartiles"], len(papers), len(papers), len(cumplen), etapas, errores,
                                   list(dict.fromkeys(consultadas)) or [bases.PUBMED])}


def buscar_general(consulta: str, anios: int, cuartiles, maximo: int, candidatos: int = 60) -> dict:
    # Búsqueda sin planta fija (otras plantas estudiadas para una enfermedad)
    desde = anio_desde(anios)
    n_anio, papers = _buscar_pubmed(consulta, desde, candidatos)
    papers = bases.fusionar(papers, [])
    preparar(papers)
    cumplen, anios_usados = ventana_dinamica(papers, cuartiles, maximo, anios)
    cumplen.sort(key=lambda a: (a.get("cuartil", "Q9"), ORDEN_NIVEL.get(a.get("nivel_evidencia"), 3),
                                -(a.get("anio") or 0)))
    etapas = [(f"Publicados desde {desde}", n_anio),
              (f"Revista {'-'.join([cuartiles[0], cuartiles[-1]])}", len(cumplen))]
    return {"total": len(cumplen), "consulta": consulta, "articulos": cumplen[:maximo],
            "criterios": criterios(consulta, anios_usados, cuartiles, n_anio, len(papers), len(cumplen), etapas)}


def criterios(consulta: str, anios: int, cuartiles, encontrados: int, revisados: int, cumplen: int,
              etapas: list, errores: dict | None = None, consultadas: list[str] | None = None) -> dict:
    # «bases» = bases donde la búsqueda realmente se ejecutó (PubMed siempre)
    return {"bases": consultadas or [bases.PUBMED], "estado_bases": bases.estado(), "consulta": consulta,
            "anio_desde": anio_desde(anios), "anio_hasta": dt.date.today().year, "cuartiles": list(cuartiles),
            "encontrados": encontrados, "revisados": revisados, "cumplen": cumplen,
            "etapas": [list(e) for e in etapas], "errores": errores or {},
            "sjr_disponible": sjr.disponible()}


def lineas(c: dict | None) -> list[str]:
    # Texto plano de los criterios (PDF y Markdown)
    if not c:
        return []
    cuartiles = f"{c['cuartiles'][0]}-{c['cuartiles'][-1]}" if c.get("cuartiles") else "—"
    salida = [f"Bases consultadas: {', '.join(c.get('bases') or ['PubMed'])}",
              f"Años: {c['anio_desde']}-{c['anio_hasta']} · Cuartiles aceptados: {cuartiles}",
              f"Resultados: {c.get('encontrados', 0)} encontrados · {c.get('revisados', 0)} revisados · "
              f"{c.get('cumplen', 0)} cumplen los criterios",
              f"Consulta: {c.get('consulta', '')}"]
    if not c.get("cumplen"):
        salida.append(f"Sin publicaciones que cumplan los criterios ({cuartiles}, {c['anio_desde']}-{c['anio_hasta']})")
    return salida


def unir_criterios(lista: list[dict]) -> dict:
    # Criterios agregados de varias plantas (análisis por enfermedad)
    if not lista:
        return {}
    base = dict(lista[0])
    for campo in ("encontrados", "revisados", "cumplen"):
        base[campo] = sum(c.get(campo, 0) for c in lista)
    etapas: dict[str, int] = {}
    for c in lista:
        for nombre, n in c["etapas"]:
            etapas[nombre] = etapas.get(nombre, 0) + n
    base["etapas"] = [[k, v] for k, v in etapas.items()]
    base["consulta"] = lista[0]["consulta"]
    return base
