"""Página «Catálogo de plantas del Perú»."""
import html

import pandas as pd
import streamlit as st

from servicios import cache, catalogo
from ui import componentes as ui

REGIONES = ["Costa", "Sierra", "Selva", "Cultivada o importada"]
ORIGENES = ["Nativa", "Introducida"]
ESTADO_FILTROS = {"cat_texto": "", "cat_regiones": [], "cat_origen": None, "cat_enfermedad": None}


@st.cache_data(ttl="1h", show_spinner="Cargando las fotos del catálogo (iNaturalist)…")
def fotos() -> dict:
    return cache.fotos_catalogo()


@st.cache_data(ttl=60, show_spinner=False)
def con_ficha_lista() -> set[str]:
    return {item["nombre_cientifico"] for item in cache.fichas_disponibles()}


def regiones_de(texto: str) -> list[str]:
    t = catalogo.normalizar(texto)
    salida = [r for r in REGIONES[:3] if r.lower() in t]
    if "cultivada" in t or "importada" in t:
        salida.append(REGIONES[3])
    return salida


def enfermedades_del_catalogo() -> list[str]:
    usadas = {e for lista in catalogo.cargar_plantas()["lista_enfermedades"] for e in lista}
    return [e["clave"] for e in catalogo.cargar_enfermedades() if e["clave"] in usadas]


def nombre_corto_enfermedad(clave: str) -> str:
    nombre = catalogo.nombre_enfermedad(clave)
    return nombre.split(" (")[0]


def filtrar(plantas, texto: str, regiones: list[str], origen: str | None, enfermedad: str | None):
    df = plantas
    cumple = pd.Series(True, index=df.index)
    if texto:
        q = catalogo.normalizar(texto)
        campos = (df["nombre_comun"] + " " + df["nombre_cientifico"] + " " + df["familia"] + " " +
                  df["uso_tradicional"] + " " +
                  df["lista_enfermedades"].apply(lambda l: " ".join(catalogo.nombre_enfermedad(e) for e in l)))
        cumple &= campos.apply(catalogo.normalizar).str.contains(q, regex=False)
    if regiones:
        cumple &= df["region_peru"].apply(lambda r: bool(set(regiones_de(r)) & set(regiones))).astype(bool)
    if origen:
        cumple &= df["origen"] == origen
    if enfermedad:
        cumple &= df["lista_enfermedades"].apply(lambda l: enfermedad in l).astype(bool)
    return df.loc[cumple].sort_values("nombre_comun", key=lambda s: s.apply(catalogo.normalizar))


def limpiar_filtros() -> None:
    for clave, valor in ESTADO_FILTROS.items():
        st.session_state[clave] = valor


def ver_ficha(nombre_cientifico: str) -> None:
    st.session_state.objetivo = nombre_cientifico
    st.session_state.candidatos = None
    st.session_state.texto_buscado = ""
    st.session_state.forzar = False
    st.switch_page("app_pages/ficha.py")


def filtros() -> tuple:
    for clave, valor in ESTADO_FILTROS.items():
        st.session_state.setdefault(clave, valor)
    c_texto, c_enf = st.columns([3, 2], vertical_alignment="bottom")
    texto = c_texto.text_input("Buscar en el catálogo", key="cat_texto",
                               placeholder="Nombre, familia o uso",
                               help="Busca en nombre, familia, uso tradicional y enfermedades.")
    enfermedad = c_enf.selectbox("Enfermedad (libro, cap. 13)", enfermedades_del_catalogo(),
                                 format_func=lambda c: catalogo.etiqueta_enfermedad(catalogo.enfermedad(c)),
                                 index=None, placeholder="Todas", key="cat_enfermedad")
    with st.container(horizontal=True, gap="large"):
        regiones = st.pills("Región del Perú", REGIONES, selection_mode="multi", key="cat_regiones",
                            help="Una planta puede estar en varias regiones.")
        origen = st.segmented_control("Origen", ORIGENES, key="cat_origen")
    return texto, regiones, origen, enfermedad


def tarjeta(fila: dict, foto: dict | None, lista: bool) -> None:
    comun, cientifico = fila["nombre_comun"], fila["nombre_cientifico"]
    with st.container(border=True, height="stretch", gap="xsmall", key=f"tarjeta_planta_{cientifico}"):
        if foto and foto.get("url"):
            alt = f"Fotografía de {comun} ({cientifico}) por {ui.autor_foto(foto.get('autor'))}"
            st.html(f'<img class="pp-foto-catalogo" src="{html.escape(foto["url"])}" '
                    f'alt="{html.escape(alt)}" loading="lazy">')
            st.caption(f"Foto: {ui.md(ui.autor_foto(foto.get('autor')))} · {foto.get('licencia') or 'sin dato'}")
        else:
            st.html(f'<div class="pp-foto-catalogo" role="img" aria-label="Sin foto de {html.escape(comun)}"></div>')
            st.caption("Sin foto disponible")
        st.markdown(f"**{ui.md(comun)}**  \n{ui.cursiva(cientifico)} · {ui.md(fila['familia'])}")
        with st.container(horizontal=True, gap="xxsmall"):
            for region in regiones_de(fila["region_peru"]) or [fila["region_peru"]]:
                st.badge(region, icon=":material/location_on:", color="gray",
                         help=f"Región: {fila['region_peru']}")
            if fila["origen"] == "Nativa":
                st.badge("Nativa", icon=":material/psychiatry:", color="green")
            elif fila["origen"]:
                st.badge(fila["origen"], icon=":material/public:", color="blue")
            if lista:
                st.badge("Ficha disponible", icon=":material/bolt:", color="primary")
        enfermedades = [nombre_corto_enfermedad(e) for e in fila["lista_enfermedades"]]
        if enfermedades:
            st.caption("**Enfermedades:** " + " · ".join(enfermedades))
        st.space("stretch")
        if st.button("Ver ficha", key=f"ver_{cientifico}", icon=":material/arrow_forward:", width="stretch"):
            ver_ficha(cientifico)


st.title("Catálogo de plantas del Perú", anchor=False)
plantas = catalogo.cargar_plantas()
st.caption(f"{ui.plural(len(plantas), 'planta medicinal', 'plantas medicinales')}. Enfermedades según el "
           f"cap. 13 de «{catalogo.nombre_libro()}». Fotos de iNaturalist con autor y licencia.")

repetidas = catalogo.plantas_repetidas()
if repetidas:
    st.caption(":orange[:material/warning: Especies repetidas en el catálogo: "
               + ", ".join(f"*{ui.md(n)}*" for n in repetidas) + ".]")

texto, regiones, origen, enfermedad = filtros()
resultado = filtrar(plantas, texto.strip(), regiones, origen, enfermedad)

hay_filtros = bool(texto.strip() or regiones or origen or enfermedad)
with st.container(horizontal=True, vertical_alignment="center"):
    st.markdown(f"Mostrando **{len(resultado)}** de {ui.plural(len(plantas), 'planta')}")
    if hay_filtros:
        st.button("Limpiar filtros", icon=":material/filter_alt_off:", type="tertiary", on_click=limpiar_filtros)

if resultado.empty:
    st.info("Ninguna planta del catálogo cumple los filtros.", icon=":material/search_off:")
else:
    fotos_plantas, listas = fotos(), con_ficha_lista()
    with st.grid(4, min_column_width=240, gap="medium"):
        for fila in resultado.to_dict("records"):
            tarjeta(fila, fotos_plantas.get(fila["nombre_cientifico"]), fila["nombre_cientifico"] in listas)
