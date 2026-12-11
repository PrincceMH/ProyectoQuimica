"""Clasificación de plantas por enfermedad según el libro y la evidencia de PubMed."""
import datetime as dt
import json

import config
from fuentes import http, pubmed, taxonomia
from ia import prompts
from ia.proveedores import ErrorIA, ProveedorBase, obtener_proveedor
from servicios import catalogo, criterios, evidencia, formato
from servicios.ficha import AVISO_MEDICO, ORDEN_NIVEL, _papers_para_ia, verificar_respuesta_ia

# Versión del resultado guardado: 2 = criterios del módulo «enfermedad» y evidencias verificadas por planta
VERSION_CACHE = 2
AVISO_ONCOLOGIA = ("Las plantas medicinales no sustituyen el tratamiento médico del cáncer. Solo se lista "
                   "investigación científica; ninguna planta ha demostrado curar el cáncer. Consulte a su oncólogo.")
FILTRO_PERU = ("(Peru[tiab] OR Peruvian[tiab] OR Andean[tiab] OR Andes[tiab] OR Amazonian[tiab]) "
               "AND (plant[tiab] OR plants[tiab] OR extract[tiab] OR medicinal[tiab])")


def analizar_enfermedad(clave: str, papers_por_planta: int = 3, anios_recientes: int = config.ANIOS_DEFECTO,
                        proveedor: ProveedorBase | None = None, progreso=None,
                        cuartiles=config.CUARTILES_ENFERMEDAD) -> dict:
    avisar = progreso or (lambda _t: None)
    proveedor = proveedor or obtener_proveedor()
    enf = catalogo.enfermedad(clave)
    if not enf:
        raise ValueError(f"Enfermedad desconocida: {clave}")
    r = {"enfermedad": enf, "libro": catalogo.nombre_libro(), "errores": {},
         "generado": dt.datetime.now().isoformat(timespec="minutes"),
         "parametros": {"n_papers": papers_por_planta, "anios_recientes": anios_recientes,
                        "cuartiles": list(cuartiles)},
         "ia_proveedor": proveedor.descripcion(), "ia": {}, "ia_descartadas": []}

    # Estricto: solo Q1-Q2 y la antigüedad del módulo «enfermedad», aunque la búsqueda devuelva otros
    modulo = criterios.criterio_modulo("enfermedad")

    def cumplen(articulos: list[dict]) -> list[dict]:
        return criterios.filtrar(articulos, modulo["anios"], modulo["cuartiles"])

    ranking, lista_criterios = [], []
    for _, fila in catalogo.plantas_por_enfermedad(clave).iterrows():
        nombre = fila["nombre_cientifico"]
        avisar(f"PubMed: {fila['nombre_comun']} ({nombre})")
        try:
            try:
                clave_gbif = taxonomia.buscar_taxon(nombre)["clave_gbif"]
            except http.ErrorFuente:
                clave_gbif = None
            alternativos = catalogo.terminos_alternativos(nombre, clave_gbif)
            res = criterios.buscar_evidencia(
                nombre, alternativos, enf["consulta_pubmed"], enf.get("terminos_libres", ""),
                anios_recientes, cuartiles, papers_por_planta, candidatos=40)
            lista_criterios.append(res["criterios"])
        except http.ErrorFuente as e:
            r["errores"][nombre] = str(e)
            alternativos = []
            res = {"total": 0, "articulos": [], "url_busqueda": ""}
        res["articulos"] = cumplen(res["articulos"])
        res["total"] = res["total"] if res["articulos"] else 0
        niveles = sorted((a["nivel_evidencia"] for a in res["articulos"]),
                         key=lambda n: ORDEN_NIVEL.get(n, 9))
        ranking.append({
            "nombre_comun": fila["nombre_comun"], "nombre_cientifico": nombre,
            "region": fila["region_peru"], "origen": fila["origen"],
            "cita_libro": catalogo.cita_libro(fila.to_dict()),
            "papers": res["total"], "mejor_nivel": niveles[0] if niveles else "Sin datos",
            "articulos": res["articulos"], "url_busqueda": res.get("url_busqueda", ""),
            "criterios": res.get("criterios"), "sinonimos": alternativos,
            **nivel_planta(res["articulos"]),
        })
    ranking.sort(key=lambda x: (ORDEN_NIVEL.get(x["mejor_nivel"], 9), -x["papers"]))
    r["ranking"] = ranking
    r["criterios"] = criterios.unir_criterios(lista_criterios)

    avisar("PubMed: otras plantas peruanas estudiadas")
    try:
        r["otras"] = criterios.buscar_general(
            f"{enf['consulta_pubmed']} AND {FILTRO_PERU} AND {pubmed.FILTRO_IDIOMA}", anios_recientes,
            cuartiles, 6)
    except http.ErrorFuente as e:
        r["errores"]["otras"] = str(e)
        r["otras"] = {"total": 0, "articulos": []}
    r["otras"]["articulos"] = cumplen(r["otras"]["articulos"])

    todos = [a for p in ranking for a in p["articulos"]] + r["otras"]["articulos"]
    if proveedor.disponible and todos:
        avisar(f"Análisis con IA ({proveedor.descripcion()})")
        datos = {
            "enfermedad": catalogo.etiqueta_enfermedad(enf),
            "senales_alarma": enf["senales_alarma"],
            "plantas": [{"nombre_cientifico": p["nombre_cientifico"], "nombre_comun": p["nombre_comun"],
                         "total_papers_pubmed": p["papers"],
                         "papers": _papers_para_ia(p["articulos"], 900)} for p in ranking],
            "otros_papers_peru": _papers_para_ia(r["otras"]["articulos"], 900),
        }
        try:
            crudo = proveedor.generar_json(prompts.ENFERMEDAD, "DATOS:\n" + json.dumps(datos, ensure_ascii=False))
            r["ia"], r["ia_descartadas"] = verificar_respuesta_ia(crudo, [a["pmid"] for a in todos])
            r["ia"]["evidencias"], descartadas = verificar_evidencias((crudo or {}).get("evidencias"), ranking)
            r["ia_descartadas"] += descartadas
        except (ErrorIA, http.ErrorFuente) as e:
            r["errores"]["ia"] = str(e)
        # Si ningún modelo respondió, no se atribuye la respuesta a ninguno
        r["ia_modelo_real"] = "" if "ia" in r["errores"] else (
            getattr(proveedor, "modelo_real", "") or proveedor.modelo)
        r["ia_avisos"] = list(getattr(proveedor, "avisos", []))
    # Si alguna consulta a las fuentes falló, el resultado está incompleto y no se guarda
    r["incompleto"] = any(k != "ia" for k in r["errores"])
    r["version"] = VERSION_CACHE
    return r


def nivel_planta(articulos: list[dict]) -> dict:
    # Nivel de evidencia de la planta según sus papers: «clínica» solo con estudios en humanos
    item = evidencia.resumir({"referencias": [
        {"nivel": (n := evidencia.nivel_articulo(a)), "en_humanos": evidencia.en_humanos(n, a)} for a in articulos]})
    return {"nivel": item["nivel"] if articulos else "Sin datos",
            "evidencia": item["evidencia"] if articulos else "Sin evidencia"}


def verificar_evidencias(items, ranking: list[dict]) -> tuple[list[dict], list[dict]]:
    # Cada planta solo puede citar sus propios papers (Q1-Q2) con cita textual verificada
    conservados, descartadas = [], []
    por_planta = {p["nombre_cientifico"]: p for p in ranking}
    for item in items or []:
        if not isinstance(item, dict):
            continue
        p = por_planta.get(item.get("planta"))
        if not p:
            descartadas.append({"seccion": "evidencias", "texto": str(item.get("planta", ""))[:80],
                                "motivo": "planta fuera del análisis"})
            continue
        ok, malas = evidencia.verificar_items(
            [item], {a["pmid"]: a for a in p["articulos"] if a.get("pmid")},
            [p["nombre_cientifico"]] + list(p.get("sinonimos") or []), "evidencias", "actividad",
            evidencia.CAMPOS_ENFERMEDAD)
        conservados += ok
        descartadas += malas
    return conservados, descartadas


def evidencias_por_planta(r: dict) -> dict[str, list[dict]]:
    # Resultados guardados sin «evidencias» (versión 1) devuelven un diccionario vacío
    salida: dict[str, list[dict]] = {}
    for x in (r.get("ia") or {}).get("evidencias") or []:
        salida.setdefault(x.get("planta"), []).append(x)
    return salida


ETIQUETAS_EVIDENCIA = (("Actividad farmacológica estudiada", "actividad"),
                       ("Principios activos relacionados", "principios_activos"),
                       ("Mecanismo de acción", "mecanismo"), ("Extracto / preparación", "preparacion"),
                       ("Resultados", "resultados"), ("Contraindicaciones, toxicidad o interacciones", "toxicidad"))


def justificaciones(r: dict) -> list[tuple[int, dict]]:
    posicion = {p["nombre_cientifico"]: i for i, p in enumerate(r.get("ranking") or [], 1)}
    items = [(posicion[x.get("planta")], x) for x in (r.get("ia") or {}).get("ranking") or []
             if x.get("planta") in posicion]
    return sorted(items, key=lambda par: par[0])


def informe_a_markdown(r: dict) -> str:
    e = r["enfermedad"]
    ia = r.get("ia") or {}
    binomios = [p["nombre_cientifico"] for p in r["ranking"]]

    def cur(texto) -> str:
        return formato.cursivas(str(texto or ""), binomios)

    L = [f"# {catalogo.etiqueta_enfermedad(e)}", "",
         f"*{catalogo.fuente_enfermedad(e, r['libro'])}*  ",
         f"*Generado:* {r['generado']} · {config.ETIQUETA_IA}", ""]
    if catalogo.es_oncologica(e):
        L += [f"> **{AVISO_ONCOLOGIA}**", ""]
    if ia.get("resumen"):
        L += ["## Resumen", cur(ia["resumen"]), ""]
    L += ["## Ranking de plantas por evidencia", "",
          "| # | Planta | Nombre científico | Papers | Mejor nivel | Tipo de evidencia | Cita del libro |",
          "|---|---|---|---|---|---|---|"]
    for i, p in enumerate(r["ranking"], 1):
        L.append(f"| {i} | {p['nombre_comun']} | *{p['nombre_cientifico']}* | {p['papers']} | "
                 f"{p['mejor_nivel']} | {p.get('evidencia') or '—'} | {p['cita_libro']} |")
    L += ["", "Papers que cumplen los criterios (Q1-Q2, últimos años) por planta; cada referencia indica su cuartil."]
    if ia.get("ranking"):
        L += ["", "### Justificación del ranking", ""]
        L += [f"{i}. *{x.get('planta')}*: {cur(x.get('justificacion'))} [PMID {', '.join(x['pmids'])}]"
              for i, x in justificaciones(r)]
    detalle = evidencias_por_planta(r)
    if detalle:
        L += ["", "## Evidencia por planta", ""]
        refs = {a["pmid"]: a for p in r["ranking"] for a in p["articulos"] if a.get("pmid")}
        for p in r["ranking"]:
            for x in detalle.get(p["nombre_cientifico"], []):
                L += [f"### {p['nombre_comun']} — *{p['nombre_cientifico']}*",
                      f"**Nivel de evidencia:** {x['nivel']} · {x['evidencia']}"
                      + (f" — **{x['aviso']}**" if x.get("aviso") else "")]
                L += [f"- **{et}:** {cur(x.get(c))}" for et, c in ETIQUETAS_EVIDENCIA]
                L.append("- **Referencias:**")
                for i, ref in enumerate(x["referencias"], 1):
                    cita = pubmed.cita_vancouver(refs[ref["pmid"]]) if ref["pmid"] in refs else f"PMID {ref['pmid']}"
                    L.append(f"  {i}. [{cita}](https://pubmed.ncbi.nlm.nih.gov/{ref['pmid']}/) — {ref.get('nivel')}")
                    if ref.get("fragmento"):
                        L.append(f"     > «{ref['fragmento']}»")
                L.append("")
    if ia.get("plan_accion"):
        L += ["", "## Plan de acción educativo", ""]
        L += [f"{p['paso']}. {cur(p.get('accion'))}" + (f" [PMID {', '.join(p['pmids'])}]" if p.get("pmids") else "")
              for p in ia["plan_accion"]]
    if e["senales_alarma"]:
        L += ["", "## Señales de alarma", ""] + [f"- {s}" for s in e["senales_alarma"]]
    if ia.get("precauciones"):
        L += ["", "## Precauciones", ""] + [f"- {cur(p.get('texto'))}" for p in ia["precauciones"]]
    if r.get("ia_descartadas"):
        L += ["", f"> La IA propuso {len(r['ia_descartadas'])} afirmaciones sin respaldo y fueron descartadas."]
    L += ["", "## Criterios de búsqueda", ""] + [f"- {x}" for x in criterios.lineas(r.get("criterios"))]
    L += ["", "## Referencias (Vancouver)", ""]
    todos = [a for p in r["ranking"] for a in p["articulos"]] + r.get("otras", {}).get("articulos", [])
    vistos = set()
    n = 0
    for a in todos:
        if a["pmid"] not in vistos:
            vistos.add(a["pmid"])
            n += 1
            L.append(f"{n}. {pubmed.cita_vancouver(a)}")
    L += ["", f"**{AVISO_MEDICO}**"]
    return "\n".join(L)
