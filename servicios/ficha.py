"""Arma la ficha de una planta a partir de las fuentes y verifica la respuesta de la IA."""
import datetime as dt
import json
import re

import config
from fuentes import http, imagenes, pubmed, quimica, taxonomia
from ia import prompts
from ia.proveedores import ErrorIA, ProveedorBase, obtener_proveedor
from servicios import catalogo, composicion, criterios, formato

ORDEN_NIVEL = {"Alta": 0, "Media": 1, "Baja": 2}
AVISO_MEDICO = "Información educativa. No reemplaza la consulta médica."


# Verificación de PMID (regla de oro: la IA no inventa)
def _limpiar_pmid(p) -> str:
    m = re.search(r"\d{4,9}", str(p))
    return m.group(0) if m else ""


# Listas cuyos elementos DEBEN citar al menos un PMID real
OBLIGATORIAS = ("propiedades", "ranking")
# Listas donde citar es opcional, pero si citan, el PMID debe existir
OPCIONALES = ("precauciones", "plan_accion")


# Descarta toda afirmación de la IA que cite un PMID no descargado de PubMed
def verificar_respuesta_ia(respuesta: dict, pmids_validos) -> tuple[dict, list[dict]]:
    validos = {_limpiar_pmid(p) for p in pmids_validos}
    limpia = json.loads(json.dumps(respuesta or {}))
    descartadas = []

    def texto_de(item: dict) -> str:
        for k in ("propiedad", "planta", "accion", "texto", "grupo", "nombre"):
            if item.get(k):
                return str(item[k])
        return str(item)[:80]

    for seccion in OBLIGATORIAS + OPCIONALES:
        items = limpia.get(seccion)
        if not isinstance(items, list):
            continue
        conservados = []
        for item in items:
            if not isinstance(item, dict):
                continue
            citados = [_limpiar_pmid(p) for p in item.get("pmids", []) or []]
            citados = [p for p in citados if p]
            reales = [p for p in citados if p in validos]
            inventados = [p for p in citados if p not in validos]
            item["pmids"] = reales
            if seccion in OBLIGATORIAS and not reales:
                motivo = (f"PMID inexistente: {', '.join(inventados)}" if inventados
                          else "no cita ningún PMID")
                descartadas.append({"seccion": seccion, "texto": texto_de(item), "motivo": motivo})
                continue
            if seccion in OPCIONALES and inventados and not reales:
                descartadas.append({"seccion": seccion, "texto": texto_de(item),
                                    "motivo": f"PMID inexistente: {', '.join(inventados)}"})
                continue
            conservados.append(item)
        limpia[seccion] = conservados

    # Grupos químicos: si la fuente es un PMID, debe existir
    if isinstance(limpia.get("grupos_quimicos"), list):
        grupos = []
        for g in limpia["grupos_quimicos"]:
            fuente = str(g.get("fuente", ""))
            citados = re.findall(r"\d{6,9}", fuente)
            if citados and not all(p in validos for p in citados):
                descartadas.append({"seccion": "grupos_quimicos", "texto": g.get("grupo", ""),
                                    "motivo": f"fuente con PMID inexistente ({fuente})"})
                continue
            grupos.append(g)
        limpia["grupos_quimicos"] = grupos

    # Principio prioritario y resúmenes: quitar PMID inexistentes
    if isinstance(limpia.get("principio_prioritario"), dict):
        pp = limpia["principio_prioritario"]
        pp["pmids"] = [p for p in map(_limpiar_pmid, pp.get("pmids", []) or []) if p in validos]
    if isinstance(limpia.get("resumenes"), list):
        limpia["resumenes"] = [r for r in limpia["resumenes"]
                               if isinstance(r, dict) and _limpiar_pmid(r.get("pmid")) in validos]
        for r in limpia["resumenes"]:
            r["pmid"] = _limpiar_pmid(r["pmid"])

    if isinstance(limpia.get("plan_accion"), list):
        plan = limpia["plan_accion"]
        if not plan or "médic" not in str(plan[0].get("accion", "")).lower():
            plan.insert(0, {"accion": "Evaluación médica: acudir a un profesional de salud "
                                      "para el diagnóstico y tratamiento.", "pmids": []})
        for i, paso in enumerate(plan, 1):
            paso["paso"] = i
    return limpia, descartadas


def verificar_fragmentos(ia: dict, articulos: dict[str, dict]) -> dict:
    # El fragmento citado debe aparecer textualmente en el abstract de alguno de los PMID de la propiedad
    for pr in ia.get("propiedades") or []:
        fragmento = str(pr.get("fragmento") or "")
        textos = [composicion.normalizar(articulos[p]["resumen"]) for p in pr.get("pmids", []) if p in articulos]
        if not fragmento or not any(composicion.normalizar(fragmento) in t for t in textos):
            pr.pop("fragmento", None)
            pr.pop("fragmento_es", None)
    return ia


def _papers_para_ia(articulos: list[dict], max_abstract: int = 1500) -> list[dict]:
    return [{"pmid": a["pmid"], "titulo": a["titulo"], "anio": a["anio"],
             "tipo_estudio": a["tipo_estudio"], "nivel_evidencia": a["nivel_evidencia"],
             "abstract": a["resumen"][:max_abstract]} for a in articulos]


def _contenido_ficha(f: dict) -> str:
    t = f.get("taxonomia") or {}
    h = f.get("habitat") or {}
    datos = {
        "planta": {"nombre_cientifico": f["nombre_cientifico"],
                   "nombre_comun": (f.get("catalogo") or {}).get("nombre_comun", ""),
                   "familia": t.get("familia", ""),
                   "uso_tradicional_peru": (f.get("catalogo") or {}).get("uso_tradicional", "")},
        "habitat_gbif": {"registros_peru": h.get("total_peru"),
                         "departamentos": h.get("departamentos"),
                         "altitud_msnm": h.get("altitud"),
                         "paises_con_mas_registros": h.get("paises")},
        "compuestos_lotus": [{"nombre_es": formato.nombre_compuesto(c["nombre"], c.get("nombre_en")),
                              "nombre_en": c.get("nombre_en") or c["nombre"], "familia": c["familia"],
                              "verificacion": c.get("verificacion", ""),
                              "papers_que_lo_mencionan": len(c.get("pmids_confirmacion", []))}
                             for c in sorted(f.get("compuestos") or [],
                                             key=lambda c: -len(c.get("pmids_confirmacion", [])))[:120]],
        "total_papers_en_pubmed": (f.get("papers") or {}).get("total", 0),
        "papers": _papers_para_ia((f.get("papers") or {}).get("articulos", [])),
    }
    return "DATOS:\n" + json.dumps(datos, ensure_ascii=False)



def _mejor_confirmado(compuestos: list[dict]) -> dict | None:
    candidatos = [c for c in compuestos if c.get("cid") and c.get("verificacion") == quimica.CONFIRMADO]
    return max(candidatos, key=lambda c: len(c["pmids_confirmacion"]), default=None)


def _buscar_en_lista(eleccion: dict, compuestos: list[dict]) -> dict | None:
    buscados = {catalogo.normalizar(eleccion.get(k, "")) for k in ("nombre", "nombre_ingles")} - {""}
    for c in compuestos:
        nombres = [c["nombre"], c["nombre_en"]] + c.get("sinonimos", [])
        if buscados & {catalogo.normalizar(n) for n in nombres}:
            return c
    return None


# Selección del principio activo: solo compuestos confirmados en papers
def elegir_principio(eleccion_ia: dict | None, compuestos: list[dict], corpus: list[dict]) -> dict | None:
    aviso = ""
    if eleccion_ia and (eleccion_ia.get("nombre") or eleccion_ia.get("nombre_ingles")):
        propuesto = eleccion_ia.get("nombre") or eleccion_ia.get("nombre_ingles")
        c = _buscar_en_lista(eleccion_ia, compuestos)
        if c and c["verificacion"] == quimica.CONFIRMADO and c.get("cid"):
            return {**eleccion_ia, "nombre": c["nombre"], "cid": c["cid"], "en_lotus": True,
                    "pmids": c["pmids_confirmacion"][:10], "verificacion": c["verificacion"]}
        if c:
            aviso = f"La IA propuso «{propuesto}», pero está marcado «{c['verificacion']}»."
        else:
            cid = quimica.cid_por_nombre(eleccion_ia.get("nombre_ingles") or propuesto)
            nombres = [propuesto, eleccion_ia.get("nombre_ingles", "")] + (quimica.sinonimos_lote([cid]).get(cid, []) if cid else [])
            es_sintetico = any(n.lower() in quimica.farmacos_sinteticos() for n in nombres if n)
            for a in corpus:
                a["_texto"] = f"{a.get('titulo', '')} {a.get('resumen', '')}".lower()
            pmids = quimica.buscar_menciones(set().union(*(quimica.variantes_nombre(n) for n in nombres if n)), corpus)
            if cid and pmids and not es_sintetico:
                return {**eleccion_ia, "cid": cid, "en_lotus": False, "pmids": pmids[:10],
                        "verificacion": quimica.CONFIRMADO}
            aviso = f"La IA propuso «{propuesto}», pero no aparece en ningún paper de la planta."

    c = _mejor_confirmado(compuestos)
    if not c:
        return {"nombre": None, "cid": None, "aviso": (aviso + " " if aviso else "") +
                "Ningún compuesto reportado en LOTUS aparece en los papers de PubMed de esta planta: "
                "no se puede elegir un principio activo con respaldo."}
    return {"nombre": c["nombre"], "nombre_ingles": c["nombre_en"], "cid": c["cid"], "en_lotus": True,
            "pmids": c["pmids_confirmacion"][:10], "verificacion": c["verificacion"],
            "motivo": f"Compuesto de LOTUS confirmado en más papers de la planta "
                      f"({len(c['pmids_confirmacion'])} papers lo mencionan).",
            "aviso": (aviso + " Se eligió el compuesto confirmado en más papers.") if aviso else ""}


def construir_ficha(nombre_cientifico: str, n_papers: int = 8, anios_recientes: int = config.ANIOS_DEFECTO,
                    proveedor: ProveedorBase | None = None, progreso=None,
                    cuartiles=config.CUARTILES_FICHA) -> dict:
    avisar = progreso or (lambda _texto: None)
    proveedor = proveedor or obtener_proveedor()
    f = {"nombre_cientifico": nombre_cientifico, "nombre_consultado": nombre_cientifico,
         "parametros": {"n_papers": n_papers, "anios_recientes": anios_recientes,
                        "cuartiles": list(cuartiles)},
         "generado": dt.datetime.now().isoformat(timespec="minutes"),
         "catalogo": catalogo.planta_en_catalogo(nombre_cientifico), "errores": {},
         "ia_proveedor": proveedor.descripcion(), "ia": {}, "ia_descartadas": []}

    def intentar(seccion: str, funcion, defecto=None):
        try:
            return funcion()
        except (http.ErrorFuente, ErrorIA, KeyError, ValueError, TypeError) as e:
            f["errores"][seccion] = str(e)
            return defecto

    avisar("Taxonomía (GBIF)")
    f["taxonomia"] = intentar("taxonomia", lambda: taxonomia.buscar_taxon(nombre_cientifico))
    clave = (f["taxonomia"] or {}).get("clave_gbif")
    if f["taxonomia"]:
        f["nombre_cientifico"] = f["taxonomia"]["nombre_aceptado"] or nombre_cientifico
    nombre = f["nombre_cientifico"]
    f["nombres_comunes"] = intentar("nombres_comunes", lambda: taxonomia.nombres_comunes(clave), {}) if clave else {}

    avisar("Imágenes (iNaturalist)")
    id_foto = catalogo.id_foto_principal(f["catalogo"] or catalogo.planta_en_catalogo(nombre))
    f["imagenes"] = intentar("imagenes", lambda: imagenes.obtener_fotos(nombre, clave, id_foto),
                             {"fotos": [], "url_taxon": None})

    avisar("Hábitat y registros en el Perú (GBIF)")
    f["habitat"] = intentar("habitat", lambda: taxonomia.ocurrencias_peru(clave)) if clave else None

    avisar("Composición química (Wikidata / LOTUS)")
    f["compuestos"] = intentar("compuestos", lambda: quimica.compuestos_planta(clave, nombre), [])

    f["terminos_alternativos"] = catalogo.terminos_alternativos(nombre, clave)
    if f["catalogo"] is None:
        f["catalogo"] = catalogo.planta_en_catalogo(nombre)
    alternativos = f["terminos_alternativos"]

    avisar("Papers científicos (PubMed, ScienceDirect, Web of Science)")
    f["papers"] = intentar("papers", lambda: criterios.buscar_evidencia(
        nombre, alternativos, None, TEMA_LIBRE, anios_recientes, cuartiles, n_papers),
        {"total": 0, "articulos": [], "criterios": {}})
    f["papers_recientes"] = f["papers"]["total"]
    f["criterios"] = f["papers"].get("criterios") or {}
    articulos = f["papers"]["articulos"]

    avisar("Verificación cruzada de compuestos (LOTUS vs. PubMed)")
    corpus = intentar("corpus", lambda: criterios.filtrar(criterios.preparar(
        pubmed.corpus_planta(nombre, alternativos=alternativos), fallback_crossref=False),
        anios_recientes, cuartiles), [])
    vistos = {a["pmid"] for a in corpus}
    corpus += [a for a in articulos if a.get("pmid") and a["pmid"] not in vistos]
    f["corpus_total"] = len(corpus)
    por_anio: dict[int, int] = {}
    for a in corpus:
        if a.get("anio"):
            por_anio[a["anio"]] = por_anio.get(a["anio"], 0) + 1
    f["papers_por_anio"] = {str(k): v for k, v in sorted(por_anio.items())}
    f["compuestos"] = intentar("verificacion", lambda: quimica.verificar_compuestos(f["compuestos"], corpus),
                               f["compuestos"])
    # PMID válidos = todos los papers realmente descargados de PubMed
    pmids_validos = {a["pmid"] for a in corpus}

    if proveedor.disponible and (f["taxonomia"] or articulos or f["compuestos"]):
        avisar(f"Análisis con IA ({proveedor.descripcion()})")
        crudo = intentar("ia", lambda: proveedor.generar_json(prompts.FICHA, _contenido_ficha(f)), {})
        # Si ningún modelo respondió, no se atribuye la respuesta a ninguno
        f["ia_modelo_real"] = "" if "ia" in f["errores"] else (
            getattr(proveedor, "modelo_real", "") or proveedor.modelo)
        f["ia_avisos"] = list(getattr(proveedor, "avisos", []))
        f["ia"], f["ia_descartadas"] = verificar_respuesta_ia(crudo, pmids_validos)
        verificar_fragmentos(f["ia"], {a["pmid"]: a for a in corpus})
        citados = {p for pr in (f["ia"].get("propiedades") or []) + (f["ia"].get("precauciones") or [])
                   for p in pr.get("pmids", [])}
        f["referencias"] = {a["pmid"]: {k: a.get(k) for k in (
            "pmid", "titulo", "autores", "revista", "revista_abrev", "volumen", "numero", "paginas", "anio", "doi",
            "cuartil", "bases", "url_pubmed", "url_doi", "url_sciencedirect", "wos", "tipo_estudio",
            "nivel_evidencia")} for a in corpus if a["pmid"] in citados}
    elif not proveedor.disponible:
        f["errores"].setdefault("ia", "Sin clave de API: se muestran solo los datos de las fuentes.")
    f["sin_evidencia"] = not (f["ia"] or {}).get("propiedades")

    # --- Principio activo prioritario (confirmado en papers) + PubChem ---
    avisar("Estructura del principio activo (PubChem)")
    f["principio"] = intentar("principio", lambda: elegir_principio(
        (f["ia"] or {}).get("principio_prioritario"), f["compuestos"], corpus))
    if f["principio"] and f["principio"].get("nombre"):
        f["principio"]["nombre"] = formato.nombre_compuesto(f["principio"]["nombre"],
                                                            f["principio"].get("nombre_ingles"))
    if f["principio"] and f["principio"].get("cid"):
        f["principio"]["pubchem"] = intentar("pubchem", lambda: quimica.propiedades(f["principio"]["cid"]))
        f["principio"]["sdf_3d"] = quimica.sdf_3d(f["principio"]["cid"])

    avisar("Composición por lugar de origen (IA)")
    muestras, err_comp = composicion.extraer(proveedor, composicion.candidatos(corpus), nombre, avisar) \
        if proveedor.disponible else ([], {})
    f["composicion_origen"] = {"muestras": muestras, "errores": err_comp,
                               "papers_revisados": len(composicion.candidatos(corpus))}

    # Resúmenes en español indexados por PMID
    f["resumenes_es"] = {r["pmid"]: r.get("resumen_es", "") for r in (f["ia"] or {}).get("resumenes", [])}
    f["kpi"] = calcular_kpi(f)
    f["enlaces_extra"] = {"pubmed": (f["papers"] or {}).get("url_busqueda")}
    # Si alguna fuente esencial falló, la ficha está incompleta y no se guarda
    f["incompleto"] = any(k in f["errores"] for k in ("papers", "corpus", "taxonomia"))
    return f


def calcular_kpi(f: dict) -> dict:
    articulos = (f.get("papers") or {}).get("articulos", [])
    niveles = sorted((a["nivel_evidencia"] for a in articulos), key=lambda n: ORDEN_NIVEL.get(n, 9))
    h = f.get("habitat") or {}
    alt = h.get("altitud")
    return {
        "papers": (f.get("papers") or {}).get("total", 0),
        "mejor_nivel": niveles[0] if niveles else "Sin datos",
        "compuestos": len(f.get("compuestos") or []),
        "compuestos_confirmados": sum(1 for c in f.get("compuestos") or []
                                      if c.get("verificacion") == quimica.CONFIRMADO),
        "registros_peru": h.get("total_peru", 0),
        "altitud": f"{alt['min']:,}–{alt['max']:,} m".replace(",", " ") if alt else "Sin datos",
    }


TEMA_LIBRE = "extract OR activity OR compound OR pharmacological OR therapeutic OR clinical"
MIN_PAPERS = 5
MIN_CONFIRMADOS = 3


def datos_limitados(f: dict) -> str:
    k = f.get("kpi") or calcular_kpi(f)
    motivos = []
    if k.get("papers", 0) < MIN_PAPERS:
        motivos.append(f"{k.get('papers', 0)} de {MIN_PAPERS} papers mínimos")
    if k.get("compuestos_confirmados", 0) < MIN_CONFIRMADOS:
        motivos.append(f"{k.get('compuestos_confirmados', 0)} de {MIN_CONFIRMADOS} compuestos "
                       "confirmados en papers")
    return " y ".join(motivos)


def fotos_ordenadas(f: dict) -> list[dict]:
    fotos = list((f.get("imagenes") or {}).get("fotos") or [])
    elegida = catalogo.id_foto_principal(f.get("catalogo"))
    if elegida:
        fotos.sort(key=lambda x: str(x.get("id")) != str(elegida) and
                   not str(x.get("enlace", "")).endswith(f"/{elegida}"))
    return fotos


def ficha_a_markdown(f: dict) -> str:
    binomios = formato.binomios_ficha(f)

    def cur(texto) -> str:
        return formato.cursivas(str(texto or ""), binomios)

    t = f.get("taxonomia") or {}
    cat = f.get("catalogo") or {}
    ia = f.get("ia") or {}
    h = f.get("habitat") or {}
    k = f.get("kpi") or {}
    L = [f"# {cat.get('nombre_comun') or f['nombre_cientifico']} — *{f['nombre_cientifico']}*", ""]
    if datos_limitados(f):
        L += [f"> **Datos limitados:** {datos_limitados(f)}. Interpretar con cautela.", ""]
    if t.get("nombre_con_autor"):
        L.append(f"**Nombre con autor:** *{f['nombre_cientifico']}* {t.get('autor', '')}  ")
    L += [f"**Familia:** {t.get('familia', '—')}  ", f"**Generado:** {f['generado']} · {config.ETIQUETA_IA}", ""]
    if ia.get("resumen_ejecutivo"):
        L += ["## Resumen ejecutivo", cur(ia["resumen_ejecutivo"]), ""]
    L += ["| Papers que cumplen los criterios | Mejor nivel de evidencia | Compuestos (LOTUS) | Registros en el Perú | Altitud |",
          "|---|---|---|---|---|",
          f"| {k.get('papers')} | {k.get('mejor_nivel')} | {k.get('compuestos')} | {k.get('registros_peru')} | {k.get('altitud')} |", ""]

    L += ["## 1. Taxonomía", ""]
    for etiqueta, campo in [("Reino", "reino"), ("Filo", "filo"), ("Clase", "clase"), ("Orden", "orden"),
                            ("Familia", "familia"), ("Género", "genero"), ("Especie", "especie")]:
        L.append(f"- **{etiqueta}:** {t.get(campo, '—')}")
    if t:
        L.append(f"- Estado: {t.get('estado')} · coincidencia {t.get('tipo_coincidencia')} "
                 f"({t.get('confianza')} %) · [GBIF]({t.get('url')})")
    for idioma, nombres in (f.get("nombres_comunes") or {}).items():
        L.append(f"- Nombres comunes ({idioma}): {', '.join(nombres[:12])}")
    fotos = fotos_ordenadas(f)
    if t.get("basionimo"):
        L.append(f"- Basiónimo: {formato.cursiva_con_autor(t['basionimo'])}")
    if fotos:
        L += ["", f"![Foto]({fotos[0]['url']})", f"*Foto: {fotos[0]['autor']} — {fotos[0]['licencia']}*"]

    L += ["", "## 2. Hábitat y ubicación en el Perú", ""]
    if ia.get("habitat"):
        L.append(cur(ia["habitat"]))
    if h:
        L.append(f"- Registros en el Perú: {h.get('total_peru')} (mundo: {h.get('total_mundo')})")
        L.append("- Departamentos: " + ", ".join(f"{d} ({n})" for d, n in h.get("departamentos", {}).items()))
        L.append(f"- Altitud: {k.get('altitud')} s. n. m.")
    L.append(f"- Origen (catálogo): {cat.get('origen', '—')}")

    L += ["", "## 3. Composición química", ""]
    for g in ia.get("grupos_quimicos", []):
        L.append(f"- **{g.get('grupo')}:** {', '.join(formato.lista_compuestos(g.get('compuestos', [])))} — "
                 f"{cur(g.get('comentario', ''))} "
                 f"(fuente: {g.get('fuente', '')})")
    comp = f.get("compuestos") or []
    if comp:
        L.append(f"\nCompuestos reportados en Wikidata/LOTUS: {len(comp)}")
        confirmados = sum(1 for c in comp if c.get("verificacion") == quimica.CONFIRMADO)
        L.append(f"Confirmados en papers de PubMed: {confirmados} de {len(comp)}\n")
        for c in comp[:60]:
            L.append(f"- {formato.nombre_compuesto(c['nombre'], c.get('nombre_en'))} "
                     f"({quimica.a_subindice(c['formula'])}) — {c['familia']}"
                     + (f" — PubChem CID {c['cid']}" if c.get("cid") else "")
                     + f" — **{c.get('verificacion', '')}**"
                     + (f" ({c['motivo_alerta']})" if c.get("motivo_alerta") else ""))

    co = f.get("composicion_origen") or {}
    if co.get("muestras"):
        L += ["", "### Composición según el lugar de origen", "",
              "| Origen | Parte | Muestra | Extracción | Técnica / equipo | Compuestos mayoritarios (%) | Referencia |",
              "|---|---|---|---|---|---|---|"]
        for m in co["muestras"]:
            comp = "; ".join(f"{c['nombre']} {c['porcentaje']} %" for c in m["compuestos"])
            L.append(f"| {composicion.origen_texto(m)} | {m['parte_planta']} | {m['tipo_muestra']} | "
                     f"{m['metodo_extraccion'] or '—'} | {(m['tecnica_analitica'] + ' ' + m['equipo']).strip() or '—'} | "
                     f"{comp} | PMID {m['pmid']}, {m['revista']} {m['anio'] or ''}, {m['cuartil'] or 'Sin cuartil'} |")
    else:
        L += ["", "No se encontraron estudios que reporten la composición por región de origen."]

    L += ["", "## 4. Estructura del principio activo prioritario", ""]
    pr = f.get("principio") or {}
    pc = pr.get("pubchem") or {}
    if pc:
        L += [f"**{formato.nombre_compuesto(pr.get('nombre'), pr.get('nombre_ingles'))}** "
              f"({pr.get('nombre_ingles', '')}) — PubChem CID {pc['cid']}", "",
              f"![Estructura]({pc['imagen_2d']})", "",
              f"- Fórmula: {quimica.a_subindice(pc['formula'])}", f"- Peso molecular: {pc['peso_molecular']} g/mol",
              f"- IUPAC: {pc['iupac']}", f"- SMILES: `{pc['smiles']}`",
              f"- Lipinski: {'cumple' if pc['lipinski']['cumple'] else 'no cumple'}",
              f"- Reportado en esta planta (LOTUS): {'sí' if pr.get('en_lotus') else 'no confirmado'}",
              f"- Motivo: {cur(pr.get('motivo', ''))}"]
        if pr.get("pmids"):
            L.append(f"- Confirmado en los papers: PMID {', '.join(pr['pmids'][:6])}")
        if pr.get("aviso"):
            L.append(f"- Nota: {pr['aviso']}")
    else:
        L.append(pr.get("aviso") or "Sin datos de estructura.")

    L += ["", "## 5. Propiedades curativas", ""]
    if ia.get("evaluacion_evidencia"):
        L += [f"> {cur(ia['evaluacion_evidencia'])}", ""]
    if f.get("sin_evidencia"):
        L.append("No se encontró evidencia verificable en los papers que cumplen los criterios.")
    refs = {**(f.get("referencias") or {}), **{a["pmid"]: a for a in (f.get("papers") or {}).get("articulos", [])
                                                if a.get("pmid")}}
    for p in ia.get("propiedades", []):
        L.append(f"- **{p.get('propiedad')}** ({p.get('tipo_estudio')}): {cur(p.get('descripcion'))} "
                 f"[PMID {', '.join(p.get('pmids', []))}]")
        if p.get("fragmento"):
            L.append(f"  > «{p['fragmento']}» — {p.get('fragmento_es', '')}")
        for pm in p.get("pmids", []):
            if pm in refs:
                L.append(f"  - {pubmed.cita_vancouver(refs[pm])} ({refs[pm].get('cuartil') or 'Sin cuartil'}; "
                         f"{', '.join(refs[pm].get('bases') or [])})")
    if f.get("ia_descartadas"):
        L.append(f"\n> La IA propuso {len(f['ia_descartadas'])} afirmaciones sin respaldo y fueron descartadas.")

    L += ["", "## 6. Evidencia científica", "", "**Criterios de búsqueda**", ""]
    L += [f"- {x}" for x in criterios.lineas(f.get("criterios"))] + [""]
    for a in (f.get("papers") or {}).get("articulos", []):
        L += [f"### {cur(a['titulo'])}",
              f"{', '.join(a['autores'][:4])}{' et al.' if len(a['autores']) > 4 else ''} · *{a['revista']}* · "
              f"{a['anio']} · {a['idioma']} · {a['tipo_estudio']} · Evidencia **{a['nivel_evidencia']}** · "
              f"{a.get('cuartil') or 'Sin cuartil'} · {', '.join(a.get('bases') or [])}"
              + (f" · WoS: {a['wos']}" if a.get("wos") else ""), ""]
        if a.get("termino_alternativo"):
            L += [f"Encontrado por término alternativo: {cur(a['termino_alternativo'])}", ""]
        if f.get("resumenes_es", {}).get(a.get("pmid")):
            L += [cur(f["resumenes_es"][a["pmid"]]), ""]
        enlaces = ([f"[PubMed]({a['url_pubmed']})"] if a.get("url_pubmed") else []) + \
                  ([f"[DOI]({a['url_doi']})"] if a.get("url_doi") else []) + \
                  ([f"[ScienceDirect]({a['url_sciencedirect']})"] if a.get("url_sciencedirect") else []) + \
                  ([f"[Texto completo (PMC)]({a['url_pmc']})"] if a.get("url_pmc") else [])
        L += [" · ".join(enlaces), ""]

    if ia.get("precauciones"):
        L += ["## Precauciones", ""]
        L += [f"- {cur(p.get('texto'))} [PMID {', '.join(p.get('pmids', []))}]" for p in ia["precauciones"]]
    L += ["", "## Referencias (Vancouver)", ""]
    L += [f"{i}. {pubmed.cita_vancouver(a)}" for i, a in enumerate((f.get("papers") or {}).get("articulos", []), 1)]
    L += ["", f"Cita del libro: {catalogo.cita_libro(cat)}", "",
          "Fuentes: GBIF, iNaturalist, Wikidata/LOTUS, PubChem, PubMed, ScienceDirect, Web of Science.", "", f"**{AVISO_MEDICO}**"]
    return "\n".join(L)
