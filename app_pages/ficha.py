"""Página «Ficha de planta»."""
import datetime as dt
import html
import json
import re

import altair as alt
import pandas as pd
import pydeck as pdk
import streamlit as st

import config
from fuentes import http, pubmed, quimica, taxonomia
from servicios import cache, catalogo, composicion, evidencia, formato, informe_pdf
from servicios.ficha import ETIQUETAS_PROPIEDAD, datos_limitados, ficha_a_markdown, fotos_ordenadas
from servicios.ficha import propiedades as propiedades_ficha
from ui import componentes as ui
from ui import estilos

PAISES = {
    "PE": "Perú", "EC": "Ecuador", "BO": "Bolivia", "CO": "Colombia", "AR": "Argentina",
    "VE": "Venezuela", "BR": "Brasil", "CL": "Chile", "MX": "México", "US": "Estados Unidos",
    "CR": "Costa Rica", "PA": "Panamá", "GT": "Guatemala", "HN": "Honduras", "NI": "Nicaragua",
    "SV": "El Salvador", "PY": "Paraguay", "UY": "Uruguay", "CU": "Cuba", "DO": "República Dominicana",
    "PR": "Puerto Rico", "GY": "Guyana", "SR": "Surinam", "GF": "Guayana Francesa", "ES": "España",
    "PT": "Portugal", "FR": "Francia", "IT": "Italia", "DE": "Alemania", "GB": "Reino Unido",
    "NL": "Países Bajos", "AU": "Australia", "NZ": "Nueva Zelanda", "ZA": "Sudáfrica", "IN": "India",
    "CN": "China", "JP": "Japón", "TW": "Taiwán", "ZZ": "Sin país asignado",
}
CONTEXTO = {"binomios": []}
COINCIDENCIA = {"EXACT": "EXACTA", "FUZZY": "APROXIMADA", "HIGHERRANK": "DE RANGO SUPERIOR"}
FUENTE_ERROR = {
    "taxonomia": "GBIF (taxonomía)", "nombres_comunes": "GBIF (nombres comunes)",
    "imagenes": "iNaturalist", "habitat": "GBIF (registros)", "compuestos": "Wikidata / LOTUS",
    "papers": "PubMed", "corpus": "PubMed (corpus completo)", "verificacion": "la verificación cruzada",
    "ia": "la IA", "principio": "la elección del principio activo", "pubchem": "PubChem",
}


@st.cache_data(ttl="1d", show_spinner=False)
def resolver(texto: str) -> list[dict]:
    return catalogo.resolver_nombre(texto)


def texto_ia(texto) -> str:
    return ui.texto_ia(texto, CONTEXTO["binomios"])


autor_foto = ui.autor_foto


def aviso_fuente(f: dict, *secciones: str) -> None:
    for s in secciones:
        if s in f.get("errores", {}):
            st.warning(f"No se pudo consultar {FUENTE_ERROR.get(s, s)}: {ui.md(f['errores'][s])}.",
                       icon=":material/cloud_off:")


def articulos_por_pmid(f: dict) -> dict:
    # Papers mostrados más las referencias citadas por la IA (todas cumplen los criterios)
    return {**(f.get("referencias") or {}), **{a["pmid"]: a for a in (f.get("papers") or {}).get("articulos", [])
                                                if a.get("pmid")}}


def pedir_ficha(nombre_cientifico: str, forzar: bool = False) -> None:
    st.session_state.objetivo = nombre_cientifico
    st.session_state.candidatos = None
    st.session_state.forzar = forzar


def al_elegir_catalogo() -> None:
    if st.session_state.get("sel_catalogo"):
        st.session_state.texto_buscado = ""
        pedir_ficha(st.session_state.sel_catalogo)


def buscador() -> None:
    plantas = catalogo.cargar_plantas()
    etiquetas = {r.nombre_cientifico: f"{r.nombre_comun} — {r.nombre_cientifico}"
                 for r in plantas.itertuples()}
    col_texto, col_catalogo = st.columns([3, 2], vertical_alignment="bottom")
    with col_texto:
        with st.form("form_busqueda", border=False):
            with st.container(horizontal=True, vertical_alignment="bottom"):
                texto = st.text_input("Buscar planta por nombre común o científico",
                                      placeholder="Ej.: muña, uña de gato, maca o Passiflora ligularis")
                enviar = st.form_submit_button("Buscar", type="primary", icon=":material/search:")
    with col_catalogo:
        st.selectbox("O elegir del catálogo", list(etiquetas), index=None,
                     format_func=etiquetas.get, placeholder="Seleccionar planta",
                     key="sel_catalogo", on_change=al_elegir_catalogo)

    if enviar and texto.strip():
        st.session_state.texto_buscado = texto.strip()
        try:
            with st.spinner("Buscando especie…"):
                candidatos = resolver(texto.strip())
        except http.ErrorFuente:
            # La excepción no queda en la caché de «resolver»: al volver la red se consulta otra vez
            st.error("No se pudo conectar con GBIF ni iNaturalist para buscar la especie. "
                     "Revisa la conexión a internet e intenta de nuevo.", icon=":material/wifi_off:")
        else:
            if not candidatos:
                st.warning(f"Sin resultados para «{ui.md(texto)}».", icon=":material/search_off:")
            elif len(candidatos) == 1:
                pedir_ficha(candidatos[0]["nombre_cientifico"])
            else:
                st.session_state.candidatos = candidatos

    candidatos = st.session_state.get("candidatos")
    if candidatos:
        with st.container(border=True, key="tarjeta_candidatos"):
            st.markdown(f"Se encontraron **{len(candidatos)} especies** para "
                        f"«{ui.md(st.session_state.get('texto_buscado', ''))}». Elige una:")
            st.caption("Ordenadas por número de registros en el Perú (GBIF).")

            def etiqueta(i: int) -> str:
                c = candidatos[i]
                partes = [c["nombre_cientifico"]]
                if c.get("nombre_comun"):
                    partes.append(c["nombre_comun"])
                if c.get("familia"):
                    partes.append(c["familia"])
                registros = (f"  ·  {ui.plural(c['registros_peru'], 'registro')} en el Perú"
                             if c.get("registros_peru") is not None else "")
                return " — ".join(partes) + registros + f"  ·  Origen: {c['origen']}"

            i = st.radio("Especie candidata", range(len(candidatos)), format_func=etiqueta,
                         label_visibility="collapsed")
            st.button("Ver ficha", type="primary", icon=":material/arrow_forward:",
                      on_click=pedir_ficha, args=(candidatos[i]["nombre_cientifico"],))


def cargar_si_corresponde() -> None:
    objetivo = st.session_state.get("objetivo")
    forzar = st.session_state.pop("forzar", False)
    if not objetivo or (not forzar and st.session_state.get("ficha_objetivo") == objetivo):
        return
    n_papers = st.session_state.get("n_papers", 8)
    anios = st.session_state.get("anios_recientes", config.ANIOS_DEFECTO)
    hueco = st.empty()
    with hueco.status(f"Generando ficha de {objetivo}…", expanded=True) as estado:
        def progreso(paso: str) -> None:
            estado.update(label=f"{paso}…")
            estado.write(paso)
        try:
            f, de_cache = cache.obtener_ficha(objetivo, n_papers, anios, forzar=forzar, progreso=progreso)
        except Exception as e:
            estado.update(label="No se pudo generar la ficha", state="error")
            st.error(f"No se pudo generar la ficha: {ui.md(e)}", icon=":material/error:")
            st.session_state.objetivo = None
            return
    hueco.empty()
    st.session_state.ficha = f
    st.session_state.ficha_de_cache = de_cache
    st.session_state.ficha_objetivo = objetivo
    st.session_state.ia_ultima = {
        "modelo_real": f.get("ia_modelo_real"),
        "modelo_configurado": (f.get("ia_proveedor") or "").split(" · ")[-1],
        "avisos": f.get("ia_avisos") or [],
        "de_cache": de_cache,
        "generado": f.get("generado"),
        "error": (f.get("errores") or {}).get("ia"),
    }


def aviso_cache(f: dict, de_cache: bool) -> None:
    par = f.get("parametros") or {}
    fecha = cache.fecha_legible(f.get("generado"))
    detalle = f"{par.get('n_papers', '—')} papers, {par.get('anios_recientes', '—')} años de investigación reciente"
    if de_cache:
        texto = f":material/history: Ficha generada el {fecha} ({detalle})."
    else:
        texto = f":material/bolt: Ficha generada el {fecha} ({detalle})."
    distinto = (par.get("n_papers") != st.session_state.get("n_papers", 8) or
                par.get("anios_recientes") != st.session_state.get("anios_recientes", config.ANIOS_DEFECTO))
    if distinto:
        texto += " Los parámetros de la barra lateral difieren de los usados."
    c1, c2 = st.columns([5, 1], vertical_alignment="center")
    c1.caption(texto)
    c2.button("Actualizar ficha", icon=":material/refresh:", width="stretch",
              help="Vuelve a consultar las fuentes y la IA.",
              on_click=pedir_ficha, args=(st.session_state.get("ficha_objetivo"), True))


def nombre_comun_principal(f: dict) -> str:
    cat = f.get("catalogo") or {}
    if cat.get("nombre_comun"):
        return cat["nombre_comun"]
    todos = [n for lista in (f.get("nombres_comunes") or {}).values() for n in lista]
    buscado = catalogo.normalizar(st.session_state.get("texto_buscado") or "")
    for n in todos:
        if buscado and catalogo.normalizar(n) == buscado:
            return n
    inat = (f.get("imagenes") or {}).get("nombre_comun_es")
    if inat:
        return inat[:1].upper() + inat[1:]
    espanol = (f.get("nombres_comunes") or {}).get("Español") or []
    return espanol[0] if espanol else f["nombre_cientifico"]


def otros_nombres(f: dict, principal: str, maximo: int = 5) -> list[str]:
    espanol = (f.get("nombres_comunes") or {}).get("Español") or []
    otros = [n for n in espanol if catalogo.normalizar(n) != catalogo.normalizar(principal)]
    return otros[:maximo]


def credito_foto(foto: dict) -> str:
    return (f"Autor: {ui.md(autor_foto(foto.get('autor')))} · Licencia: {foto.get('licencia') or 'sin dato'} · "
            f"{foto.get('fuente', '')}")


def miniatura(foto: dict, nombre: str) -> str:
    autor, licencia = autor_foto(foto.get("autor")), foto.get("licencia") or "sin dato"
    credito = html.escape(f"{autor} · {licencia}")
    return (f'<a class="pp-mini" href="{html.escape(foto.get("enlace") or foto["url"])}" target="_blank" '
            f'rel="noopener noreferrer" title="{credito} (abrir el original)">'
            f'<img src="{html.escape(foto.get("miniatura") or foto["url"])}" loading="lazy" '
            f'alt="{html.escape(f"Fotografía de {nombre} por {autor}")}"><span>{credito}</span></a>')


def cabecera(f: dict) -> None:
    t = f.get("taxonomia") or {}
    cat = f.get("catalogo") or {}
    ia = f.get("ia") or {}
    k = f.get("kpi") or {}
    principio = f.get("principio") or {}
    fotos = fotos_ordenadas(f)

    izq, der = st.columns([3, 2], gap="large")
    with izq:
        principal = nombre_comun_principal(f)
        st.title(principal, anchor=False)
        st.subheader(f"{ui.cursiva(f['nombre_cientifico'])} {ui.md(t.get('autor', ''))}", anchor=False)
        otros = otros_nombres(f, principal)
        if otros:
            st.caption("También llamada: " + ui.md(", ".join(otros)))
        datos = []
        if t.get("familia") or cat.get("familia"):
            datos.append(f"Familia **{ui.md(t.get('familia') or cat.get('familia'))}**")
        if cat.get("region_peru"):
            datos.append(f"Región: {ui.md(cat['region_peru'])}")
        if cat.get("origen"):
            datos.append(f"Origen: {ui.md(cat['origen'])}")
        if datos:
            st.markdown(" · ".join(datos))

        with st.container(horizontal=True, gap="small"):
            if t:
                tipo = COINCIDENCIA.get(t.get("tipo_coincidencia"), t.get("tipo_coincidencia"))
                ui.sello(f"Verificado en GBIF (coincidencia {tipo}, confianza {t.get('confianza')} %)",
                         color="green" if t.get("tipo_coincidencia") == "EXACT" else "orange")
            if f.get("compuestos"):
                ui.sello(f"Reportado en LOTUS/Wikidata · {k.get('compuestos', 0)} compuestos",
                         icono=":material/science:", color="blue")
            if principio.get("cid"):
                ui.sello(f"PubChem CID {principio['cid']}", icono=":material/biotech:", color="blue")
            n = k.get("papers", 0)
            if n:
                ui.sello(f"Respaldado por {ui.plural(n, 'paper')}", icono=":material/description:", color="primary")
            else:
                ui.sello("Sin papers en PubMed", icono=":material/description:", color="gray")
            limitados = datos_limitados(f)
            if limitados:
                ui.sello("Datos limitados", icono=":material/warning:", color="orange",
                         ayuda=f"Pocos datos para sacar conclusiones: {limitados}.")

        with st.container(border=True, key="tarjeta_resumen"):
            st.caption(config.ETIQUETA_IA)
            if ia.get("resumen_ejecutivo"):
                st.markdown(texto_ia(ia["resumen_ejecutivo"]))
            elif cat.get("uso_tradicional"):
                st.markdown(f"**Uso tradicional:** {ui.md(cat['uso_tradicional'])}")
                st.caption("Resumen no disponible.")
            else:
                st.caption("Resumen no disponible.")
    with der:
        if fotos:
            foto = fotos[0]
            st.image(foto["url"], width="stretch", link=foto.get("enlace"),
                     alt=f"Fotografía de la planta {f['nombre_cientifico']}")
            st.caption(credito_foto(foto))
        else:
            with st.container(border=True, height=260, vertical_alignment="center", horizontal_alignment="center",
                              key="tarjeta_sin_foto"):
                st.caption("Sin fotografías con licencia libre disponibles.")


def fila_kpi(f: dict) -> None:
    k = f.get("kpi") or {}
    c = st.columns(5)
    with c[0]:
        ui.kpi("Papers", ui.numero(k.get("papers", 0)), icono=":material/description:",
               ayuda="Papers en inglés que cumplen los criterios de antigüedad y cuartil de la revista.")
    with c[1]:
        ui.kpi("Evidencia máx.", k.get("mejor_nivel", "Sin datos"), icono=":material/verified:",
               ayuda="Mayor nivel de evidencia entre los papers mostrados. Alta: revisión sistemática o "
                     "ensayo clínico. Media: estudios en humanos o animales, revisiones. Baja: in vitro, "
                     "in silico o fitoquímico.")
    with c[2]:
        ui.kpi("Compuestos", ui.numero(k.get("compuestos", 0)), icono=":material/science:",
               ayuda=f"Reportados en Wikidata / LOTUS. {k.get('compuestos_confirmados', 0)} confirmados en papers.")
    with c[3]:
        ui.kpi("Registros Perú", ui.numero(k.get("registros_peru", 0)), icono=":material/location_on:",
               ayuda="Ocurrencias georreferenciadas en GBIF dentro del Perú.")
    with c[4]:
        ui.kpi("Altitud", k.get("altitud", "Sin datos"), icono=":material/landscape:",
               ayuda="Rango altitudinal (mínimo–máximo) de los registros del Perú que informan altitud.")


def seccion_taxonomia(f: dict) -> None:
    t = f.get("taxonomia")
    aviso_fuente(f, "taxonomia", "nombres_comunes", "imagenes")
    izq, der = st.columns([1, 1], gap="large")
    with izq:
        st.markdown("#### Clasificación taxonómica")
        if not t:
            st.info("La taxonomía no está disponible en este momento.", icon=":material/info:")
        else:
            filas = [("Reino", t.get("reino")), ("Filo", t.get("filo")), ("Clase", t.get("clase")),
                     ("Orden", t.get("orden")), ("Familia", t.get("familia")),
                     ("Género", ui.cursiva(t.get("genero"))), ("Especie", ui.cursiva(t.get("especie")))]
            tabla = "| Rango | Taxón |\n|---|---|\n" + "\n".join(
                f"| {r} | {v if r in ('Género', 'Especie') else ui.md(v or '—')} |" for r, v in filas)
            st.markdown(tabla)
            st.markdown(f"**Autor:** {ui.md(t.get('autor') or 'sin dato')}")
            if t.get("estado") == "ACCEPTED":
                st.markdown("**Estado taxonómico:** nombre aceptado")
            else:
                st.markdown(f"**Estado taxonómico:** {ui.md((t.get('estado') or '').lower())} — nombre aceptado: "
                            f"{ui.cursiva(t.get('nombre_aceptado'))}")
            if t.get("basionimo"):
                st.markdown(f"**Basiónimo:** {formato.cursiva_con_autor(t['basionimo'])}")
            if f.get("terminos_alternativos"):
                terminos = [ui.cursiva(x) if len(x.split()) >= 2 and x[:1].isupper() else ui.md(x)
                            for x in f["terminos_alternativos"]]
                st.markdown("**Sinónimos y términos usados en PubMed:** " + ", ".join(terminos))
            tipo = COINCIDENCIA.get(t.get("tipo_coincidencia"), t.get("tipo_coincidencia"))
            with st.container(horizontal=True, vertical_alignment="center"):
                ui.sello(f"Verificado en GBIF (coincidencia {tipo}, confianza {t.get('confianza')} %)",
                         color="green" if t.get("tipo_coincidencia") == "EXACT" else "orange")
                st.link_button("Ver en GBIF", t["url"], icon=":material/open_in_new:")

        st.markdown("#### Nombres comunes")
        nombres = f.get("nombres_comunes") or {}
        if nombres:
            for idioma, lista in nombres.items():
                st.markdown(f"**{idioma}:** {ui.md(', '.join(lista))}")
        else:
            st.caption("GBIF no registra nombres comunes para esta especie.")

    with der:
        st.markdown("#### Galería")
        img = f.get("imagenes") or {}
        fotos = fotos_ordenadas(f)
        if not fotos:
            st.info("No hay fotografías con licencia libre en iNaturalist ni GBIF.", icon=":material/image:")
            return
        foto = fotos[0]
        st.image(foto["url"], width="stretch", link=foto.get("enlace"),
                 alt=f"Fotografía principal de {f['nombre_cientifico']}")
        st.caption(credito_foto(foto) + f" · [Ver original]({foto.get('enlace')})")
        otras = fotos[1:9]
        if otras:
            st.caption("Más fotografías (clic para abrir el original)")
            st.html('<div class="pp-miniaturas">' + "".join(miniatura(ft, f["nombre_cientifico"]) for ft in otras)
                    + "</div>")
        if img.get("url_taxon"):
            obs = f" ({ui.numero(img['observaciones'])} observaciones)" if img.get("observaciones") else ""
            st.link_button(f"Ver en iNaturalist{obs}", img["url_taxon"], icon=":material/open_in_new:")


def cerrar_registro(clave: str) -> None:
    st.session_state[f"sel_{clave}"] = st.session_state[f"lista_{clave}"] = None


def elegir_registro(clave: str) -> None:
    st.session_state[f"sel_{clave}"] = st.session_state.get(f"lista_{clave}")


TOOLTIP_REGISTRO = {
    "html": "<b>{departamento}</b><br>Provincia: {provincia}<br>Localidad: {localidad}<br>"
            "Altitud: {altitud}<br>Fecha: {fecha}<br>{presencia}",
    "style": {"backgroundColor": estilos.VERDE_OSCURO, "color": "white", "fontSize": "12px"}}
COLOR_PRESENCIA = {taxonomia.DOCUMENTADA: (46, 125, 50), taxonomia.ESTIMADA: (217, 130, 30)}
COLOR_SELECCION = [190, 30, 45, 245]


def etiqueta_punto(p: dict) -> str:
    lugar = " · ".join(x for x in (p["departamento"], p["provincia"], p["distrito"] or p["localidad"]) if x)
    return f"{lugar or 'Sin ubicación textual'} ({p['lat']:.4f}, {p['lon']:.4f})"


def leyenda_presencia(hay_estimada: bool) -> None:
    items = [(taxonomia.DOCUMENTADA, "registro con coordenadas precisas (espécimen de herbario u observación "
                                     "verificada)")]
    if hay_estimada:
        items.append((taxonomia.ESTIMADA, "coordenadas imprecisas, otro tipo de registro o departamento conocido "
                                          "solo por el texto de los registros"))
    st.html("".join(f'<div style="font-size:0.85rem;margin:2px 0"><span style="display:inline-block;width:11px;'
                    f'height:11px;border-radius:50%;background:rgb{COLOR_PRESENCIA[n]};margin-right:6px"></span>'
                    f'<b>{n}</b>: {html.escape(d)}</div>' for n, d in items))


def detalle_registro(p: dict) -> None:
    def campo(nombre: str) -> str:
        if not p[nombre]:
            return taxonomia.NO_REPORTADO
        return ui.md(p[nombre]) + (" _(estimado por coordenadas)_" if nombre in p["estimados"] else "")

    inc = f" (incertidumbre ±{ui.numero(round(p['incertidumbre_m']))} m)" if p["incertidumbre_m"] else ""
    if p["altitud_m"] is not None:
        altitud = f"{ui.numero(p['altitud_m'])} m s. n. m." + (
            f" (±{ui.numero(round(p['precision_altitud_m']))} m)" if p["precision_altitud_m"] else "")
    else:
        altitud = p["altitud"] or "No reportado en el registro"
    presencia = p["presencia"] + (f" — {p['motivo_presencia']}" if p["motivo_presencia"] else "")
    st.markdown("\n".join([
        f"- **Departamento:** {campo('departamento')}", f"- **Provincia:** {campo('provincia')}",
        f"- **Distrito:** {campo('distrito')}", f"- **Localidad:** {campo('localidad')}",
        f"- **Coordenadas:** {p['lat']:.5f}, {p['lon']:.5f}{inc}", f"- **Altitud:** {altitud}",
        f"- **Hábitat:** {ui.md(p['habitat']) if p['habitat'] else 'No reportado en el registro'}",
        f"- **Tipo de registro:** {ui.md(p['tipo_registro'])} · **{presencia}**",
        f"- **Fecha:** {p['fecha'] or taxonomia.NO_REPORTADO} · "
        f"**Institución:** {ui.md(p['institucion']) if p['institucion'] else taxonomia.NO_REPORTADO}"]))


def mapa_peru(puntos: list[dict], deps_registros: dict, nombre: str) -> None:
    # Mapa con selección: al hacer clic en un punto (o elegirlo en la lista) se centra y acerca en él
    clave = f"mapa_{nombre}"
    st.session_state.setdefault(f"lista_{clave}", None)
    sel = st.session_state.get(f"sel_{clave}")
    sel = sel if isinstance(sel, int) and 0 <= sel < len(puntos) else None
    datos = pd.DataFrame([{**{k: p[k] or taxonomia.NO_REPORTADO
                              for k in ("departamento", "provincia", "localidad", "altitud", "fecha")},
                           "lat": p["lat"], "lon": p["lon"], "idx": i, "presencia": p["presencia"],
                           "color": COLOR_SELECCION if i == sel else [*COLOR_PRESENCIA[p["presencia"]], 200]}
                          for i, p in enumerate(puntos)])
    capa = pdk.Layer(
        "ScatterplotLayer", id="registros", data=datos, get_position="[lon, lat]",
        get_fill_color="color", get_line_color=[255, 255, 255, 220], stroked=True, line_width_min_pixels=1,
        get_radius=4000, radius_min_pixels=5, radius_max_pixels=12, pickable=True)
    # Departamentos: documentados (con algún punto documentado) o solo estimados / conocidos por texto
    documentados = {p["departamento"] for p in puntos if p["presencia"] == taxonomia.DOCUMENTADA}
    estimados = (set(deps_registros) | {p["departamento"] for p in puntos}) - documentados - {""}
    geo = json.loads((config.DATA / "peru_departamentos.geojson").read_text(encoding="utf-8"))
    for ft in geo["features"]:
        dep = taxonomia.normalizar_departamento(ft["properties"]["NOMBDEP"])
        tipo = taxonomia.DOCUMENTADA if dep in documentados else taxonomia.ESTIMADA if dep in estimados else None
        ft["properties"]["color"] = [*COLOR_PRESENCIA[tipo], 40] if tipo else [0, 0, 0, 0]
    capa_dep = pdk.Layer("GeoJsonLayer", id="departamentos", data=geo, get_fill_color="properties.color",
                         get_line_color=[160, 170, 180, 120], line_width_min_pixels=1, pickable=False)
    vista = (pdk.ViewState(latitude=puntos[sel]["lat"], longitude=puntos[sel]["lon"], zoom=11) if sel is not None
             else pdk.ViewState(latitude=-9.2, longitude=-75.0, zoom=4.3))
    evento = st.pydeck_chart(
        pdk.Deck(layers=[capa_dep, capa], initial_view_state=vista, map_provider="carto",
                 map_style=pdk.map_styles.CARTO_LIGHT, tooltip=TOOLTIP_REGISTRO),
        height=520, on_select="rerun", selection_mode="single-object", key=clave,
        alt=f"Mapa del Perú con {len(puntos)} registros georreferenciados de {nombre}")
    objetos = ((evento.selection or {}).get("objects") or {}).get("registros") or []
    clic = objetos[0].get("idx") if objetos else None
    # Solo un clic nuevo cambia la selección (la lista también puede cambiarla)
    if clic != st.session_state.get(f"clic_{clave}"):
        st.session_state[f"clic_{clave}"] = clic
        if clic is not None and int(clic) != sel:
            st.session_state[f"sel_{clave}"] = st.session_state[f"lista_{clave}"] = int(clic)
            st.rerun()
    leyenda_presencia(bool(estimados) or any(p["presencia"] == taxonomia.ESTIMADA for p in puntos))
    st.selectbox("Elegir un registro de la lista (equivale a hacer clic en el mapa)", list(range(len(puntos))),
                 key=f"lista_{clave}", format_func=lambda i: etiqueta_punto(puntos[i]),
                 placeholder="Elija un registro…", on_change=elegir_registro, args=(clave,))
    if sel is not None:
        p = puntos[sel]
        with st.container(border=True, key="tarjeta_registro"):
            detalle_registro(p)
            with st.container(horizontal=True, gap="small"):
                st.link_button("Abrir en Google Maps", taxonomia.url_google_maps(p["lat"], p["lon"]),
                               icon=":material/map:")
                st.link_button("Abrir en OpenStreetMap", taxonomia.url_openstreetmap(p["lat"], p["lon"]),
                               icon=":material/public:")
                if p["clave"]:
                    st.link_button("Ver registro en GBIF", f"https://www.gbif.org/occurrence/{p['clave']}",
                                   icon=":material/open_in_new:")
                st.button("Quitar selección", icon=":material/close:", type="tertiary",
                          on_click=cerrar_registro, args=(clave,))


def seccion_habitat(f: dict) -> None:
    h = f.get("habitat") or {}
    ia = f.get("ia") or {}
    cat = f.get("catalogo") or {}
    aviso_fuente(f, "habitat")
    if ia.get("habitat"):
        st.markdown(texto_ia(ia["habitat"]))
        st.caption(config.ETIQUETA_IA)
    if not h:
        st.info("No hay datos de registros georreferenciados para esta especie.", icon=":material/info:")
        return

    alt = h.get("altitud")
    c = st.columns(4)
    with c[0]:
        ui.kpi("Registros Perú", ui.numero(h.get("total_peru", 0)), icono=":material/location_on:")
    with c[1]:
        ui.kpi("Registros mundo", ui.numero(h.get("total_mundo", 0)), icono=":material/public:")
    with c[2]:
        ui.kpi("Altitud mediana", f"{ui.numero(alt['mediana'])} m" if alt else "Sin datos",
               icono=":material/landscape:",
               ayuda=(f"Rango {ui.numero(alt['min'])}–{ui.numero(alt['max'])} m, "
                      f"{alt['n']} registros con altitud.") if alt else None)
    with c[3]:
        ui.kpi("Origen", cat.get("origen") or "Sin dato", icono=":material/eco:",
               ayuda="Nativa o introducida en el Perú, según el catálogo.")

    puntos = [taxonomia.normalizar_punto(p) for p in h.get("puntos") or []]
    deps = h.get("departamentos") or {}
    izq, der = st.columns([3, 2], gap="large")
    with izq:
        st.markdown("#### Registros georreferenciados en el Perú")
        if not puntos:
            st.caption("Ningún registro del Perú tiene coordenadas.")
        else:
            mapa_peru(puntos, deps, f["nombre_cientifico"])
            n_doc = sum(p["presencia"] == taxonomia.DOCUMENTADA for p in puntos)
            solo_texto = set(deps) - {p["departamento"] for p in puntos}
            st.caption(f"Se muestran {len(puntos)} de {ui.numero(h.get('total_peru', 0))} registros (GBIF): "
                       f"{n_doc} con presencia documentada y {len(puntos) - n_doc} estimada. "
                       "No se usa ningún modelo de distribución: "
                       + ("solo hay presencia documentada." if n_doc == len(puntos) and not solo_texto
                          else "lo estimado proviene de los propios registros."))
        habitats = pd.Series([p["habitat"] for p in puntos if p["habitat"]], dtype=str).value_counts().head(5)
        st.markdown("#### Hábitat y condiciones según los registros")
        if habitats.empty:
            st.caption("Hábitat, clima y condiciones ambientales: No reportado en el registro.")
        else:
            st.markdown("\n".join(f"- {ui.md(t)} ({n} registro{'s' if n > 1 else ''})" for t, n in habitats.items()))
            st.caption("Texto de hábitat tal como figura en los registros de GBIF. El clima no se reporta.")
    with der:
        st.markdown("#### Registros por departamento")
        if deps:
            df = (pd.DataFrame(list(deps.items()), columns=["Departamento", "Registros"])
                  .sort_values("Registros"))
            st.echarts_chart(
                {
                    "dataset": {"source": df},
                    "tooltip": {"trigger": "axis"},
                    "grid": {"left": 8, "right": 24, "top": 8, "bottom": 8, "containLabel": True},
                    "xAxis": {"type": "value"},
                    "yAxis": {"type": "category"},
                    "series": [{"type": "bar", "encode": {"x": "Registros", "y": "Departamento"},
                                "label": {"show": True, "position": "right"}}],
                },
                height=60 + 24 * len(df),
                alt=f"Registros por departamento; el mayor es {df.iloc[-1]['Departamento']} "
                    f"con {df.iloc[-1]['Registros']}",
            )
        else:
            st.caption("Los registros no indican departamento.")

    paises = pd.DataFrame(h.get("paises") or [])
    if not paises.empty:
        st.markdown("#### Países con más registros")
        paises["País"] = paises["pais"].map(lambda c: PAISES.get(c, c))
        st.dataframe(paises[["País", "registros"]], hide_index=True, width=520,
                     alt=f"Países con más registros de {f['nombre_cientifico']}; el primero es "
                         f"{paises.iloc[0]['País']} con {paises.iloc[0]['registros']}",
                     column_config={"registros": st.column_config.ProgressColumn(
                         "Registros", format="%d", min_value=0, max_value=int(paises["registros"].max()),
                         color=estilos.VERDE)})
    if h.get("url"):
        st.link_button("Ver registros del Perú en GBIF", h["url"], icon=":material/open_in_new:")


def mapa_departamentos(valores: dict[str, float], etiqueta: str) -> None:
    # Departamentos coloreados según el valor (% del compuesto); gris = sin datos
    geo = json.loads((config.DATA / "peru_departamentos.geojson").read_text(encoding="utf-8"))
    vmax = max(valores.values()) or 1
    for ft in geo["features"]:
        nombre = taxonomia.normalizar_departamento(ft["properties"]["NOMBDEP"])
        v = valores.get(nombre)
        t = (v / vmax) if v is not None else None
        ft["properties"].update({
            "nombre": nombre, "valor": f"{v} {etiqueta}" if v is not None else "Sin datos",
            "color": [int(214 - 168 * t), int(240 - 115 * t), int(196 - 146 * t), 220] if t is not None
            else [225, 229, 233, 150]})
    capa = pdk.Layer("GeoJsonLayer", data=geo, get_fill_color="properties.color", get_line_color=[255, 255, 255],
                     line_width_min_pixels=1, pickable=True)
    st.pydeck_chart(pdk.Deck(layers=[capa], initial_view_state=pdk.ViewState(latitude=-9.2, longitude=-75.0, zoom=4),
                             map_provider="carto", map_style=pdk.map_styles.CARTO_LIGHT,
                             tooltip={"text": "{nombre}: {valor}"}),
                    height=420, alt="Mapa del Perú con los departamentos coloreados según el contenido del compuesto")


def referencia_muestra(m: dict) -> str:
    return f"PMID {m['pmid']} · {m['revista']} {m['anio'] or ''} · {m['cuartil'] or 'Sin cuartil'}".strip()


# Columnas de referencia: número y enlace directo (DOI o PubMed)
CONFIG_REF = {"N.º": st.column_config.TextColumn(width="small", help="Número de la referencia (lista al final)"),
              "Enlace": st.column_config.LinkColumn(
                  display_text=r"(?:doi\.org/|pubmed\.ncbi\.nlm\.nih\.gov/)([^?#]+?)/?$",
                  help="DOI o PMID del artículo")}


def tabla_comp(filas: list[dict], columnas: dict[str, str], alt: str) -> None:
    # columnas: clave de la fila → encabezado; siempre se agregan el número y el enlace de la referencia
    df = pd.DataFrame([{**{t: x.get(k) for k, t in columnas.items()}, "N.º": x.get("ref"),
                        "Enlace": x.get("enlace")} for x in filas])
    st.dataframe(df, hide_index=True, alt=alt, column_config=CONFIG_REF)


def grafico_departamentos(entradas: list[dict], titulo: str, unidad: str) -> None:
    df = pd.DataFrame([{"Departamento": e["departamento"], "Valor": e["valor"], "Ref.": e["ref"]} for e in entradas])
    df = df.groupby("Departamento", as_index=False).agg({"Valor": "max", "Ref.": lambda r: " ".join(sorted(set(r)))})
    graf = alt.Chart(df).mark_bar(color=estilos.VERDE).encode(
        x=alt.X("Valor:Q", title=f"{titulo} ({unidad})"), y=alt.Y("Departamento:N", sort="-x", title=None),
        tooltip=["Departamento", "Valor", "Ref."])
    st.altair_chart(graf, width="stretch")


def composicion_por_origen(f: dict) -> None:
    co = f.get("composicion_origen") or {}
    principio = f.get("principio") or {}
    en = principio.get("nombre_ingles") or ""
    st.markdown("#### Composición según el lugar de origen")
    ui.criterios_busqueda(co.get("criterios") or f.get("criterios"), "Criterios de búsqueda (papers analizados)",
                          clave="criterios_composicion")
    if not co.get("muestras"):
        st.info("No se encontraron estudios que reporten la composición por región de origen.",
                icon=":material/info:")
        return
    an = composicion.analizar(co["muestras"], en or None)
    muestras = an["muestras"]
    st.caption(f"{config.ETIQUETA_IA}. Cada dato incluye la frase textual del paper y fue verificado "
               f"contra el resumen o el texto completo ({len(muestras)} muestras en "
               f"{co.get('papers_revisados', '—')} papers revisados). «{composicion.NO_REPORTADO}» = el artículo "
               "no lo informa.")
    t_pr, t_dep, t_cal, t_ext, t_ins = st.tabs(["Principios mayoritarios", "Por departamento", "Calidad",
                                                "Tipo de muestra y extracción", "Instrumentación"])
    with t_pr:
        st.markdown("##### Principios activos mayoritarios")
        st.warning(composicion.NOTA_CONCENTRACION, icon=":material/science:")
        for g in an["principios"]:
            st.caption(f"Grupo comparable: {ui.md(g['etiqueta'])}" + (" · ★ = compuesto mayoritario del grupo"
                                                                      if g["comparable"] else ""))
            filas = [{**x, "compuesto": ("★ " if x["mayoritario"] else "") + x["compuesto"]} for x in g["filas"]]
            tabla_comp(filas, {"compuesto": "Compuesto", "familia": "Familia química", "concentracion": "Concentración",
                               "unidad": "Unidad", "parte": "Parte de la planta", "tipo_muestra": "Tipo de muestra",
                               "origen_dato": "Origen del dato"},
                       f"Compuestos mayoritarios del grupo {g['etiqueta']}")
        st.caption("Solo se ordenan por abundancia valores con la misma unidad y el mismo tipo de muestra.")

    with t_dep:
        dep = an["departamentos"]
        nombre_c = formato.nombre_compuesto(principio.get("nombre") or dep["compuesto"], dep["compuesto"]) \
            if dep["compuesto"] else ""
        st.markdown("##### Comparación por departamento del Perú")
        if dep["filas"]:
            tabla_comp(dep["filas"], {"departamento": "Departamento", "localidad": "Localidad",
                                      "compuesto": "Compuesto mayoritario", "concentracion": "Concentración",
                                      "tipo_muestra": "Tipo de muestra", "tecnica": "Técnica de análisis"},
                       "Muestras del Perú por departamento")
        else:
            st.caption("Ningún estudio indica que la muestra se colectó en el Perú.")
        if dep["destacado"]:
            d = dep["destacado"]
            st.success(f"Mayor concentración documentada de {ui.md(nombre_c)}: **{ui.md(d['departamento'])}** "
                       f"({d['valor']:g} {ui.md(d['unidad'])}; {ui.md(d['tipo_muestra'])}, método {d['metodo']}) "
                       f"{d['ref']} — comparación entre {d['n_departamentos']} departamentos.",
                       icon=":material/trophy:")
        else:
            st.info(dep["mensaje"], icon=":material/info:")
        c1, c2 = st.columns(2, gap="large")
        with c1:
            if dep["grafico"]:
                st.caption(f"{ui.md(nombre_c)} por departamento (solo resultados comparables)")
                grafico_departamentos(dep["grafico"], nombre_c, dep["grafico"][0]["unidad"])
        with c2:
            if dep["mapa"]:
                st.caption(f"Mapa de departamentos con datos ({ui.md(dep['etiqueta_mapa'])})")
                mapa_departamentos(dep["mapa"], dep["etiqueta_mapa"])
        st.markdown("##### Terpenos y terpenoides por departamento")
        if dep["destacado_terpenos"]:
            d = dep["destacado_terpenos"]
            st.success(f"Mayor contenido total de terpenos y terpenoides: **{ui.md(d['departamento'])}** "
                       f"({d['valor']:g} %; {ui.md(d['tipo_muestra'])}, método {d['metodo']}) {d['ref']}.",
                       icon=":material/trophy:")
        else:
            st.caption(dep["mensaje_terpenos"])
        if dep["terpenos"]:
            tabla_comp(dep["terpenos"], {"departamento": "Departamento", "valor": "Terpenos (% suma)",
                                         "tipo_muestra": "Tipo de muestra", "metodo": "Método"},
                       "Suma de terpenos y terpenoides por departamento")
        if dep["factores"]:
            st.markdown("##### Factores ambientales o de cultivo declarados por los autores")
            for x in dep["factores"]:
                st.caption(f"{ui.md(x['departamento'])}: «{ui.md(x['frase'])}» {x['ref']} ({x['origen_dato']})")
        if dep["otros_paises"]:
            st.caption("Muestras de otros países: " + "; ".join(
                f"{composicion.origen_texto(m)} [{an['referencias'][m['pmid']]['n']}]"
                for m in dep["otros_paises"] if m.get("pmid") in an["referencias"]))

    with t_cal:
        st.markdown("##### Calidad según principios activos y criterios declarados")
        st.caption("Cada dimensión se evalúa por separado. La calidad nunca se deduce solo de la concentración.")
        for d in an["calidad"]:
            st.markdown(f"**{d['titulo']}** — criterio: {ui.md(d['criterio'])}")
            if not d["filas"]:
                st.caption(d["mensaje"])
                continue
            if d["conclusion"]:
                st.success(ui.md(d["conclusion"]), icon=":material/check_circle:")
            tabla_comp(d["filas"], {"origen": "Muestra (origen)", "criterio": "Criterio", "resultado": "Resultado",
                                    "frase": "Frase del artículo"}, d["titulo"])

    with t_ext:
        ext = an["extraccion"]
        st.markdown("##### Tipo de muestra y técnicas de extracción")
        tabla_comp(ext["filas"], {"tipo_muestra": "Tipo de muestra", "tecnica": "Técnica", "equipo": "Equipo",
                                  "solvente": "Solvente (concentración)", "temperatura": "Temperatura",
                                  "tiempo": "Tiempo", "rendimiento": "Rendimiento", "parte": "Parte de la planta",
                                  "principios": "Principios obtenidos", "origen_dato": "Origen del dato"},
                   "Técnicas de extracción por muestra")
        st.caption("No se comparan porcentajes medidos sobre bases distintas (aceite, extracto, peso seco).")
        if ext["comparaciones"]:
            st.markdown("**Comparaciones entre técnicas hechas por los autores**")
            for x in ext["comparaciones"]:
                st.caption(f"{ui.md(x['conclusion'])}: «{ui.md(x['frase'])}» {x['ref']}")
        else:
            st.caption("Ningún artículo comparó técnicas de extracción: no se califica ninguna como la mejor.")

    with t_ins:
        st.markdown("##### Instrumentación analítica")
        tabla_comp(an["instrumentacion"], {"compuesto": "Compuesto mayoritario", "extraccion": "Técnica de extracción",
                                           "tipo_muestra": "Tipo de muestra",
                                           "identificacion": "Técnica de identificación",
                                           "cuantificacion": "Técnica de cuantificación", "instrumento": "Instrumento",
                                           "marca_modelo": "Marca / modelo", "resultado": "Resultado",
                                           "origen_dato": "Origen del dato"},
                   "Técnicas de identificación y cuantificación por muestra")

    with st.expander("Calidad según principios activos: frases textuales de respaldo y referencias"):
        for m in muestras:
            r = an["referencias"].get(m.get("pmid") or m.get("doi"), {})
            st.markdown(f"**[{r.get('n', '')}] {ui.md(composicion.origen_texto(m))}** — {ui.md(referencia_muestra(m))}")
            for c in m["compuestos"]:
                st.caption(f"«{ui.md(c['frase'])}» ({c.get('origen_dato')})")
            for campo in ("frase_lugar", "frase_muestra", "frase_metodo", "frase_rendimiento", "frase_equipo"):
                if m.get(campo):
                    st.caption(f"«{ui.md(m[campo])}»")
        st.markdown("**Referencias de la composición**")
        for r in an["referencias"].values():
            st.markdown(f"[{r['n']}] [{ui.md(r['texto'])}]({r['url']})")


def seccion_composicion(f: dict) -> None:
    ia = f.get("ia") or {}
    compuestos = f.get("compuestos") or []
    aviso_fuente(f, "compuestos", "verificacion")
    composicion_por_origen(f)

    grupos = ia.get("grupos_quimicos") or []
    if grupos:
        st.markdown("#### Grupos químicos principales")
        st.caption("Cada grupo indica su fuente (PMID o LOTUS/Wikidata).")
        columnas = st.columns(min(len(grupos), 3))
        for i, g in enumerate(grupos):
            with columnas[i % len(columnas)].container(border=True, height="stretch", key=f"tarjeta_grupo_{i}"):
                st.markdown(f"**{ui.md(g.get('grupo'))}**")
                if g.get("compuestos"):
                    st.markdown(ui.md(", ".join(formato.lista_compuestos(g["compuestos"]))))
                if g.get("comentario"):
                    st.caption(texto_ia(g["comentario"]))
                fuente = str(g.get("fuente") or "")
                pmids = re.findall(r"\d{6,9}", fuente)
                st.markdown(f"Fuente: {ui.enlaces_pmids(pmids)}" if pmids else f"Fuente: {ui.md(fuente)}")

    if not compuestos:
        st.info("Wikidata / LOTUS no reporta compuestos para esta especie.", icon=":material/info:")
        return

    st.markdown("#### Verificación cruzada de compuestos")
    conteo = {m: sum(1 for c in compuestos if c.get("verificacion") == m)
              for m in (quimica.CONFIRMADO, quimica.SOLO_LOTUS, quimica.POSIBLE_ERROR)}
    with st.container(horizontal=True, gap="small"):
        for marca, n in conteo.items():
            st.badge(f"{marca}: {n}", color=ui.COLOR_VERIFICACION[marca], icon=ui.ICONO_VERIFICACION[marca])
    st.caption("«Confirmado en papers»: el nombre o un sinónimo del compuesto aparece en el título o "
               "abstract de algún paper de PubMed de esta planta. «Solo LOTUS»: reportado en la base de "
               "datos, pero sin mención en los papers.")
    for c in compuestos:
        if c.get("verificacion") == quimica.POSIBLE_ERROR:
            nombre = formato.nombre_compuesto(c["nombre"], c.get("nombre_en"))
            st.caption(f":orange[:material/warning: Posible error de la base de datos: **{ui.md(nombre)}** — "
                       f"{ui.md(c.get('motivo_alerta', ''))}. No se usa como principio activo.]")

    df = pd.DataFrame(compuestos)
    tabla = (df.pivot_table(index="familia", columns="verificacion", values="nombre", aggfunc="count", fill_value=0)
             .reindex(columns=list(conteo), fill_value=0))
    tabla["total"] = tabla.sum(axis=1)
    tabla = tabla.sort_values("total").drop(columns="total").reset_index()
    st.markdown("#### Compuestos por familia química")
    st.echarts_chart(
        {
            "dataset": {"source": tabla},
            "legend": {"bottom": 0},
            "tooltip": {"trigger": "axis"},
            "grid": {"left": 8, "right": 16, "top": 8, "bottom": 40, "containLabel": True},
            "xAxis": {"type": "value"},
            "yAxis": {"type": "category"},
            "series": [{"type": "bar", "stack": "total", "name": m,
                        "encode": {"x": m, "y": "familia"}, "itemStyle": {"color": ui.HEX_VERIFICACION[m]}}
                       for m in conteo],
        },
        height=90 + 26 * len(tabla),
        alt="Número de compuestos por familia química, separados por estado de verificación",
    )

    with st.expander(f"Tabla de compuestos reportados en Wikidata / LOTUS ({len(compuestos)})"):
        filtro = st.pills("Filtrar por verificación", list(conteo), selection_mode="multi",
                          default=list(conteo), key=f"filtro_verificacion_{f['nombre_cientifico']}")
        nombres_en = df["nombre_en"] if "nombre_en" in df else df["nombre"]
        tabla_c = pd.DataFrame({
            "Compuesto": [formato.nombre_compuesto(n, e) for n, e in zip(df["nombre"], nombres_en)],
            "Fórmula": df["formula"].map(ui.formula),
            "Familia química": df["familia"],
            "Verificación": df["verificacion"].map(lambda v: [v]),
            "Papers que lo mencionan": df["pmids_confirmacion"].map(len),
            "Observación": df.get("motivo_alerta", pd.Series([""] * len(df))).fillna(""),
            "Nombre en inglés": nombres_en,
            "PubChem": df["pubchem"],
            "Wikidata": df["wikidata"],
        })
        tabla_c = tabla_c[df["verificacion"].isin(filtro or [])]
        tabla_c = tabla_c.sort_values(["Familia química", "Papers que lo mencionan"], ascending=[True, False])
        st.dataframe(
            tabla_c, hide_index=True,
            alt=f"Tabla de {len(tabla_c)} compuestos con fórmula, familia química y estado de verificación",
            column_config={
                "Verificación": st.column_config.MultiselectColumn(
                    options=list(conteo), color=[ui.HEX_VERIFICACION[m] for m in conteo], width="medium"),
                "Nombre en inglés": st.column_config.TextColumn(help="Nombre usado en PubChem y PubMed"),
                "PubChem": st.column_config.LinkColumn(display_text=r"compound/(\d+)", help="CID de PubChem"),
                "Wikidata": st.column_config.LinkColumn(display_text=r"(Q\d+)"),
            },
        )


# 4. Estructura del principio activo
def visor_3d(sdf: str, alto: int = 330) -> str:
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<script src="https://3Dmol.org/build/3Dmol-min.js"></script>
<style>html,body{{margin:0;height:100%;font-family:'IBM Plex Sans',sans-serif;background:transparent}}
#visor{{width:100%;height:{alto}px;position:relative}}
#nota{{font-size:12px;color:#56636F;padding:4px 2px}}</style></head>
<body><div id="visor" role="img" aria-label="Modelo 3D interactivo de la molécula"></div>
<div id="nota">Arrastra para rotar · rueda para acercar</div>
<script>
const sdf = {json.dumps(sdf)};
const visor = $3Dmol.createViewer(document.getElementById("visor"), {{backgroundColor: "white"}});
visor.addModel(sdf, "sdf");
visor.setStyle({{}}, {{stick: {{radius: 0.14}}, sphere: {{scale: 0.24}}}});
visor.zoomTo(); visor.render();
</script></body></html>"""


@st.cache_data(ttl="7d", show_spinner=False)
def imagen_2d(cid: int) -> bytes | None:
    try:
        return quimica.imagen_2d_sin_fondo(cid, 400)
    except http.ErrorFuente:
        return None


def seccion_estructura(f: dict) -> None:
    p = f.get("principio") or {}
    pc = p.get("pubchem") or {}
    aviso_fuente(f, "principio", "pubchem")
    ui.criterios_busqueda(f.get("criterios"), clave="criterios_estructura")
    if not p.get("nombre"):
        st.info(p.get("aviso") or "No se pudo determinar un principio activo prioritario confirmado en "
                "papers de esta planta.", icon=":material/info:")
        return

    nombre = formato.nombre_compuesto(p["nombre"], p.get("nombre_ingles"))
    en = f" ({ui.md(p['nombre_ingles'])})" if p.get("nombre_ingles") and \
        p["nombre_ingles"].lower() != nombre.lower() else ""
    st.markdown(f"#### Principio activo prioritario: {ui.md(nombre)}{en}")
    with st.container(horizontal=True, gap="small"):
        if p.get("en_lotus"):
            ui.sello("Reportado en esta planta (LOTUS)", icono=":material/verified:", color="green")
        else:
            ui.sello("No confirmado en LOTUS", icono=":material/help:", color="gray")
        if p.get("verificacion"):
            ui.marca_compuesto(p["verificacion"])
        if p.get("pmids"):
            ui.sello(f"Mencionado en {ui.plural(len(p['pmids']), 'paper')} de la planta", icono=":material/description:",
                     color="primary")
        if p.get("cid"):
            ui.sello(f"PubChem CID {p['cid']}", icono=":material/biotech:", color="blue")
    if not pc:
        st.info("PubChem no devolvió propiedades para este compuesto.", icon=":material/info:")
    else:
        c2d, c3d, ctab = st.columns([1, 1.15, 1], gap="medium")
        with c2d.container(border=True, height=400, key="tarjeta_2d"):
            st.caption("Estructura 2D (PubChem)")
            datos = imagen_2d(p["cid"])
            if datos:
                st.image(datos, width="stretch",
                         alt=f"Estructura química 2D de {nombre}, fórmula {pc.get('formula', '')}")
            else:
                st.caption("Imagen no disponible en este momento.")
        with c3d.container(border=True, height=400, key="tarjeta_3d"):
            st.caption("Modelo 3D interactivo (3Dmol.js)")
            if p.get("sdf_3d"):
                st.iframe(visor_3d(p["sdf_3d"], alto=300), height=330, alt=f"Visor 3D interactivo de la molécula de {nombre}")
            else:
                st.info("PubChem no tiene conformador 3D para este compuesto.", icon=":material/view_in_ar:")
        with ctab.container(border=True, height=400, key="tarjeta_propiedades_fq"):
            st.caption("Propiedades fisicoquímicas")
            filas = [
                ("Fórmula", ui.formula(pc.get("formula"))),
                ("Peso molecular", f"{pc.get('peso_molecular')} g/mol"),
                ("Masa exacta", f"{pc.get('masa_exacta')} Da"),
                ("XLogP", pc.get("xlogp", "sin dato")),
                ("TPSA", f"{pc.get('tpsa')} Å²" if pc.get("tpsa") is not None else "sin dato"),
                ("Donadores de H", pc.get("donadores_h")),
                ("Aceptores de H", pc.get("aceptores_h")),
                ("Enlaces rotables", pc.get("enlaces_rotables")),
            ]
            st.table(pd.DataFrame([(a, str(b)) for a, b in filas], columns=["Propiedad", "Valor"]),
                     hide_index=True, border="horizontal", alt=f"Propiedades fisicoquímicas de {nombre}")

    if p.get("motivo"):
        st.markdown(f"**Por qué es prioritario:** {texto_ia(p['motivo'])}")
    if p.get("pmids"):
        st.markdown(f"**Papers que lo mencionan:** {ui.enlaces_pmids(p['pmids'][:8])}")
    if p.get("aviso"):
        st.caption(ui.md(p["aviso"]))
    if not pc:
        return
    izq, der = st.columns([2, 3], gap="large")
    with izq:
        lip = pc.get("lipinski") or {}
        if lip:
            st.markdown("**Regla de Lipinski (biodisponibilidad oral)**")
            if lip.get("cumple"):
                st.badge(f"Cumple ({ui.plural(lip.get('violaciones', 0), 'violación', 'violaciones')})", color="green",
                         icon=":material/check_circle:")
            else:
                st.badge(f"No cumple ({ui.plural(lip.get('violaciones', 0), 'violación', 'violaciones')})", color="red",
                         icon=":material/cancel:")
            st.table(pd.DataFrame([(d["regla"], str(d["valor"]), "Sí" if d["cumple"] else "No")
                                   for d in lip.get("detalle", [])],
                                  columns=["Regla", "Valor", "Cumple"]), hide_index=True,
                     alt="Detalle de la regla de Lipinski")
            st.caption("Se admite como máximo una violación.")
    with der:
        if pc.get("iupac"):
            st.markdown("**Nombre IUPAC**")
            st.code(pc["iupac"], language=None, wrap_lines=True)
        if pc.get("smiles"):
            st.markdown("**SMILES**")
            st.code(pc["smiles"], language=None, wrap_lines=True)
        st.link_button("Ver compuesto en PubChem",
                       pc.get("url") or f"https://pubchem.ncbi.nlm.nih.gov/compound/{p['cid']}",
                       icon=":material/open_in_new:")


def seccion_propiedades(f: dict) -> None:
    ia = f.get("ia") or {}
    cat = f.get("catalogo") or {}
    por_pmid = articulos_por_pmid(f)
    aviso_fuente(f, "ia")

    if ia.get("evaluacion_evidencia"):
        with st.container(border=True, key="tarjeta_evaluacion"):
            st.caption(config.ETIQUETA_IA)
            st.markdown(texto_ia(ia["evaluacion_evidencia"]))
    ui.criterios_busqueda(f.get("criterios_propiedades") or f.get("criterios"), clave="criterios_propiedades")
    if f.get("sin_evidencia"):
        st.info(composicion.SIN_EVIDENCIA + ".", icon=":material/search_off:")

    descartadas = f.get("ia_descartadas") or []
    if descartadas:
        st.warning(f"La IA propuso {len(descartadas)} afirmaciones sin respaldo y fueron descartadas.",
                   icon=":material/gpp_bad:")
        with st.expander("Ver afirmaciones descartadas"):
            for d in descartadas:
                st.markdown(f"- **{ui.md(d.get('texto'))}** ({ui.md(d.get('seccion'))}): {ui.md(d.get('motivo'))}")

    propiedades = propiedades_ficha(f)
    if propiedades:
        st.markdown("#### Propiedades respaldadas por papers")
        st.caption("Solo papers de revistas Q1-Q2; cada referencia estudia la actividad en esta especie y trae "
                   "una cita textual verificada en su abstract.")
        columnas = st.columns(2)
        for i, pr in enumerate(propiedades):
            with columnas[i % 2].container(border=True, key=f"tarjeta_propiedad_{i}"):
                st.markdown(f"**{ui.md(pr.get('propiedad'))}**")
                with st.container(horizontal=True, gap="small"):
                    st.badge(pr["nivel"], color="blue", icon=":material/science:")
                    st.badge(pr["evidencia"], color="green" if pr["evidencia"] == evidencia.CLINICA else "orange",
                             icon=":material/verified:")
                    st.badge(f"Respaldado por {ui.plural(len(pr['referencias']), 'paper')}", color="primary",
                             icon=":material/description:")
                if pr["aviso"]:
                    st.caption(f":orange[:material/warning: **{pr['aviso']}**]")
                for etiqueta, campo in ETIQUETAS_PROPIEDAD:
                    st.markdown(f"**{etiqueta}:** {texto_ia(pr[campo])}")
                st.markdown("**Referencias**")
                for n, r in enumerate(pr["referencias"], 1):
                    if r.get("fragmento"):
                        st.markdown(f"> «{ui.md(r['fragmento'])}»")
                        if r.get("fragmento_es"):
                            st.caption(f"Traducción: {texto_ia(r['fragmento_es'])}")
                    ref = por_pmid.get(r["pmid"])
                    if ref:
                        st.caption(f"[{n}] {ui.md(pubmed.cita_vancouver(ref))} "
                                   f"**{ref.get('cuartil') or 'Sin cuartil'}** · {', '.join(ref.get('bases') or [])} · "
                                   f"[PMID {r['pmid']}]({ref.get('url_pubmed')}) · {r.get('nivel')}")
                    else:
                        st.caption(f"[{n}] Respaldo: {ui.enlaces_pmids([r['pmid']])} · {r.get('nivel')}")

    st.markdown("#### Uso tradicional")
    if cat.get("uso_tradicional"):
        st.markdown(ui.md(cat["uso_tradicional"]))
        st.caption(f"Cita del libro: {ui.md(catalogo.cita_libro(cat))}")
    else:
        st.caption("Planta fuera del catálogo.")

    precauciones = ia.get("precauciones") or []
    st.markdown("#### Precauciones")
    if precauciones:
        for pr in precauciones:
            fuente = f" ({ui.enlaces_pmids(pr['pmids'])})" if pr.get("pmids") else ""
            st.markdown(f"- {texto_ia(pr.get('texto'))}{fuente}")
    else:
        st.caption("Los papers analizados no reportan precauciones específicas.")
    st.info(ui.AVISO_MEDICO, icon=":material/health_and_safety:")


def grafico_por_anio(f: dict) -> None:
    por_anio = {int(k): v for k, v in (f.get("papers_por_anio") or {}).items()}
    if not por_anio:
        return
    anios = (f.get("parametros") or {}).get("anios_recientes", config.ANIOS_DEFECTO)
    limite = dt.date.today().year - anios + 1
    rango = range(min(por_anio), max(max(por_anio), dt.date.today().year) + 1)
    df = pd.DataFrame({"Año": [str(a) for a in rango]})
    df[f"Últimos {anios} años"] = [por_anio.get(a, 0) if a >= limite else 0 for a in rango]
    df["Anteriores"] = [por_anio.get(a, 0) if a < limite else 0 for a in rango]
    recientes = int(df[f"Últimos {anios} años"].sum())
    st.markdown("#### Publicaciones por año")
    st.echarts_chart(
        {
            "dataset": {"source": df},
            "legend": {"bottom": 0},
            "tooltip": {"trigger": "axis"},
            "grid": {"left": 8, "right": 16, "top": 16, "bottom": 40, "containLabel": True},
            "xAxis": {"type": "category"},
            "yAxis": {"type": "value", "minInterval": 1},
            "series": [
                {"type": "bar", "stack": "a", "name": f"Últimos {anios} años",
                 "encode": {"x": "Año", "y": f"Últimos {anios} años"}, "itemStyle": {"color": estilos.VERDE}},
                {"type": "bar", "stack": "a", "name": "Anteriores",
                 "encode": {"x": "Año", "y": "Anteriores"}, "itemStyle": {"color": "#BFD8B4"}},
            ],
        },
        height=280,
        alt=f"Publicaciones por año en PubMed: {recientes} de {f.get('corpus_total', 0)} "
            f"son de los últimos {anios} años",
    )
    st.caption(f"Corpus analizado: {f.get('corpus_total', 0)} papers en inglés que cumplen los criterios.")


def seccion_evidencia(f: dict) -> None:
    papers = f.get("papers") or {}
    articulos = papers.get("articulos") or []
    resumenes = f.get("resumenes_es") or {}
    extra = f.get("enlaces_extra") or {}
    aviso_fuente(f, "papers", "corpus")

    anios = (f.get("parametros") or {}).get("anios_recientes", config.ANIOS_DEFECTO)
    recientes = f.get("papers_recientes")
    if recientes is None:  # fichas antiguas en caché: se cuenta en el corpus descargado
        limite = dt.date.today().year - anios + 1
        recientes = sum(n for a, n in (f.get("papers_por_anio") or {}).items() if int(a) >= limite)
    ui.criterios_busqueda(f.get("criterios"))
    c = st.columns(3)
    with c[0]:
        ui.kpi("Papers que cumplen los criterios", ui.numero(recientes), icono=":material/update:",
               ayuda=f"Publicados desde {dt.date.today().year - anios}, en revistas "
                     f"{'-'.join([(f.get('criterios') or {}).get('cuartiles', ['Q1', 'Q3'])[0], (f.get('criterios') or {}).get('cuartiles', ['Q1', 'Q3'])[-1]])}.")
    with c[1]:
        ui.kpi("Papers mostrados", len(articulos), icono=":material/article:",
               ayuda="Los más pertinentes, priorizando la investigación reciente.")
    with c[2]:
        con_alta = sum(1 for a in articulos if a.get("nivel_evidencia") == "Alta")
        ui.kpi("Con evidencia alta", con_alta, icono=":material/verified:",
               ayuda="Revisiones sistemáticas, metaanálisis o ensayos clínicos.")

    grafico_por_anio(f)
    if not articulos:
        st.caption("Sin papers para mostrar.")
    else:
        st.markdown("#### Papers seleccionados")
        anios = [a["anio"] for a in articulos if a.get("anio")]
        with st.container(border=True, key="tarjeta_filtros_papers"):
            fc = st.columns([2, 2, 2, 2])
            if anios and min(anios) < max(anios):
                rango = fc[0].slider("Años", min(anios), max(anios), (min(anios), max(anios)), key=f"filtro_anios_{f['nombre_cientifico']}")
            else:
                rango = (min(anios or [0]), max(anios or [9999]))
                fc[0].caption(f"Año: {anios[0] if anios else 'sin dato'}")
            idiomas = sorted({a.get("idioma") or "Sin dato" for a in articulos})
            sel_idioma = fc[1].multiselect("Idioma", idiomas, default=idiomas, key=f"filtro_idioma_{f['nombre_cientifico']}")
            tipos = sorted({a.get("tipo_estudio") for a in articulos})
            sel_tipo = fc[2].multiselect("Tipo de estudio", tipos, default=tipos, key=f"filtro_tipo_{f['nombre_cientifico']}")
            niveles = [n for n in ("Alta", "Media", "Baja") if any(a.get("nivel_evidencia") == n for a in articulos)]
            sel_nivel = fc[3].pills("Nivel de evidencia", niveles, selection_mode="multi", default=niveles,
                                    key=f"filtro_nivel_{f['nombre_cientifico']}")
        visibles = [a for a in articulos
                    if (not a.get("anio") or rango[0] <= a["anio"] <= rango[1])
                    and (a.get("idioma") or "Sin dato") in sel_idioma
                    and a.get("tipo_estudio") in sel_tipo
                    and a.get("nivel_evidencia") in (sel_nivel or [])]

        tabla = pd.DataFrame([{
            "Año": a.get("anio"),
            "Título": a.get("titulo"),
            "Revista": a.get("revista_abrev") or a.get("revista"),
            "Cuartil": a.get("cuartil"),
            "Bases": ", ".join(a.get("bases") or []),
            "Tipo de estudio": a.get("tipo_estudio"),
            "Nivel": [a.get("nivel_evidencia")],
            "Idioma": a.get("idioma"),
            "PubMed": a.get("url_pubmed"),
            "DOI": a.get("url_doi"),
        } for a in visibles])
        if tabla.empty:
            st.caption("Ningún paper coincide con los filtros.")
        else:
            st.dataframe(
                tabla, hide_index=True,
                alt=f"Tabla de {len(tabla)} papers con año, título, revista, tipo de estudio y nivel de evidencia",
                column_config={
                    "Año": st.column_config.NumberColumn(format="%d", width="small"),
                    "Título": st.column_config.TextColumn(width="large"),
                    "Nivel": st.column_config.MultiselectColumn(
                        options=["Alta", "Media", "Baja"], color=[ui.HEX_NIVEL[n] for n in ("Alta", "Media", "Baja")]),
                    "PubMed": st.column_config.LinkColumn(display_text=r"pubmed\.ncbi\.nlm\.nih\.gov/(\d+)"),
                    "DOI": st.column_config.LinkColumn(display_text="Abrir DOI"),
                },
            )
            for i, a in enumerate(visibles):
                # El índice garantiza una clave única aunque dos fuentes repitan el mismo artículo
                ui.tarjeta_paper(a, resumenes.get(a.get("pmid")),
                                 clave=f"{i}_{a.get('pmid') or a.get('doi') or a['titulo'][:40]}",
                                 binomios=CONTEXTO["binomios"])

    st.markdown("#### Búsqueda completa")
    with st.container(horizontal=True, gap="small"):
        if extra.get("pubmed"):
            st.link_button("Búsqueda completa en PubMed", extra["pubmed"], icon=":material/open_in_new:")


def descargas(f: dict) -> None:
    base = re.sub(r"[^a-z0-9]+", "_", catalogo.normalizar(f["nombre_cientifico"])).strip("_")
    with st.container(horizontal=True, gap="small"):
        st.download_button("Descargar informe PDF", data=lambda: informe_pdf.generar_pdf(f),
                           file_name=f"ficha_{base}.pdf", mime="application/pdf", type="primary",
                           icon=":material/picture_as_pdf:", on_click="ignore")
        st.download_button("Descargar ficha (.md)", data=ficha_a_markdown(f), file_name=f"ficha_{base}.md",
                           mime="text/markdown", icon=":material/download:", on_click="ignore")


buscador()
cargar_si_corresponde()

ficha = st.session_state.get("ficha")
if not ficha:
    listas = cache.fichas_disponibles()
    if listas:
        st.markdown("#### Fichas disponibles")
        with st.container(horizontal=True, gap="small"):
            for item in listas:
                st.button(item["nombre_comun"] or ui.cursiva(item["nombre_cientifico"]), icon=":material/eco:",
                          key=f"lista_{item['nombre_cientifico']}",
                          help=f"{item['nombre_cientifico']} · generada el {cache.fecha_legible(item['generado'])}",
                          on_click=pedir_ficha, args=(item["nombre_cientifico"],))
else:
    aviso_cache(ficha, st.session_state.get("ficha_de_cache", False))
    if not ficha.get("taxonomia"):
        st.warning("Taxonomía no confirmada en GBIF.",
                   icon=":material/warning:")
    CONTEXTO["binomios"] = formato.binomios_ficha(ficha)
    cabecera(ficha)
    fila_kpi(ficha)
    pestanas = st.tabs(["1 · Taxonomía e imagen", "2 · Hábitat", "3 · Composición química",
                        "4 · Estructura", "5 · Propiedades", "6 · Evidencia científica"])
    secciones = [seccion_taxonomia, seccion_habitat, seccion_composicion, seccion_estructura,
                 seccion_propiedades, seccion_evidencia]
    for pestana, seccion in zip(pestanas, secciones):
        with pestana:
            try:
                seccion(ficha)
            except Exception as e:
                st.error(f"No se pudo mostrar esta sección: {ui.md(e)}", icon=":material/error:")
    st.divider()
    st.info(ui.AVISO_MEDICO, icon=":material/health_and_safety:")
    descargas(ficha)
