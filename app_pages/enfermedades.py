"""Página «Plantas por enfermedad»."""
import html
import re

import pandas as pd
import streamlit as st

import config
from fuentes import http, pubmed
from servicios import cache, catalogo, composicion, enfermedades, evidencia, formato, informe_pdf
from ui import componentes as ui

PAPERS_POR_PLANTA = 3
RAPIDOS = [("resfrios", "Resfriado común"), ("gripe", "Gripe"), ("diabetes", "Diabetes tipo 2"),
           ("gastritis", "Gastritis"), ("higado", "Hígado graso"), ("hipertension", "Hipertensión"),
           ("faringitis", "Faringitis"), ("colesterol", "Colesterol alto"), ("ansiedad", "Ansiedad"),
           ("infeccion_urinaria", "Infección urinaria")]


@st.cache_data(ttl="1h", show_spinner=False)
def fotos() -> dict:
    try:
        return cache.fotos_catalogo()
    except http.ErrorFuente:
        return {}


def etiqueta(clave: str) -> str:
    e = catalogo.enfermedad(clave)
    return f"{e.get('categoria') or e.get('sistema', '')} · {catalogo.etiqueta_enfermedad(e)}"


def elegir(clave: str) -> None:
    st.session_state.enf_clave = clave


def actualizar() -> None:
    st.session_state.enf_forzar = True


def ver_ficha(nombre_cientifico: str) -> None:
    st.session_state.objetivo = nombre_cientifico
    st.session_state.candidatos = None
    st.session_state.texto_buscado = ""
    st.session_state.forzar = False
    st.switch_page("app_pages/ficha.py")


def cargar(clave: str) -> tuple[dict, bool] | None:
    forzar = st.session_state.pop("enf_forzar", False)
    actual = st.session_state.get("enf_resultado")
    if actual and actual[0] == clave and not forzar:
        return actual[1], actual[2]
    with st.status("Analizando la evidencia en PubMed…", expanded=True) as estado:
        def progreso(paso: str) -> None:
            estado.update(label=paso)
            st.write(paso)
        try:
            r, de_cache = cache.obtener_enfermedad(clave, PAPERS_POR_PLANTA, st.session_state.get("anios_recientes", config.ANIOS_DEFECTO), forzar=forzar,
                                                   progreso=progreso)
        except http.ErrorFuente as e:
            estado.update(label="No se pudo consultar PubMed", state="error")
            st.error(f"No se pudo completar el análisis: {ui.md(e)}", icon=":material/error:")
            return None
        estado.update(label="Análisis listo", state="complete", expanded=False)
    st.session_state.enf_resultado = (clave, r, de_cache)
    return r, de_cache


def texto_ia(texto, r: dict) -> str:
    return ui.texto_ia(texto, [p["nombre_cientifico"] for p in r.get("ranking") or []])


def selector() -> str | None:
    st.session_state.setdefault("enf_clave", None)
    c1, c2 = st.columns([1, 1.4])
    categoria = c1.selectbox("Categoría", catalogo.categorias(), index=None, placeholder="Todas",
                             key="enf_categoria")
    texto = c2.text_input("Buscar por nombre común o científico", key="enf_buscar",
                          placeholder="Ej.: presión alta, hypertension, migrana")
    claves = [e["clave"] for e in catalogo.buscar_enfermedades(texto, categoria)]
    actual = st.session_state.enf_clave
    if actual and actual not in claves:  # la enfermedad elegida sigue visible aunque no cumpla el filtro
        claves.insert(0, actual)
    st.selectbox(f"Enfermedad · {len(claves)} temas agrupados por categoría", claves, format_func=etiqueta,
                 index=None, placeholder="Buscar o elegir una enfermedad", key="enf_clave")
    st.caption("Accesos rápidos")
    with st.container(horizontal=True, gap="small"):
        for clave, texto in RAPIDOS:
            st.button(texto, key=f"rapido_{clave}", icon=":material/medical_information:",
                      type="primary" if st.session_state.enf_clave == clave else "secondary",
                      on_click=elegir, args=(clave,))
    return st.session_state.enf_clave


def aviso_cache(r: dict, de_cache: bool) -> None:
    fecha = cache.fecha_legible(r.get("generado"))
    if de_cache:
        texto = f":material/history: Análisis generado el {fecha}."
    else:
        texto = f":material/bolt: Análisis generado el {fecha}."
    c1, c2 = st.columns([4, 1.4], vertical_alignment="center")
    c1.caption(texto + f" Hasta {PAPERS_POR_PLANTA} papers por planta.")
    c2.button("Actualizar análisis", icon=":material/refresh:", width="stretch", on_click=actualizar,
              help="Vuelve a consultar PubMed y la IA.")
    if r.get("incompleto"):
        st.error("Resultado incompleto: fallaron consultas a las fuentes ("
                 + "; ".join(f"{ui.md(k)}" for k in r["errores"] if k != "ia") + "). No se guardó; "
                 "use «Actualizar análisis» para repetirlo.", icon=":material/error:")
    elif r.get("errores") and any(k != "ia" for k in r["errores"]):
        st.caption(":orange[:material/warning: Fuentes sin respuesta: "
                   + "; ".join(f"{ui.md(k)}" for k in r["errores"]) + ".]")


def cabecera(r: dict) -> None:
    e = r["enfermedad"]
    st.markdown(f"### {ui.md(catalogo.etiqueta_enfermedad(e))}")
    actual = catalogo.enfermedad(e.get("clave", "")) or e
    if actual.get("nombre_medico"):
        st.caption(f"{ui.md(actual.get('categoria', ''))} · Nombre médico: *{ui.md(actual['nombre_medico'])}*")
    st.caption(f":material/menu_book: {ui.md(catalogo.fuente_enfermedad(e, r['libro']))}")
    if catalogo.es_oncologica(e):
        st.warning(enfermedades.AVISO_ONCOLOGIA, icon=":material/health_and_safety:")
    ranking = r["ranking"]
    con_evidencia = [p for p in ranking if p["papers"]]
    niveles = sorted((p["mejor_nivel"] for p in con_evidencia), key=lambda n: ["Alta", "Media", "Baja"].index(n)
                     if n in ("Alta", "Media", "Baja") else 9)
    with st.container(horizontal=True, gap="small"):
        ui.sello(config.ETIQUETA_IA, icono=":material/smart_toy:", color="gray",
                 ayuda=f"Modelo: {r.get('ia_modelo_real') or 'sin IA'}")
        if r.get("ia_descartadas"):
            st.badge(f"{len(r['ia_descartadas'])} afirmaciones sin respaldo descartadas", color="orange",
                     icon=":material/block:")
    ui.criterios_busqueda(r.get("criterios"))
    cols = st.columns(4)
    with cols[0]:
        ui.kpi("Plantas evaluadas", len(ranking), "Plantas del catálogo asociadas a este tema en el libro.")
    with cols[1]:
        ui.kpi("Con evidencia", len(con_evidencia), "Plantas con al menos un paper que cumple los criterios.")
    with cols[2]:
        ui.kpi("Papers (criterios)", ui.numero(sum(p["papers"] for p in ranking)))
    with cols[3]:
        ui.kpi("Evidencia máx.", niveles[0] if niveles else "Sin datos")


def tarjeta_planta(pos: int, p: dict, foto: dict | None) -> None:
    with st.container(border=True, height="stretch", gap="xsmall", key=f"tarjeta_planta_{pos}"):
        if foto and foto.get("url"):
            alt = f"Fotografía de {p['nombre_comun']} ({p['nombre_cientifico']})"
            st.html(f'<img class="pp-foto-catalogo" src="{html.escape(foto["url"])}" alt="{html.escape(alt)}" '
                    'loading="lazy">')
        st.markdown(f"**{pos}. {ui.md(p['nombre_comun'])}**  \n{ui.cursiva(p['nombre_cientifico'])}")
        with st.container(horizontal=True, gap="xxsmall"):
            if p["papers"]:
                st.badge(ui.plural(p["papers"], "paper"), icon=":material/description:", color="primary")
                ui.etiqueta_nivel(p["mejor_nivel"])
                if p.get("evidencia"):
                    st.badge(p["evidencia"], icon=":material/science:",
                             color="green" if p["evidencia"] == evidencia.CLINICA else "orange")
            else:
                st.badge("Sin papers que cumplan los criterios", icon=":material/description:", color="gray")
        st.space("stretch")
        if st.button("Ver ficha", key=f"enf_ver_{p['nombre_cientifico']}", icon=":material/arrow_forward:",
                     width="stretch"):
            ver_ficha(p["nombre_cientifico"])


def seccion_ranking(r: dict) -> None:
    st.markdown("#### Ranking de plantas")
    ranking = r["ranking"]
    if not ranking:
        st.info("Ninguna planta del catálogo está asociada a este tema.",
                icon=":material/info:")
        return
    st.caption("Orden: mejor nivel de evidencia (humanos > animales > in vitro) y número de papers.")
    fotos_plantas = fotos()
    with st.grid(4, min_column_width=220, gap="medium"):
        for i, p in enumerate(ranking, 1):
            tarjeta_planta(i, p, fotos_plantas.get(p["nombre_cientifico"]))
    ia = r.get("ia") or {}
    if ia.get("ranking"):
        with st.container(border=True, key="tarjeta_justificacion"):
            st.markdown("**Justificación del ranking** · " + config.ETIQUETA_IA)
            for i, x in enfermedades.justificaciones(r):
                st.markdown(f"{i}. {ui.cursiva(x.get('planta'))}: {texto_ia(x.get('justificacion'), r)}  \n"
                            f"Respaldo: {ui.enlaces_pmids(x.get('pmids'))}")


def seccion_evidencia_plantas(r: dict) -> None:
    con_papers = [p for p in r.get("ranking") or [] if p["articulos"]]
    if not con_papers:
        if r.get("ranking"):
            st.info(composicion.SIN_EVIDENCIA + ".", icon=":material/search_off:")
        return
    st.markdown("#### Evidencia por planta")
    st.caption("Solo papers Q1-Q2 de PubMed, ScienceDirect o Web of Science. «Evidencia preclínica»: in vitro o en "
               "animales, no comprobada en humanos. Ninguna planta se presenta como cura.")
    detalle = enfermedades.evidencias_por_planta(r)
    for p in con_papers:
        titulo = f"{p['nombre_comun']} — *{p['nombre_cientifico']}* · {p.get('evidencia') or p['mejor_nivel']}"
        with st.expander(titulo):
            items = detalle.get(p["nombre_cientifico"], [])
            if not items:
                st.caption("Sin actividades verificadas con cita textual; se listan los papers que cumplen los criterios.")
            por_pmid = {a["pmid"]: a for a in p["articulos"] if a.get("pmid")}
            for x in items:
                with st.container(horizontal=True, gap="small"):
                    st.badge(x["nivel"], color="blue", icon=":material/science:")
                    st.badge(x["evidencia"], color="green" if x["evidencia"] == evidencia.CLINICA else "orange")
                if x.get("aviso"):
                    st.caption(f":orange[:material/warning: **{x['aviso']}**]")
                for et, c in enfermedades.ETIQUETAS_EVIDENCIA:
                    st.markdown(f"**{et}:** {texto_ia(x.get(c), r)}")
                for n, ref in enumerate(x["referencias"], 1):
                    if ref.get("fragmento"):
                        st.markdown(f"> «{ui.md(ref['fragmento'])}»")
                    a = por_pmid.get(ref["pmid"])
                    cita = ui.md(pubmed.cita_vancouver(a)) if a else ""
                    st.caption(f"[{n}] {cita} {ui.enlace_pmid(ref['pmid'])} · {ref.get('nivel', '')}")
            if not items:
                for n, a in enumerate(p["articulos"], 1):
                    st.caption(f"[{n}] {ui.md(pubmed.cita_vancouver(a))} **{a.get('cuartil') or 'Sin cuartil'}** · "
                               f"{ui.enlace_pmid(a['pmid']) if a.get('pmid') else ''} · "
                               f"{evidencia.nivel_articulo(a)}")


def seccion_analisis(r: dict) -> None:
    ia = r.get("ia") or {}
    e = r["enfermedad"]
    st.markdown("#### Análisis")
    if not ia:
        st.info("Análisis no disponible para este tema.", icon=":material/smart_toy:")
    if ia.get("resumen"):
        with st.container(border=True, key="tarjeta_analisis"):
            st.caption(config.ETIQUETA_IA)
            st.markdown(texto_ia(ia["resumen"], r))
    st.markdown("#### Plan de acción educativo")
    pasos = ia.get("plan_accion") or [{"paso": 1, "pmids": [],
                                       "accion": "Evaluación médica: acudir a un profesional de salud para "
                                                 "el diagnóstico."}]
    for p in pasos:
        respaldo = f"  \nRespaldo: {ui.enlaces_pmids(p['pmids'])}" if p.get("pmids") else ""
        st.markdown(f"{p['paso']}. {texto_ia(p.get('accion'), r)}{respaldo}")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("#### Señales de alarma")
        if e.get("senales_alarma"):
            st.warning("Acude al médico sin demora si presentas:\n\n"
                       + "\n".join(f"- {ui.md(s)}" for s in e["senales_alarma"]), icon=":material/emergency:")
        else:
            st.caption("El libro no lista señales de alarma para este tema.")
    with c2:
        st.markdown("#### Precauciones")
        if ia.get("precauciones"):
            for p in ia["precauciones"]:
                st.markdown(f"- {texto_ia(p.get('texto'), r)} {ui.enlaces_pmids(p.get('pmids'))}")
        else:
            st.caption("Sin precauciones específicas en los papers revisados.")


def seccion_otras(r: dict) -> None:
    st.markdown("#### Otras plantas peruanas, andinas o amazónicas estudiadas")
    otras = (r.get("otras") or {}).get("articulos") or []
    total = (r.get("otras") or {}).get("total", 0)
    if not otras:
        st.caption("Sin papers adicionales que cumplan los criterios.")
        return
    st.caption(f"Papers sobre plantas de la región que cumplen los criterios: {ui.numero(total)}; "
               "se muestran los más relevantes.")
    tabla = pd.DataFrame([{
        "Año": a.get("anio"), "Título": a.get("titulo"), "Revista": a.get("revista_abrev") or a.get("revista"),
        "Cuartil": a.get("cuartil"), "Tipo de estudio": a.get("tipo_estudio"), "Nivel": [a.get("nivel_evidencia")],
        "PubMed": a.get("url_pubmed")} for a in otras])
    st.dataframe(
        tabla, hide_index=True,
        alt=f"Tabla de {len(tabla)} papers de otras plantas con año, título, revista, tipo de estudio y nivel",
        column_config={
            "Año": st.column_config.NumberColumn(format="%d", width="small"),
            "Título": st.column_config.TextColumn(width="large"),
            "Nivel": st.column_config.MultiselectColumn(
                options=["Alta", "Media", "Baja"], color=[ui.HEX_NIVEL[n] for n in ("Alta", "Media", "Baja")]),
            "PubMed": st.column_config.LinkColumn(display_text=r"pubmed\.ncbi\.nlm\.nih\.gov/(\d+)"),
        })


def descargas(r: dict) -> None:
    base = re.sub(r"[^a-z0-9]+", "_", catalogo.normalizar(r["enfermedad"]["nombre"])).strip("_")
    with st.container(horizontal=True, gap="small"):
        st.download_button("Descargar informe PDF", data=lambda: informe_pdf.generar_pdf_enfermedad(r),
                           file_name=f"enfermedad_{base}.pdf", mime="application/pdf", type="primary",
                           icon=":material/picture_as_pdf:", on_click="ignore")
        st.download_button("Descargar informe (.md)", data=enfermedades.informe_a_markdown(r),
                           file_name=f"enfermedad_{base}.md", mime="text/markdown",
                           icon=":material/download:", on_click="ignore")


st.title("Plantas por enfermedad", anchor=False)
st.caption(f"Clasificación de las plantas del catálogo según el libro «{catalogo.nombre_libro()}» "
           "(capítulo 13) y la evidencia científica de PubMed.")
clave = selector()
if not clave:
    st.caption("Seleccione un tema o un acceso rápido.")
else:
    resultado = cargar(clave)
    if resultado:
        r, de_cache = resultado
        aviso_cache(r, de_cache)
        cabecera(r)
        seccion_ranking(r)
        seccion_evidencia_plantas(r)
        seccion_analisis(r)
        seccion_otras(r)
        st.divider()
        st.info(ui.AVISO_MEDICO, icon=":material/health_and_safety:")
        descargas(r)
