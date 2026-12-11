"""Búsqueda de evidencia con criterios de calidad: bases, antigüedad y cuartil de la revista."""
import datetime as dt

from fuentes import bases, http, pubmed, sjr

ORDEN_NIVEL = {"Alta": 0, "Media": 1, "Baja": 2}


def anio_desde(anios: int) -> int:
    return dt.date.today().year - anios


def texto_criterios(c: dict) -> str:
    return (f"Sin publicaciones que cumplan los criterios ({'-'.join([c['cuartiles'][0], c['cuartiles'][-1]])}, "
            f"{c['anio_desde']}-{c['anio_hasta']})")


def _cuartil_ok(a: dict, cuartiles) -> bool:
    return a.get("cuartil") in cuartiles


def preparar(articulos: list[dict], fallback_crossref: bool = True) -> list[dict]:
    # Sellos de origen, deduplicación por DOI ya hecha y cuartil por ISSN
    bases.marcar_origen(articulos)
    if not fallback_crossref:
        for a in articulos:
            a["cuartil"] = sjr.cuartil(a.get("issn") or [])
        return articulos
    return bases.asignar_cuartil(articulos)


def filtrar(articulos: list[dict], anios: int, cuartiles) -> list[dict]:
    desde = anio_desde(anios)
    return [a for a in articulos if (a.get("anio") or 0) >= desde and _cuartil_ok(a, cuartiles)]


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
    n_anio, papers = pubmed.buscar_candidatos(consulta, desde, candidatos)
    etapas.append((f"Publicados desde {desde}", n_anio))

    libre = f'"{nombre}" AND ({tema_libre})' if tema_libre else f'"{nombre}"'
    errores = {}
    for base, funcion in ((bases.SCIENCEDIRECT, bases.buscar_sciencedirect), (bases.WOS, bases.buscar_wos)):
        if base in bases.activas():
            try:
                papers = bases.fusionar(papers, funcion(libre, desde, hasta))
            except http.ErrorFuente as e:
                errores[base] = str(e)
    preparar(papers)
    cumplen = filtrar(papers, anios, cuartiles)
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
        "criterios": criterios(consulta, anios, cuartiles, n_anio, len(papers),
                               len(cumplen), etapas, errores),
    }


def buscar_general(consulta: str, anios: int, cuartiles, maximo: int, candidatos: int = 60) -> dict:
    # Búsqueda sin planta fija (otras plantas estudiadas para una enfermedad)
    desde = anio_desde(anios)
    n_anio, papers = pubmed.buscar_candidatos(consulta, desde, candidatos)
    preparar(papers)
    cumplen = filtrar(papers, anios, cuartiles)
    cumplen.sort(key=lambda a: (a.get("cuartil", "Q9"), ORDEN_NIVEL.get(a.get("nivel_evidencia"), 3),
                                -(a.get("anio") or 0)))
    etapas = [(f"Publicados desde {desde}", n_anio),
              (f"Revista {'-'.join([cuartiles[0], cuartiles[-1]])}", len(cumplen))]
    return {"total": len(cumplen), "consulta": consulta, "articulos": cumplen[:maximo],
            "criterios": criterios(consulta, anios, cuartiles, n_anio, len(papers), len(cumplen), etapas)}


def criterios(consulta: str, anios: int, cuartiles, encontrados: int, revisados: int, cumplen: int,
              etapas: list, errores: dict | None = None) -> dict:
    return {"bases": bases.activas(), "estado_bases": bases.estado(), "consulta": consulta,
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
