"""Clasificación de plantas por enfermedad según el libro y la evidencia de PubMed."""
import datetime as dt
import json

import config
from fuentes import http, pubmed, taxonomia
from ia import prompts
from ia.proveedores import ErrorIA, ProveedorBase, obtener_proveedor
from servicios import catalogo, criterios, formato
from servicios.ficha import AVISO_MEDICO, ORDEN_NIVEL, _papers_para_ia, verificar_respuesta_ia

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
            res = {"total": 0, "articulos": [], "url_busqueda": ""}
        niveles = sorted((a["nivel_evidencia"] for a in res["articulos"]),
                         key=lambda n: ORDEN_NIVEL.get(n, 9))
        ranking.append({
            "nombre_comun": fila["nombre_comun"], "nombre_cientifico": nombre,
            "region": fila["region_peru"], "origen": fila["origen"],
            "cita_libro": catalogo.cita_libro(fila.to_dict()),
            "papers": res["total"], "mejor_nivel": niveles[0] if niveles else "Sin datos",
            "articulos": res["articulos"], "url_busqueda": res.get("url_busqueda", ""),
            "criterios": res.get("criterios"),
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
        except (ErrorIA, http.ErrorFuente) as e:
            r["errores"]["ia"] = str(e)
        # Si ningún modelo respondió, no se atribuye la respuesta a ninguno
        r["ia_modelo_real"] = "" if "ia" in r["errores"] else (
            getattr(proveedor, "modelo_real", "") or proveedor.modelo)
        r["ia_avisos"] = list(getattr(proveedor, "avisos", []))
    # Si alguna consulta a las fuentes falló, el resultado está incompleto y no se guarda
    r["incompleto"] = any(k != "ia" for k in r["errores"])
    return r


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
    if ia.get("resumen"):
        L += ["## Resumen", cur(ia["resumen"]), ""]
    L += ["## Ranking de plantas por evidencia", "",
          "| # | Planta | Nombre científico | Papers | Mejor nivel | Cita del libro |", "|---|---|---|---|---|---|"]
    for i, p in enumerate(r["ranking"], 1):
        L.append(f"| {i} | {p['nombre_comun']} | *{p['nombre_cientifico']}* | {p['papers']} | "
                 f"{p['mejor_nivel']} | {p['cita_libro']} |")
    L += ["", "Papers que cumplen los criterios (Q1-Q2, últimos años) por planta; cada referencia indica su cuartil."]
    if ia.get("ranking"):
        L += ["", "### Justificación del ranking", ""]
        L += [f"{i}. *{x.get('planta')}*: {cur(x.get('justificacion'))} [PMID {', '.join(x['pmids'])}]"
              for i, x in justificaciones(r)]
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
