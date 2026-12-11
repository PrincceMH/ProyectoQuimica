"""Hoja de estilos CSS de la aplicación."""
import base64

import config

VERDE = "#2E7D32"
VERDE_OSCURO = "#1B4D2B"
LIMA = "#C5EDA0"
LIMA_SUAVE = "#EAF7DD"
FONDO = "#F5F7F3"
BORDE = "#E3E9E0"
TEXTO = "#1E2B22"
GRIS_TEXTO = "#5F6B63"
SOMBRA = "0 10px 28px -14px rgba(27, 77, 43, .22), 0 2px 6px rgba(27, 77, 43, .05)"

ASSETS = config.RAIZ / "assets"
LOGO = ASSETS / "logo.svg"
LOGO_ICONO = ASSETS / "logo_icono.svg"


def _foto(nombre: str) -> str:
    # Las fotos ya están guardadas como WebP al ancho en que se muestran; se incrustan tal cual
    return f"url('data:image/webp;base64,{base64.b64encode((ASSETS / nombre).read_bytes()).decode('ascii')}')"


CSS = f"""
<style>
/* ===================== Base ===================== */
[data-testid="stMainBlockContainer"] {{ padding-top: 2.4rem; padding-bottom: 3rem; }}
header[data-testid="stHeader"] {{ background: transparent; }}
.stMain h1 {{ color: {VERDE}; letter-spacing: -.02em; }}
.stMain h4, .stMain h5 {{ color: {VERDE}; }}

/* Oculta la ayuda en inglés de los formularios */
[data-testid="InputInstructions"] {{ display: none; }}

/* ===================== Encabezado: banner de helechos + tarjeta de cifras ===================== */
.pp-encabezado {{
  display: grid;
  grid-template-columns: minmax(0, 1fr) 370px;
  gap: 24px;
  margin-bottom: .4rem;
}}
.pp-hero {{
  position: relative;
  overflow: hidden;
  min-height: 196px;
  padding: 30px 36px;
  border-radius: 22px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  color: #FFFFFF;
  background:
    linear-gradient(90deg, rgba(7, 26, 14, .92) 0%, rgba(7, 26, 14, .62) 45%, rgba(7, 26, 14, 0) 78%),
    {_foto("hero.webp")} center / cover no-repeat;
  box-shadow: 0 20px 36px -20px rgba(12, 40, 22, .7);
}}
.pp-hero .pp-sistema {{
  font-size: 1.95rem;
  font-weight: 700;
  line-height: 1.15;
  letter-spacing: -.015em;
  color: #B5EA8C;
}}
.pp-hero .pp-subtitulo {{ margin-top: 8px; font-size: 1rem; color: rgba(255, 255, 255, .88); }}
.pp-etiquetas {{ display: flex; flex-wrap: wrap; gap: 10px; margin-top: 24px; }}
.pp-etiquetas > span {{
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 7px 14px;
  border-radius: 12px;
  font-size: .8rem;
  font-weight: 500;
  color: #FFFFFF;
  border: 1px solid rgba(255, 255, 255, .45);
  background: rgba(255, 255, 255, .07);
}}
.pp-icono {{
  font-family: 'Material Symbols Rounded';
  font-weight: normal;
  font-style: normal;
  font-size: 18px;
  line-height: 1;
  letter-spacing: normal;
  text-transform: none;
  white-space: nowrap;
  font-feature-settings: 'liga';
  color: #B5EA8C;
}}

.pp-cifras {{
  position: relative;
  padding: 24px 150px 22px 26px;
  border-radius: 22px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  color: #173A1F;
  background:
    radial-gradient(circle at 88% 18%, rgba(255, 255, 255, .5), rgba(255, 255, 255, 0) 42%),
    linear-gradient(145deg, #D2F3B2 0%, #B6E58C 100%);
  box-shadow: 0 20px 36px -22px rgba(46, 125, 50, .7);
}}
.pp-cifras::after {{
  content: "";
  position: absolute;
  right: -16px;
  bottom: -14px;
  width: 172px;
  height: 252px;
  background: {_foto("maceta.webp")} bottom right / contain no-repeat;
  filter: drop-shadow(0 14px 14px rgba(23, 58, 31, .28));
  pointer-events: none;
}}
.pp-cifras-titulo {{ font-size: 1.3rem; font-weight: 700; letter-spacing: -.01em; }}
.pp-cifras-grilla {{ display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-top: 12px; }}
.pp-cifras-grilla span {{ display: block; font-size: .78rem; font-weight: 500; color: #2F5A35; }}
.pp-cifras-grilla b {{ display: block; font-size: 1.05rem; font-weight: 700; white-space: nowrap; }}
.pp-cifras-pie {{ margin-top: 16px; font-size: .8rem; font-weight: 600; color: #2F5A35; }}

@media (max-width: 1180px) {{
  .pp-encabezado {{ grid-template-columns: minmax(0, 1fr); }}
  .pp-cifras {{ display: none; }}
}}
@media (max-width: 640px) {{
  .pp-hero {{ padding: 22px 24px; min-height: 150px; }}
  .pp-hero .pp-sistema {{ font-size: 1.4rem; }}
  .pp-etiquetas {{ display: none; }}
}}

/* ===================== Barra lateral ===================== */
section[data-testid="stSidebar"] {{ box-shadow: 1px 0 0 {BORDE}, 8px 0 30px -18px rgba(27, 77, 43, .2); }}
[data-testid="stSidebarHeader"] {{ height: auto; padding-top: 1.6rem; padding-bottom: 1.2rem; }}
[data-testid="stSidebarLogo"] {{ height: 3.5rem; max-width: 100%; }}
[data-testid="stSidebarNavLink"] {{
  position: relative;
  overflow: visible;
  margin: 3px 0;
  padding: .6rem .7rem;
  border-radius: 12px;
}}
[data-testid="stSidebarNavLink"] span {{ font-size: .9rem; font-weight: 500; color: #3A4A3F; }}
[data-testid="stSidebarNavLink"]:hover {{ background: #F2F7EE; }}
[data-testid="stSidebarNavLink"][aria-current="page"] {{ background: {LIMA_SUAVE}; }}
[data-testid="stSidebarNavLink"][aria-current="page"] span {{ color: {VERDE}; font-weight: 600; }}
[data-testid="stSidebarNavLink"][aria-current="page"]::before {{
  content: "";
  position: absolute;
  left: -1.5rem;
  top: 7px;
  bottom: 7px;
  width: 5px;
  border-radius: 0 6px 6px 0;
  background: {VERDE};
}}
.pp-rotulo {{
  margin: .4rem 0 .2rem;
  font-size: .76rem;
  font-weight: 700;
  letter-spacing: .09em;
  text-transform: uppercase;
  color: {TEXTO};
}}

/* Tarjeta lima con el estado de la IA */
.st-key-zona_ia {{
  position: relative;
  overflow: visible;
  margin-top: 2.4rem;
  padding: 2.5rem 1rem 1rem;
  border-radius: 20px;
  background:
    radial-gradient(circle at 12% 18%, rgba(255, 255, 255, .38) 0 34px, rgba(255, 255, 255, 0) 35px),
    radial-gradient(circle at 92% 92%, rgba(255, 255, 255, .3) 0 46px, rgba(255, 255, 255, 0) 47px),
    linear-gradient(160deg, #D6F4B9 0%, #BCE896 100%);
}}
.st-key-zona_ia::before {{
  content: "smart_toy";
  position: absolute;
  top: -26px;
  left: 50%;
  transform: translateX(-50%);
  width: 52px;
  height: 52px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #FFFFFF;
  color: {VERDE};
  font-family: 'Material Symbols Rounded';
  font-size: 26px;
  font-feature-settings: 'liga';
  box-shadow: 0 8px 18px -6px rgba(27, 77, 43, .35);
}}
.st-key-zona_ia details {{ background: rgba(255, 255, 255, .8); border-color: transparent; }}

/* ===================== Tarjetas (contenedores con clave «tarjeta_…») ===================== */
.stVerticalBlock[class*="st-key-tarjeta_"] {{
  background: #FFFFFF;
  border-color: rgba(227, 233, 224, .8);
  border-radius: 18px;
  box-shadow: {SOMBRA};
}}
.stVerticalBlock[class*="st-key-tarjeta_planta_"] {{ transition: transform .18s ease, box-shadow .18s ease; }}
.stVerticalBlock[class*="st-key-tarjeta_planta_"]:hover {{
  transform: translateY(-3px);
  box-shadow: 0 18px 34px -16px rgba(27, 77, 43, .35), 0 2px 6px rgba(27, 77, 43, .06);
}}
.stVerticalBlock.st-key-tarjeta_resumen {{
  border-color: transparent;
  background:
    radial-gradient(circle at 95% 0%, rgba(255, 255, 255, .55), rgba(255, 255, 255, 0) 40%),
    linear-gradient(140deg, #F0FAE6 0%, #DDF2C7 100%);
}}

/* Indicadores (st.metric) */
[data-testid="stMetric"] {{
  background: #FFFFFF;
  border-color: rgba(227, 233, 224, .8);
  border-radius: 18px;
  box-shadow: {SOMBRA};
  padding: .85rem .8rem;
}}
[data-testid="stMetricLabel"] p {{ color: {GRIS_TEXTO}; font-weight: 500; font-size: .76rem; }}
[data-testid="stMetricLabel"] [data-testid="stIconMaterial"] {{ color: {VERDE}; }}

/* Pestañas tipo píldora */
.stTabs [role="tablist"] {{
  gap: 4px;
  padding: 6px;
  background: #FFFFFF;
  border: 1px solid rgba(227, 233, 224, .8);
  border-radius: 16px;
  box-shadow: {SOMBRA};
}}
.stTabs [data-testid="stTab"] {{ height: auto; padding: .5rem 1rem; border-radius: 12px; }}
.stTabs [data-testid="stTab"]:hover {{ background: #F2F7EE; }}
.stTabs [data-testid="stTab"][aria-selected="true"] {{ background: {LIMA_SUAVE}; }}
.stTabs [data-testid="stTab"][aria-selected="true"] p {{ color: {VERDE_OSCURO}; font-weight: 600; }}
.stTabs .react-aria-SelectionIndicator {{ display: none; }}

/* Botones */
[data-testid^="stBaseButton-secondary"], [data-testid="stBaseLinkButton-secondary"] {{
  background: #FFFFFF;
  box-shadow: 0 2px 8px -2px rgba(27, 77, 43, .12);
}}
[data-testid^="stBaseButton-secondary"]:hover, [data-testid="stBaseLinkButton-secondary"]:hover {{
  border-color: {VERDE};
  color: {VERDE};
}}
[data-testid^="stBaseButton-primary"] {{
  font-weight: 600;
  box-shadow: 0 10px 20px -10px rgba(46, 125, 50, .8);
}}

/* Campos, desplegables e imágenes */
.stMain [data-baseweb="input"], .stMain [data-baseweb="select"] > div {{
  box-shadow: 0 2px 10px -4px rgba(27, 77, 43, .12);
}}
.stMain [data-testid="stExpander"] details {{ background: #FFFFFF; border-color: {BORDE}; }}
.stMain [data-testid="stImage"] img {{ border-radius: 16px; }}

/* ===================== Pie ===================== */
.pp-pie {{
  margin-top: 1.2rem;
  padding: 16px 20px;
  border-radius: 16px;
  background: #FFFFFF;
  border: 1px solid {BORDE};
  font-size: .78rem;
  color: {GRIS_TEXTO};
  line-height: 1.6;
}}
.pp-pie b {{ color: {TEXTO}; }}

/* ===================== Fotos ===================== */
/* Foto de las tarjetas del catálogo: mismo tamaño en todas (recorte 4:3) */
.pp-foto-catalogo {{
  display: block;
  width: 100%;
  aspect-ratio: 4 / 3;
  object-fit: cover;
  border-radius: 14px;
  background: {LIMA_SUAVE};
}}

/* Miniaturas de la galería de la ficha: cuadradas, en fila, con crédito de una línea */
.pp-miniaturas {{
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(96px, 1fr));
  gap: 10px;
}}
.pp-mini {{ text-decoration: none; min-width: 0; }}
.pp-mini img {{
  display: block;
  width: 100%;
  aspect-ratio: 1 / 1;
  object-fit: cover;
  border-radius: 12px;
  background: {LIMA_SUAVE};
}}
.pp-mini:hover img {{ outline: 2px solid {VERDE}; outline-offset: 2px; }}
.pp-mini span {{
  display: block;
  margin-top: 3px;
  font-size: .7rem;
  color: {GRIS_TEXTO};
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}}

/* Fórmulas, SMILES, PMID y CID en tipografía monoespaciada */
.pp-mono {{ font-family: 'IBM Plex Mono', monospace; }}
</style>
"""
