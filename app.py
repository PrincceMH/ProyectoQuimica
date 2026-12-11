"""Plantas Medicinales del Perú — punto de entrada de la aplicación Streamlit."""
import streamlit as st

import config
from ia.proveedores import obtener_proveedor
from ui import componentes as ui

st.set_page_config(page_title="Plantas Medicinales del Perú", page_icon=":material/eco:",
                   layout="wide", initial_sidebar_state="expanded")
ui.aplicar_estilos()
ui.marca()

paginas = [
    st.Page("app_pages/ficha.py", title="Ficha de planta", icon=":material/search:", default=True),
    st.Page("app_pages/catalogo.py", title="Catálogo de plantas", icon=":material/eco:"),
    st.Page("app_pages/enfermedades.py", title="Plantas por enfermedad", icon=":material/medical_information:"),
]
pagina = st.navigation(paginas)

with st.sidebar:
    st.html('<div class="pp-rotulo">Parámetros</div>')
    st.slider("Antigüedad máxima de los papers (años)", 5, 7, config.ANIOS_DEFECTO, key="anios_recientes",
              help="Solo se consideran papers de los últimos años indicados.")
    st.slider("Número de papers por ficha", 3, 15, 8, key="n_papers",
              help="Papers de PubMed que se muestran y resumen en la ficha.")
    zona_ia = st.container(key="zona_ia")  # se llena al final, cuando la página ya sabe qué modelo respondió

ui.encabezado()
pagina.run()
ui.pie()

with zona_ia:
    ui.estado_ia(obtener_proveedor())
