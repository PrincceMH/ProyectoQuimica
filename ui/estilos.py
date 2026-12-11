"""Hoja de estilos CSS de la aplicación."""

PETROLEO = "#0E6E6E"
AZUL_MARINO = "#0F2A3D"
GRIS_PANEL = "#F4F6F8"
TEXTO = "#1B2A36"
GRIS_TEXTO = "#56636F"

CSS = f"""
<style>
/* --- Encabezado institucional (aparece en todas las páginas) --- */
.pp-encabezado {{
  background: {AZUL_MARINO};
  color: #FFFFFF;
  border-left: 6px solid {PETROLEO};
  border-radius: 6px;
  padding: 14px 20px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
  font-family: 'IBM Plex Sans', sans-serif;
}}
.pp-encabezado .pp-sistema {{ font-size: 1.25rem; font-weight: 700; letter-spacing: .2px; }}
.pp-encabezado .pp-subtitulo {{ font-size: .85rem; color: #C9D6DF; margin-top: 2px; }}

/* Oculta la ayuda en inglés de los formularios */
[data-testid="InputInstructions"] {{ display: none; }}

/* --- Pie discreto --- */
.pp-pie {{
  border-top: 1px solid #D5DCE2;
  margin-top: 8px;
  padding-top: 10px;
  font-size: .78rem;
  color: {GRIS_TEXTO};
  font-family: 'IBM Plex Sans', sans-serif;
  line-height: 1.5;
}}
.pp-pie b {{ color: {TEXTO}; }}

/* --- Foto de las tarjetas del catálogo: mismo tamaño en todas (recorte 4:3) --- */
.pp-foto-catalogo {{
  display: block;
  width: 100%;
  aspect-ratio: 4 / 3;
  object-fit: cover;
  border-radius: 4px;
  background: {GRIS_PANEL};
}}

/* --- Miniaturas de la galería de la ficha: cuadradas, en fila, con crédito de una línea --- */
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
  border-radius: 4px;
  background: {GRIS_PANEL};
}}
.pp-mini:hover img {{ outline: 2px solid {PETROLEO}; outline-offset: 1px; }}
.pp-mini span {{
  display: block;
  margin-top: 3px;
  font-size: .7rem;
  color: {GRIS_TEXTO};
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}}

/* --- Fórmulas, SMILES, PMID y CID en tipografía monoespaciada --- */
.pp-mono {{ font-family: 'IBM Plex Mono', monospace; }}
</style>
"""
