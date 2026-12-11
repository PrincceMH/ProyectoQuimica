"""Componentes visuales reutilizables."""
import html
import re

import streamlit as st

import config
from fuentes import bases, pubmed, quimica, sjr
from servicios import cache, formato
from ui import estilos

COLOR_NIVEL = {"Alta": "green", "Media": "orange", "Baja": "gray"}
HEX_NIVEL = {"Alta": "#2E7D32", "Media": "#B26A00", "Baja": "#6B7785"}

COLOR_VERIFICACION = {quimica.CONFIRMADO: "green", quimica.SOLO_LOTUS: "gray", quimica.POSIBLE_ERROR: "red"}
HEX_VERIFICACION = {quimica.CONFIRMADO: "#2E7D32", quimica.SOLO_LOTUS: "#6B7785",
                    quimica.POSIBLE_ERROR: "#B3261E"}
ICONO_VERIFICACION = {quimica.CONFIRMADO: ":material/verified:", quimica.SOLO_LOTUS: ":material/help:",
                      quimica.POSIBLE_ERROR: ":material/error:"}

AVISO_MEDICO = "Información educativa. No reemplaza la consulta médica."


_ESPECIALES_MD = re.compile(r"([\\`*_{}\[\]<>()#+!|$~])")


def md(texto) -> str:
    return _ESPECIALES_MD.sub(r"\\\1", str(texto or "")).replace("\n", " ")


def texto_ia(texto, binomios=()) -> str:
    return formato.cursivas(str(texto or "").replace("$", r"\$"), binomios)


autor_foto = formato.autor_foto


def cursiva(nombre_cientifico: str) -> str:
    return f"*{md(nombre_cientifico)}*" if nombre_cientifico else ""


def formula(texto: str) -> str:
    return quimica.a_subindice(texto or "")


def numero(n) -> str:
    try:
        return f"{int(n):,}".replace(",", " ")
    except (TypeError, ValueError):
        return str(n)


def plural(n: int, singular: str, plural_: str | None = None) -> str:
    return f"{numero(n)} {singular if n == 1 else (plural_ or singular + 's')}"


def enlace_pmid(pmid: str) -> str:
    return f"[PMID {pmid}](https://pubmed.ncbi.nlm.nih.gov/{pmid}/)"


def enlaces_pmids(pmids) -> str:
    return " · ".join(enlace_pmid(p) for p in pmids or [])


def aplicar_estilos() -> None:
    st.html(estilos.CSS)


def marca() -> None:
    st.logo(estilos.LOGO, size="large", icon_image=estilos.LOGO_ICONO)


ETIQUETAS_ENCABEZADO = [("verified", "Taxonomía verificada en GBIF"), ("description", "Evidencia de PubMed"),
                        ("science", "Química de PubChem y LOTUS")]


@st.cache_data(ttl=60, show_spinner=False)
def _cifras() -> dict | None:
    try:
        from servicios import catalogo
        return {"plantas": len(catalogo.cargar_plantas()), "fichas": len(cache.fichas_disponibles()),
                "enfermedades": len(catalogo.cargar_enfermedades())}
    except Exception:
        return None


def encabezado() -> None:
    etiquetas = "".join(f'<span><span class="pp-icono" aria-hidden="true">{icono}</span>{html.escape(texto)}</span>'
                        for icono, texto in ETIQUETAS_ENCABEZADO)
    c = _cifras()
    cifras = "" if not c else f"""
  <div class="pp-cifras" aria-label="Resumen del sistema">
    <div class="pp-cifras-titulo">En cifras</div>
    <div class="pp-cifras-grilla">
      <div><span>Catálogo</span><b>{plural(c['plantas'], 'planta')}</b></div>
      <div><span>Fichas listas</span><b>{plural(c['fichas'], 'ficha')}</b></div>
    </div>
    <div class="pp-cifras-pie">{plural(c['enfermedades'], 'enfermedad', 'enfermedades')} del libro</div>
  </div>"""
    st.html(f"""
<div class="pp-encabezado" role="banner">
  <div class="pp-hero">
    <div class="pp-sistema">{html.escape(config.SISTEMA)}</div>
    <div class="pp-subtitulo">{html.escape(config.SUBTITULO)}</div>
    <div class="pp-etiquetas">{etiquetas}</div>
  </div>{cifras}
</div>""")


def pie() -> None:
    st.html(f"""
<div class="pp-pie" role="contentinfo">
  <b>Fuentes:</b> GBIF · iNaturalist · Wikidata / LOTUS · PubChem · PubMed (NCBI) · ScienceDirect · Web of Science ·
  Libro «{html.escape(_nombre_libro())}».<br>
  {html.escape(config.ETIQUETA_IA)}.<br>
  <b>{AVISO_MEDICO}</b>
</div>""")


def _nombre_libro() -> str:
    try:
        from servicios import catalogo
        return catalogo.nombre_libro()
    except Exception:
        return "Química y medicina nutricional"


def sello(texto: str, icono: str = ":material/verified:", color: str = "primary", ayuda: str | None = None):
    st.badge(texto, icon=icono, color=color, help=ayuda)


def etiqueta_nivel(nivel: str, prefijo: str = "Evidencia") -> None:
    st.badge(f"{prefijo} {nivel.lower()}" if prefijo else nivel, color=COLOR_NIVEL.get(nivel, "gray"),
             icon=":material/signal_cellular_alt:")


def marca_compuesto(verificacion: str, ayuda: str | None = None) -> None:
    st.badge(verificacion, color=COLOR_VERIFICACION.get(verificacion, "gray"),
             icon=ICONO_VERIFICACION.get(verificacion), help=ayuda)


def kpi(etiqueta: str, valor, ayuda: str | None = None, icono: str | None = None) -> None:
    st.metric(etiqueta, valor, help=ayuda, icon=icono, border=True, height="stretch")


_MOTIVOS_HTTP = {
    "429": "límite de uso alcanzado",
    "503": "servicio saturado temporalmente",
    "500": "error interno del servidor",
    "404": "modelo no disponible para esta clave",
    "400": "solicitud rechazada",
    "403": "clave sin permiso para ese modelo",
}


def motivo_legible(aviso: str) -> str:
    m = re.search(r"HTTP (\d{3})", aviso)
    if m and m.group(1) in _MOTIVOS_HTTP:
        modelo = aviso.split(":")[0]
        return f"{modelo}: {_MOTIVOS_HTTP[m.group(1)]} (HTTP {m.group(1)})"
    return aviso


COLOR_CUARTIL = {"Q1": "green", "Q2": "green", "Q3": "orange", "Q4": "gray"}


def sellos_origen(a: dict) -> None:
    # Cuartil de la revista (SJR), bases que devolvieron el artículo y bases sin verificar
    anio = a.get("cuartil_anio")
    ayuda = "Cuartil de la revista según SCImago Journal Rank" + (f" ({anio})" if isinstance(anio, int) else "")
    if a.get("cuartil_categoria") and a["cuartil_categoria"] != "No disponible en SJR":
        ayuda += f". Categoría: {a['cuartil_categoria']}"
    with st.container(horizontal=True, gap="small"):
        st.badge(a.get("cuartil") or "Sin cuartil", color=COLOR_CUARTIL.get(a.get("cuartil"), "gray"),
                 icon=":material/workspace_premium:", help=ayuda)
        for texto, color in bases.sellos(a):
            st.badge(texto, color=color, icon=":material/database:" if color == "blue" else None)


def criterios_busqueda(c: dict | None, titulo: str = "Criterios de búsqueda", clave: str = "criterios") -> None:
    # «clave» distingue los bloques cuando la misma página muestra varios (una por pestaña)
    if not c:
        return
    anios = f"{c['anio_desde']}-{c['anio_hasta']}"
    cuartiles = f"{c['cuartiles'][0]}-{c['cuartiles'][-1]}" if c["cuartiles"] else "—"
    with st.container(border=True, key=f"tarjeta_{clave}"):
        st.markdown(f"**{titulo}**")
        activas = ", ".join(c.get("bases") or ["PubMed"])
        st.markdown(f"- **Bases consultadas:** {activas}\n"
                    f"- **Años:** {anios} · **Cuartiles aceptados:** {cuartiles}\n"
                    f"- **Resultados:** {numero(c.get('encontrados', 0))} encontrados · "
                    f"{numero(c.get('revisados', 0))} revisados · **{numero(c.get('cumplen', 0))} cumplen los criterios**")
        if not c.get("sjr_disponible", True):
            st.warning("No se encontró la lista SJR (data/sjr.csv): no se puede verificar el cuartil de las revistas.",
                       icon=":material/warning:")
        elif not c.get("cumplen"):
            st.info(f"Sin publicaciones que cumplan los criterios ({cuartiles}, {anios}).", icon=":material/search_off:")
        with st.expander("Consulta y etapas del filtro"):
            st.code(c.get("consulta", ""), language=None, wrap_lines=True)
            for nombre, n in c.get("etapas") or []:
                st.caption(f"{nombre}: {numero(n)}")
            for base, err in (c.get("errores") or {}).items():
                st.caption(f":orange[{base}: {md(err)}]")


def estado_bases() -> None:
    # Estado de los conectores bibliográficos (nunca se muestran las claves)
    for base, e in bases.estado_conectores().items():
        partes = [f"**{base}:** {e['estado']}" + (f" ({md(e['detalle'])})" if e.get("detalle") else "")]
        if e.get("ultima_ok"):
            partes.append(f"última consulta exitosa {cache.fecha_legible(e['ultima_ok'])}")
        partes.append(f"consultas hoy: {e['consultas']}")
        if e.get("restantes") is not None and e["estado"] != bases.SIN_CLAVE:
            partes.append(f"restantes: {e['restantes']}")
        if e["estado"] != bases.SIN_CLAVE:
            partes.append(f"caché: {e['cache']}")
        st.caption(" · ".join(partes))
    if not sjr.disponible():
        st.caption(":orange[Sin lista SJR (data/sjr.csv): no se puede verificar el cuartil de las revistas.]")


def estado_ia(proveedor) -> None:
    if proveedor.disponible:
        st.badge(f"IA activa: {proveedor.nombre}", icon=":material/smart_toy:", color="green")
    else:
        st.badge("IA desactivada", icon=":material/block:", color="gray")
    with st.expander("Detalles técnicos"):
        estado_bases()
        if not proveedor.disponible:
            st.caption("Sin clave de API: se muestran solo los datos de las fuentes.")
            return
        st.caption(f"Modelo configurado: `{proveedor.modelo}`")
        ultima = st.session_state.get("ia_ultima")
        if not ultima:
            st.caption("Sin consultas en esta sesión.")
            return
        if ultima.get("modelo_real"):
            origen = (f"generada el {cache.fecha_legible(ultima['generado'])}"
                      if ultima.get("de_cache") else "consulta actual")
            st.caption(f"Respondió: `{ultima['modelo_real']}` · {origen}")
            avisos = ultima.get("avisos") or []
            if avisos:
                st.caption("Modelo alternativo por:  \n" +
                           "  \n".join(f"- {md(motivo_legible(a))}" for a in avisos))
        elif ultima.get("error"):
            st.caption(f"Sin respuesta de la IA: {md(ultima['error'])}")


def tarjeta_paper(a: dict, resumen_es: str | None, clave: str, binomios=()) -> None:
    with st.container(border=True, key=f"tarjeta_paper_{clave}"):
        st.markdown(f"**{formato.cursivas(md(a.get('titulo')), binomios)}**")
        autores = a.get("autores") or []
        texto_autores = ", ".join(autores[:4]) + (" et al." if len(autores) > 4 else "")
        revista = a.get("revista_abrev") or a.get("revista") or ""
        st.caption(f"{md(texto_autores)}  \n*{md(revista)}* · {a.get('anio') or 's. f.'} · "
                   f"Idioma: {md(a.get('idioma') or 'sin dato')} · {('`PMID ' + a['pmid'] + '`') if a.get('pmid') else ''}")
        with st.container(horizontal=True, gap="small"):
            etiqueta_nivel(a.get("nivel_evidencia", "Baja"))
            st.badge(a.get("tipo_estudio", ""), color="blue", icon=":material/science:")
            if a.get("pmcid"):
                st.badge("Texto completo (PMC)", color="green", icon=":material/lock_open:")
            if a.get("termino_alternativo"):
                st.badge(f"Encontrado por término alternativo: "
                         f"{formato.cursivas(a['termino_alternativo'], binomios)}",
                         color="orange", icon=":material/alt_route:")
        sellos_origen(a)
        if resumen_es:
            st.markdown(f"**Resumen en español:** {texto_ia(resumen_es, binomios)}")
        elif a.get("resumen"):
            st.caption("Resumen en español no disponible.")
        if a.get("resumen"):
            with st.expander("Abstract original (inglés)"):
                st.markdown(formato.cursivas(md(a["resumen"]), binomios))
        with st.expander("Trazabilidad"):
            st.markdown("\n".join(f"- **{k}:** {md(v)}" for k, v in bases.trazabilidad(a).items()))
        with st.container(horizontal=True, gap="small"):
            if a.get("url_pubmed"):
                st.link_button("PubMed", a["url_pubmed"], icon=":material/open_in_new:")
            if a.get("url_sciencedirect"):
                st.link_button("ScienceDirect", a["url_sciencedirect"], icon=":material/open_in_new:")
            if a.get("url_wos"):
                st.link_button("Web of Science", a["url_wos"], icon=":material/open_in_new:")
            if a.get("url_doi"):
                st.link_button("DOI", a["url_doi"], icon=":material/link:")
            if a.get("url_pmc"):
                st.link_button("PMC (texto completo)", a["url_pmc"], icon=":material/description:")
            with st.popover("Citar", icon=":material/format_quote:"):
                st.caption("Vancouver")
                st.code(pubmed.cita_vancouver(a), language=None, wrap_lines=True)
                st.caption("APA 7")
                st.code(pubmed.cita_apa(a), language=None, wrap_lines=True)
