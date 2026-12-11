"""Informe PDF de una ficha (fpdf2): portada, ficha técnica y referencias."""
import io
import re

from fpdf import FPDF
from fpdf.fonts import FontFace

import config
from fuentes import http, pubmed, quimica
from servicios import cache, catalogo, composicion, criterios, formato
from servicios.enfermedades import justificaciones as enumerate_just
from servicios.ficha import ORDEN_NIVEL, datos_limitados, fotos_ordenadas

FUENTES = config.RAIZ / "assets" / "fonts"
AZUL = (15, 42, 61)
PETROLEO = (14, 110, 110)
TEXTO = (27, 42, 54)
GRIS = (86, 99, 111)
PANEL = (244, 246, 248)
COLOR_NIVEL = {"Alta": (46, 125, 50), "Media": (178, 106, 0), "Baja": (107, 119, 133)}
COLOR_VERIF = {quimica.CONFIRMADO: (46, 125, 50), quimica.SOLO_LOTUS: (107, 119, 133),
               quimica.POSIBLE_ERROR: (179, 38, 30)}
AVISO = "Información educativa. No reemplaza la consulta médica."
COINCIDENCIA = {"EXACT": "EXACTA", "FUZZY": "APROXIMADA", "HIGHERRANK": "DE RANGO SUPERIOR"}


class Informe(FPDF):
    def __init__(self, titulo: str):
        super().__init__(format="A4")
        self.titulo = titulo
        self.set_margins(18, 18, 18)
        self.set_auto_page_break(True, margin=20)
        self.add_font("plex", "", FUENTES / "IBMPlexSans-Regular.ttf")
        self.add_font("plex", "B", FUENTES / "IBMPlexSans-Bold.ttf")
        self.add_font("plex", "I", FUENTES / "IBMPlexSans-Italic.ttf")
        self.add_font("plex", "BI", FUENTES / "IBMPlexSans-Italic.ttf")
        self.add_font("mono", "", FUENTES / "IBMPlexMono-Regular.ttf")
        self.set_text_color(*TEXTO)
        self.binomios = []
        self.set_title(titulo)
        self.set_author(config.SISTEMA)

    def header(self):
        if self.page_no() == 1:
            return
        self.set_font("plex", "", 8)
        self.set_text_color(*GRIS)
        self.cell(0, 5, f"{config.SISTEMA} · {self.titulo}", new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(*PETROLEO)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(4)
        self.set_text_color(*TEXTO)

    def footer(self):
        self.set_y(-14)
        self.set_font("plex", "", 7.5)
        self.set_text_color(*GRIS)
        self.cell(0, 5, f"{AVISO}  ·  Fuentes: GBIF, iNaturalist, Wikidata/LOTUS, PubChem, PubMed, ScienceDirect, WoS",
                  new_x="LEFT")
        self.cell(0, 5, f"Página {self.page_no()} de {{nb}}", align="R")
        self.set_text_color(*TEXTO)

    def seccion(self, texto: str):
        if self.get_y() > self.h - 60:
            self.add_page()
        self.ln(3)
        self.set_font("plex", "B", 13)
        self.set_text_color(*AZUL)
        self.cell(0, 8, texto, new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(*PETROLEO)
        self.set_line_width(0.6)
        self.line(self.l_margin, self.get_y(), self.l_margin + 30, self.get_y())
        self.set_line_width(0.2)
        self.ln(3)
        self.set_text_color(*TEXTO)

    def subtitulo(self, texto: str):
        self.ln(1)
        self.set_font("plex", "B", 10.5)
        self.set_text_color(*AZUL)
        self.cell(0, 6, texto, new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(*TEXTO)

    def parrafo(self, texto: str, tam: float = 9.5, estilo: str = "", color=TEXTO, alto: float = 4.8):
        self.set_font("plex", estilo, tam)
        self.set_text_color(*color)
        self.set_x(self.l_margin)
        self.multi_cell(0, alto, _cursivas_pdf(texto, self.binomios), new_x="LMARGIN", new_y="NEXT",
                        markdown=True)
        self.set_text_color(*TEXTO)

    def mixto(self, partes: list[tuple[str, str]], tam: float = 9.5, alto: float = 4.8):
        self.set_x(self.l_margin)
        for texto, estilo in partes:
            if estilo == "mono":
                self.set_font("mono", "", tam - 0.5)
            else:
                self.set_font("plex", estilo, tam)
            self.write(alto, str(texto))
        self.ln(alto)

    def tabla(self, filas: list[list], anchos: tuple, tam: float = 8.5, encabezado: bool = True,
              ancho_total: float | None = None, alinear: str = "LEFT", markdown: bool = False):
        self.set_font("plex", "", tam)
        estilo_enc = FontFace(family="plex", emphasis="BOLD", color=(255, 255, 255), fill_color=AZUL)
        with self.table(col_widths=anchos, width=ancho_total or (self.w - self.l_margin - self.r_margin),
                        align=alinear, text_align="LEFT", first_row_as_headings=encabezado,
                        headings_style=estilo_enc, line_height=4.6, padding=1.2,
                        borders_layout="HORIZONTAL_LINES", cell_fill_color=PANEL,
                        cell_fill_mode="ROWS", markdown=markdown) as t:
            for fila in filas:
                r = t.row()
                for celda in fila:
                    texto = str(celda if celda is not None else "—").replace("⁺", "+").replace("⁻", "−")
                    r.cell(texto)
        self.ln(2)


def _cursivas_pdf(texto, binomios) -> str:
    t = str(texto or "").replace("**", "").replace("__", "_").replace("--", "–")
    t = formato.cursivas(t, binomios)
    return re.sub(r"\*([^*\n]+)\*", r"__\1__", t)


def _imagen(url: str | None) -> io.BytesIO | None:
    if not url:
        return None
    try:
        return io.BytesIO(http.get_bytes(url))
    except Exception:
        return None


def _nombre_comun(f: dict) -> str:
    cat = f.get("catalogo") or {}
    espanol = (f.get("nombres_comunes") or {}).get("Español") or []
    return cat.get("nombre_comun") or (espanol[0] if espanol else f["nombre_cientifico"])


def _pmids_texto(pmids) -> str:
    return ", ".join(f"PMID {p}" for p in pmids or [])


def _portada(pdf: Informe, f: dict):
    t = f.get("taxonomia") or {}
    k = f.get("kpi") or {}
    ia = f.get("ia") or {}
    pdf.add_page()
    pdf.set_fill_color(*AZUL)
    pdf.rect(0, 0, pdf.w, 34, style="F")
    pdf.set_fill_color(*PETROLEO)
    pdf.rect(0, 34, pdf.w, 1.6, style="F")
    pdf.set_xy(18, 10)
    pdf.set_font("plex", "B", 17)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(0, 8, config.SISTEMA, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("plex", "", 9.5)
    pdf.set_text_color(201, 214, 223)
    pdf.cell(0, 6, config.SUBTITULO, new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(*TEXTO)

    pdf.set_y(46)
    pdf.set_font("plex", "", 9)
    pdf.set_text_color(*PETROLEO)
    pdf.cell(0, 5, "FICHA TÉCNICA DE PLANTA MEDICINAL", new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(*TEXTO)
    pdf.set_font("plex", "B", 26)
    pdf.cell(0, 12, _nombre_comun(f), new_x="LMARGIN", new_y="NEXT")
    pdf.mixto([(f["nombre_cientifico"], "I"), (f" {t.get('autor', '')}", "")], tam=14, alto=7)
    if t.get("familia"):
        pdf.parrafo(f"Familia {t['familia']}", tam=10.5, color=GRIS, alto=6)
    pdf.ln(3)

    foto = (fotos_ordenadas(f) or [None])[0]
    datos = _imagen(foto["url"]) if foto else None
    if datos:
        y = pdf.get_y()
        try:
            pdf.image(datos, x=pdf.l_margin, y=y, w=pdf.w - 36, h=78, keep_aspect_ratio=True)
            pdf.set_y(y + 79)
            pdf.set_font("plex", "", 7.5)
            pdf.set_text_color(*GRIS)
            pdf.cell(0, 4, f"Foto: {formato.autor_foto(foto.get('autor'))} · "
                           f"{foto.get('licencia', '')} · {foto.get('fuente', '')}",
                     align="C", new_x="LMARGIN", new_y="NEXT")
            pdf.set_text_color(*TEXTO)
        except Exception:
            pdf.set_y(y)
    pdf.ln(4)

    indicadores = [("Papers (criterios)", k.get("papers", 0)), ("Evidencia máx.", k.get("mejor_nivel", "—")),
                   ("Compuestos", k.get("compuestos", 0)), ("Registros Perú", k.get("registros_peru", 0)),
                   ("Altitud", k.get("altitud", "—"))]
    ancho = (pdf.w - 36 - 4 * 3) / 5
    y = pdf.get_y()
    for i, (etiqueta, valor) in enumerate(indicadores):
        x = pdf.l_margin + i * (ancho + 3)
        pdf.set_fill_color(*PANEL)
        pdf.set_draw_color(213, 220, 226)
        pdf.rect(x, y, ancho, 18, style="DF")
        pdf.set_xy(x + 2, y + 2)
        pdf.set_font("plex", "", 7.5)
        pdf.set_text_color(*GRIS)
        pdf.cell(ancho - 4, 4, etiqueta)
        pdf.set_xy(x + 2, y + 8)
        pdf.set_font("plex", "B", 11.5)
        pdf.set_text_color(*AZUL)
        pdf.cell(ancho - 4, 7, str(valor))
    pdf.set_text_color(*TEXTO)
    pdf.set_y(y + 23)
    limitados = datos_limitados(f)
    if limitados:
        pdf.parrafo(f"Datos limitados: {limitados}. Interpretar con cautela.", tam=8.5,
                    estilo="B", color=COLOR_NIVEL["Media"])

    if ia.get("resumen_ejecutivo"):
        pdf.subtitulo("Resumen ejecutivo")
        pdf.parrafo(ia["resumen_ejecutivo"], tam=9.5)

    pdf.set_y(max(pdf.get_y() + 4, pdf.h - 58))
    pdf.set_draw_color(213, 220, 226)
    pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
    pdf.ln(2)
    pdf.parrafo(f"Generado el {cache.fecha_legible(f.get('generado'))}. {config.ETIQUETA_IA}.", tam=8, color=GRIS, alto=4.4)


def _ficha_tecnica(pdf: Informe, f: dict):
    t = f.get("taxonomia") or {}
    ia = f.get("ia") or {}
    h = f.get("habitat") or {}
    cat = f.get("catalogo") or {}
    pdf.add_page()

    pdf.seccion("1. Taxonomía")
    if t:
        filas = [["Rango", "Taxón"], ["Reino", t.get("reino")], ["Filo", t.get("filo")], ["Clase", t.get("clase")],
                 ["Orden", t.get("orden")], ["Familia", t.get("familia")],
                 ["Género", f"__{t['genero']}__" if t.get("genero") else None],
                 ["Especie", f"__{t['especie']}__" if t.get("especie") else None]]
        pdf.tabla(filas, (35, 85), ancho_total=120, markdown=True)
        estado = "nombre aceptado" if t.get("estado") == "ACCEPTED" else \
            f"{(t.get('estado') or '').lower()}; aceptado: {t.get('nombre_aceptado')}"
        pdf.mixto([("Autor: ", "B"), (t.get("autor") or "sin dato", ""), ("   Estado: ", "B"), (estado, "")])
        pdf.mixto([("Verificado en GBIF ", "B"),
                   (f"(coincidencia {COINCIDENCIA.get(t.get('tipo_coincidencia'), t.get('tipo_coincidencia'))}, "
                    f"confianza {t.get('confianza')} %): ", ""),
                   (t.get("url", ""), "")], tam=8.5)
    else:
        pdf.parrafo("Taxonomía no disponible.")
    for idioma, lista in (f.get("nombres_comunes") or {}).items():
        pdf.mixto([(f"Nombres comunes ({idioma}): ", "B"), (", ".join(lista), "")], tam=9)

    pdf.seccion("2. Hábitat y distribución en el Perú")
    if ia.get("habitat"):
        pdf.parrafo(ia["habitat"])
        pdf.ln(1)
    if h:
        alt = h.get("altitud")
        pdf.mixto([("Registros en el Perú: ", "B"), (str(h.get("total_peru", 0)), ""),
                   ("   En el mundo: ", "B"), (str(h.get("total_mundo", 0)), ""),
                   ("   Altitud: ", "B"),
                   (f"{alt['min']}–{alt['max']} m (mediana {alt['mediana']} m)" if alt else "sin datos", ""),
                   ("   Origen: ", "B"), (cat.get("origen") or "sin dato", "")], tam=9)
        deps = sorted((h.get("departamentos") or {}).items(), key=lambda x: -x[1])[:10]
        if deps:
            pdf.subtitulo("Departamentos con más registros (GBIF)")
            pdf.tabla([["Departamento", "Registros"]] + [[d, n] for d, n in deps], (60, 30), ancho_total=90)

    pdf.seccion("3. Composición química")
    for g in ia.get("grupos_quimicos") or []:
        pdf.mixto([(f"{g.get('grupo')}: ", "B"), (", ".join(formato.lista_compuestos(g.get("compuestos"))), ""),
                   (f"  (fuente: {g.get('fuente')})", "")], tam=9)
        if g.get("comentario"):
            pdf.parrafo(g["comentario"], tam=8.5, color=GRIS)
    compuestos = f.get("compuestos") or []
    if compuestos:
        conteo = {m: sum(1 for c in compuestos if c.get("verificacion") == m) for m in COLOR_VERIF}
        pdf.ln(1)
        pdf.parrafo("Verificación cruzada LOTUS / PubMed: " + " · ".join(f"{m}: {n}" for m, n in conteo.items()),
                    tam=9, estilo="B")
        for c in compuestos:
            if c.get("verificacion") == quimica.POSIBLE_ERROR:
                pdf.parrafo(f"Posible error de la base de datos: "
                            f"{formato.nombre_compuesto(c['nombre'], c.get('nombre_en'))} "
                            f"({c.get('motivo_alerta', '')}).", tam=8, color=COLOR_NIVEL["Media"])
        orden = {quimica.CONFIRMADO: 0, quimica.SOLO_LOTUS: 1, quimica.POSIBLE_ERROR: 2}
        filas = [["Compuesto", "Fórmula", "Familia química", "Verificación", "Papers"]]
        for c in sorted(compuestos, key=lambda c: (orden.get(c.get("verificacion"), 3), c.get("familia", ""),
                                                   -len(c.get("pmids_confirmacion") or []))):
            filas.append([formato.nombre_compuesto(c["nombre"], c.get("nombre_en")),
                          quimica.a_subindice(c.get("formula") or ""), c.get("familia"),
                          c.get("verificacion"), len(c.get("pmids_confirmacion") or [])])
        pdf.tabla(filas, (52, 24, 42, 42, 14), tam=7.5)
    else:
        pdf.parrafo("Wikidata / LOTUS no reporta compuestos para esta especie.")
    _composicion_origen(pdf, f)

    # 4. Estructura del principio activo
    pdf.seccion("4. Estructura del principio activo prioritario")
    p = f.get("principio") or {}
    pc = p.get("pubchem") or {}
    if not p.get("nombre"):
        pdf.parrafo(p.get("aviso") or "No se pudo determinar un principio activo confirmado en papers.")
    else:
        pdf.mixto([(formato.nombre_compuesto(p["nombre"], p.get("nombre_ingles")), "B"), (f" ({p.get('nombre_ingles')})" if p.get("nombre_ingles") else "", ""),
                   (f"  ·  {'Reportado en esta planta (LOTUS)' if p.get('en_lotus') else 'No confirmado en LOTUS'}", ""),
                   (f"  ·  {p.get('verificacion', '')}", "")], tam=10)
        if p.get("motivo"):
            pdf.parrafo(p["motivo"], tam=9)
        if p.get("pmids"):
            pdf.parrafo("Mencionado en: " + _pmids_texto(p["pmids"][:8]), tam=8.5, color=GRIS)
        if pc:
            filas = [["Propiedad", "Valor"],
                     ["Fórmula molecular", quimica.a_subindice(pc.get("formula") or "")],
                     ["Peso molecular", f"{pc.get('peso_molecular')} g/mol"],
                     ["Masa exacta", f"{pc.get('masa_exacta')} Da"], ["XLogP", pc.get("xlogp")],
                     ["TPSA", f"{pc.get('tpsa')} Å²"], ["Donadores de H", pc.get("donadores_h")],
                     ["Aceptores de H", pc.get("aceptores_h")], ["Enlaces rotables", pc.get("enlaces_rotables")],
                     ["PubChem CID", pc.get("cid")]]
            lip = pc.get("lipinski") or {}
            if lip:
                filas.append(["Regla de Lipinski", f"{'Cumple' if lip.get('cumple') else 'No cumple'} "
                                                   f"({lip.get('violaciones')} {'violación' if lip.get('violaciones') == 1 else 'violaciones'})"])
            alto_bloque = max(60, len(filas) * 7.4 + 6)
            if pdf.get_y() + 2 + alto_bloque > pdf.page_break_trigger:
                pdf.add_page()
            y = pdf.get_y() + 2
            try:
                img = io.BytesIO(quimica.imagen_2d_sin_fondo(pc["cid"]))
            except (http.ErrorFuente, KeyError, OSError):
                img = None
            if img:
                try:
                    pdf.image(img, x=pdf.l_margin, y=y + 4, w=58, h=58, keep_aspect_ratio=True)
                except Exception:
                    pass
            pdf.set_y(y)
            pdf.tabla(filas, (45, 60), ancho_total=105, alinear="RIGHT")
            pdf.set_y(max(pdf.get_y(), y + 64))
            if pc.get("iupac"):
                pdf.mixto([("IUPAC: ", "B"), (pc["iupac"], "")], tam=8.5)
            if pc.get("smiles"):
                pdf.mixto([("SMILES: ", "B"), (pc["smiles"], "mono")], tam=8.5)

    pdf.seccion("5. Propiedades curativas con respaldo científico")
    if ia.get("evaluacion_evidencia"):
        pdf.parrafo(ia["evaluacion_evidencia"], tam=9, estilo="I")
        pdf.ln(1)
    for pr in ia.get("propiedades") or []:
        pdf.mixto([(f"{pr.get('propiedad')}", "B"), (f"  ·  {pr.get('tipo_estudio', '')}", "")], tam=9.5)
        pdf.parrafo(pr.get("descripcion"), tam=9)
        if pr.get("fragmento"):
            pdf.parrafo(f"«{pr['fragmento']}» — {pr.get('fragmento_es', '')}", tam=8, estilo="I", color=GRIS)
        refs = {**(f.get("referencias") or {}), **{a["pmid"]: a for a in (f.get("papers") or {}).get("articulos", [])
                                                    if a.get("pmid")}}
        for pm in pr.get("pmids") or []:
            if pm in refs:
                pdf.parrafo(f"{pubmed.cita_vancouver(refs[pm])} [{refs[pm].get('cuartil') or 'Sin cuartil'}; "
                            f"{', '.join(refs[pm].get('bases') or [])}]", tam=7.5, color=GRIS, alto=3.8)
            else:
                pdf.parrafo("Respaldo: " + _pmids_texto([pm]), tam=8, color=GRIS)
        pdf.ln(1)
    if f.get("sin_evidencia"):
        pdf.parrafo("No se encontró evidencia en los papers que cumplen los criterios que respalde "
                    "propiedades curativas de esta planta.", estilo="B")
    if f.get("ia_descartadas"):
        pdf.parrafo(f"La IA propuso {len(f['ia_descartadas'])} afirmaciones sin respaldo y fueron descartadas.",
                    tam=8.5, color=COLOR_NIVEL["Media"])
    if cat.get("uso_tradicional"):
        pdf.mixto([("Uso tradicional: ", "B"), (cat["uso_tradicional"], "")], tam=9)
        pdf.mixto([("Cita del libro: ", "B"), (catalogo.cita_libro(cat), "")], tam=8.5)
    if ia.get("precauciones"):
        pdf.subtitulo("Precauciones")
        for pr in ia["precauciones"]:
            extra = f" ({_pmids_texto(pr.get('pmids'))})" if pr.get("pmids") else ""
            pdf.parrafo(f"• {pr.get('texto')}{extra}", tam=9)
    pdf.ln(1)
    pdf.parrafo(AVISO, tam=9, estilo="B", color=AZUL)

    pdf.seccion("6. Evidencia científica")
    papers = f.get("papers") or {}
    n = len(papers.get("articulos") or [])
    _criterios_pdf(pdf, f.get("criterios"))
    mostrados = "Se muestra el más pertinente" if n == 1 else f"Se muestran los {n} más pertinentes"
    pdf.parrafo(f"{mostrados}. Corpus analizado: {f.get('corpus_total', 0)} papers que cumplen los criterios.",
                tam=9)
    resumenes = f.get("resumenes_es") or {}
    for i, a in enumerate(papers.get("articulos") or [], 1):
        if pdf.get_y() > pdf.h - 45:
            pdf.add_page()
        pdf.ln(1.5)
        pdf.parrafo(f"[{i}] {a.get('titulo')}", tam=9.5, estilo="B")
        pdf.parrafo(f"{a.get('revista_abrev') or a.get('revista')} · {a.get('anio')} · {a.get('tipo_estudio')} · "
                    f"{'PMID ' + a['pmid'] if a.get('pmid') else ''} · {a.get('cuartil') or 'Sin cuartil'} · "
                    f"{', '.join(a.get('bases') or [])}", tam=8.5, color=GRIS)
        pdf.parrafo(f"Nivel de evidencia: {a.get('nivel_evidencia')}", tam=8.5, estilo="B",
                    color=COLOR_NIVEL.get(a.get("nivel_evidencia"), GRIS))
        if a.get("termino_alternativo"):
            pdf.parrafo(f"Encontrado por término alternativo: {a['termino_alternativo']}", tam=8,
                        color=COLOR_NIVEL["Media"])
        if resumenes.get(a.get("pmid")):
            pdf.parrafo(resumenes[a["pmid"]], tam=9)


def _criterios_pdf(pdf: Informe, c: dict | None):
    # Recuadro «Criterios de búsqueda»
    lineas = criterios.lineas(c)
    if lineas:
        pdf.subtitulo("Criterios de búsqueda")
        for x in lineas[:3] + lineas[4:]:
            pdf.parrafo(x, tam=8.5, color=GRIS)
        pdf.parrafo("Consulta: " + (c.get("consulta") or ""), tam=7, color=GRIS, alto=3.6)


def _composicion_origen(pdf: Informe, f: dict):
    co = f.get("composicion_origen") or {}
    pdf.subtitulo("Composición según el lugar de origen")
    muestras = co.get("muestras") or []
    if not muestras:
        pdf.parrafo("No se encontraron estudios que reporten la composición por región de origen.", tam=9)
        return
    en = (f.get("principio") or {}).get("nombre_ingles") or ""
    filas = [["Origen", "Muestra / extracción", "Técnica / equipo", "Compuestos mayoritarios (%)", "Referencia"]]
    for m in muestras:
        comp = "; ".join(f"{c['nombre']} {c['porcentaje']}" for c in m["compuestos"][:4])
        filas.append([composicion.origen_texto(m), f"{m['tipo_muestra']} {m['metodo_extraccion']}".strip() or "—",
                      f"{m['tecnica_analitica']} {m['equipo']}".strip() or "—", comp,
                      f"PMID {m['pmid']} · {m['cuartil'] or 'Sin cuartil'}"])
    pdf.tabla(filas, (30, 32, 30, 48, 34), tam=7)
    res = composicion.resumen(muestras, en) if en else {}
    if res.get("terpenos_por_departamento"):
        pdf.parrafo("Terpenos y terpenoides por departamento (% promedio): " + "; ".join(
            f"{d} {v}" for d, v in sorted(res["terpenos_por_departamento"].items(), key=lambda x: -x[1])), tam=8.5)


def _referencias(pdf: Informe, f: dict):
    pdf.add_page()
    pdf.seccion("Referencias (Vancouver)")
    articulos = (f.get("papers") or {}).get("articulos") or []
    for i, a in enumerate(articulos, 1):
        pdf.parrafo(f"{i}. {pubmed.cita_vancouver(a)}", tam=8.5, alto=4.4)
        pdf.ln(1)
    # PMID citados por la IA que no están entre los papers mostrados
    mostrados = {a.get("pmid") for a in articulos}
    ia = f.get("ia") or {}
    citados = []
    for seccion in ("propiedades", "precauciones"):
        for item in ia.get(seccion) or []:
            citados += [p for p in item.get("pmids") or [] if p not in mostrados and p not in citados]
    if citados:
        pdf.subtitulo("Otros papers citados en la ficha")
        for p in citados:
            pdf.parrafo(f"PMID {p}. Disponible en: https://pubmed.ncbi.nlm.nih.gov/{p}/", tam=8.5, alto=4.4)
    pdf.subtitulo("Fuentes de datos")
    for fuente in ("GBIF — Global Biodiversity Information Facility (taxonomía y registros). https://www.gbif.org",
                   "iNaturalist (fotografías con licencia Creative Commons). https://www.inaturalist.org",
                   "Wikidata / LOTUS (compuestos reportados en la especie). https://www.wikidata.org",
                   "PubChem, NCBI (propiedades y estructuras). https://pubchem.ncbi.nlm.nih.gov",
                   "PubMed, NCBI (literatura científica). https://pubmed.ncbi.nlm.nih.gov",
                   "ScienceDirect (Elsevier) y Web of Science (Clarivate). Cuartiles: SCImago Journal Rank.",
                   f"Libro: {catalogo.nombre_libro()}."):
        pdf.parrafo(f"• {fuente}", tam=8.5, alto=4.4)


def generar_pdf(f: dict) -> bytes:
    pdf = Informe(f"Ficha técnica: {f['nombre_cientifico']}")
    pdf.binomios = formato.binomios_ficha(f)
    _portada(pdf, f)
    _ficha_tecnica(pdf, f)
    _referencias(pdf, f)
    return bytes(pdf.output())


def _banda_portada(pdf: Informe, etiqueta: str):
    pdf.add_page()
    pdf.set_fill_color(*AZUL)
    pdf.rect(0, 0, pdf.w, 34, style="F")
    pdf.set_fill_color(*PETROLEO)
    pdf.rect(0, 34, pdf.w, 1.6, style="F")
    pdf.set_xy(18, 10)
    pdf.set_font("plex", "B", 17)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(0, 8, config.SISTEMA, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("plex", "", 9.5)
    pdf.set_text_color(201, 214, 223)
    pdf.cell(0, 6, config.SUBTITULO, new_x="LMARGIN", new_y="NEXT")
    pdf.set_y(46)
    pdf.set_font("plex", "", 9)
    pdf.set_text_color(*PETROLEO)
    pdf.cell(0, 5, etiqueta, new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(*TEXTO)


def _recuadros(pdf: Informe, indicadores: list[tuple]):
    ancho = (pdf.w - 36 - (len(indicadores) - 1) * 3) / len(indicadores)
    y = pdf.get_y()
    for i, (etiqueta, valor) in enumerate(indicadores):
        x = pdf.l_margin + i * (ancho + 3)
        pdf.set_fill_color(*PANEL)
        pdf.set_draw_color(213, 220, 226)
        pdf.rect(x, y, ancho, 18, style="DF")
        pdf.set_xy(x + 2, y + 2)
        pdf.set_font("plex", "", 7.5)
        pdf.set_text_color(*GRIS)
        pdf.cell(ancho - 4, 4, etiqueta)
        pdf.set_xy(x + 2, y + 8)
        pdf.set_font("plex", "B", 11.5)
        pdf.set_text_color(*AZUL)
        pdf.cell(ancho - 4, 7, str(valor))
    pdf.set_text_color(*TEXTO)
    pdf.set_y(y + 23)


def generar_pdf_enfermedad(r: dict) -> bytes:
    e, ia = r["enfermedad"], r.get("ia") or {}
    ranking = r.get("ranking") or []
    pdf = Informe(f"Enfermedad: {e['nombre']}")
    pdf.binomios = [p["nombre_cientifico"] for p in ranking]
    _banda_portada(pdf, "INFORME POR ENFERMEDAD")
    pdf.set_font("plex", "B", 24)
    pdf.multi_cell(0, 11, catalogo.etiqueta_enfermedad(e), new_x="LMARGIN", new_y="NEXT")
    pdf.parrafo(catalogo.fuente_enfermedad(e, r["libro"]), tam=9.5, color=GRIS)
    pdf.ln(2)
    con_evidencia = [p for p in ranking if p["papers"]]
    niveles = sorted((p["mejor_nivel"] for p in con_evidencia), key=lambda n: ORDEN_NIVEL.get(n, 9))
    _recuadros(pdf, [("Plantas evaluadas", len(ranking)), ("Con evidencia", len(con_evidencia)),
                     ("Papers (criterios)", sum(p["papers"] for p in ranking)),
                     ("Evidencia máx.", niveles[0] if niveles else "Sin datos")])
    if ia.get("resumen"):
        pdf.subtitulo("Resumen")
        pdf.parrafo(ia["resumen"])
    pdf.set_y(max(pdf.get_y() + 4, pdf.h - 50))
    pdf.set_draw_color(213, 220, 226)
    pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
    pdf.ln(2)
    pdf.set_font("plex", "", 8.5)
    pdf.set_text_color(*GRIS)
    pdf.multi_cell(0, 4.4, f"Generado el {cache.fecha_legible(r.get('generado'))}. {config.ETIQUETA_IA}.",
                   new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(*TEXTO)

    pdf.add_page()
    pdf.seccion("1. Ranking de plantas por evidencia")
    _criterios_pdf(pdf, r.get("criterios"))
    if ranking:
        filas = [["#", "Planta", "Papers", "Mejor nivel", "Región"]]
        for i, p in enumerate(ranking, 1):
            filas.append([i, f"{p['nombre_comun']} (__{p['nombre_cientifico']}__)", p["papers"],
                          p["mejor_nivel"], p["region"]])
        pdf.tabla(filas, (8, 70, 18, 28, 50), markdown=True)
        if ia.get("ranking"):
            pdf.subtitulo("Justificación del ranking")
            for i, x in enumerate_just(r):
                pdf.parrafo(f"{i}. {x.get('planta')}: {x.get('justificacion')}", tam=9)
                pdf.parrafo(_pmids_texto(x.get("pmids")), tam=8, color=GRIS)
    else:
        pdf.parrafo("Ninguna planta del catálogo está asociada a esta enfermedad.")

    pdf.seccion("2. Plan de acción educativo")
    if ia.get("plan_accion"):
        for p in ia["plan_accion"]:
            pdf.parrafo(f"{p['paso']}. {p.get('accion')}", tam=9.5)
            if p.get("pmids"):
                pdf.parrafo("Respaldo: " + _pmids_texto(p["pmids"]), tam=8, color=GRIS)
    else:
        pdf.parrafo("1. Evaluación médica: acudir a un profesional de salud para el diagnóstico.", tam=9.5)
    if e.get("senales_alarma"):
        pdf.subtitulo("Señales de alarma: acudir al médico")
        for s_ in e["senales_alarma"]:
            pdf.parrafo(f"• {s_}", tam=9)
    if ia.get("precauciones"):
        pdf.subtitulo("Precauciones")
        for pc in ia["precauciones"]:
            pdf.parrafo(f"• {pc.get('texto')} {_pmids_texto(pc.get('pmids'))}", tam=9)
    if r.get("ia_descartadas"):
        pdf.parrafo(f"La IA propuso {len(r['ia_descartadas'])} afirmaciones sin respaldo y fueron descartadas.",
                    tam=8.5, color=COLOR_NIVEL["Media"])
    pdf.parrafo(AVISO, tam=9.5, estilo="B")

    otras = (r.get("otras") or {}).get("articulos") or []
    pdf.seccion("3. Otras plantas peruanas, andinas o amazónicas estudiadas")
    if otras:
        for a in otras:
            pdf.parrafo(a.get("titulo"), tam=9, estilo="B")
            pdf.parrafo(f"{a.get('revista_abrev') or a.get('revista')} · {a.get('anio')} · "
                        f"{a.get('tipo_estudio')} · evidencia {a.get('nivel_evidencia', '').lower()} · "
                        f"{a.get('cuartil') or 'Sin cuartil'} · {'PMID ' + a['pmid'] if a.get('pmid') else a.get('doi', '')}",
                        tam=8, color=GRIS)
    else:
        pdf.parrafo("Sin papers adicionales que cumplan los criterios.")

    pdf.add_page()
    pdf.seccion("Referencias (Vancouver)")
    vistos = set()
    for a in [a for p in ranking for a in p["articulos"]] + otras:
        if (a.get("pmid") or a.get("doi")) not in vistos:
            vistos.add(a.get("pmid") or a.get("doi"))
            pdf.parrafo(f"{len(vistos)}. {pubmed.cita_vancouver(a)}", tam=8.5, alto=4.4)
            pdf.ln(1)
    pdf.subtitulo("Fuentes de datos")
    for fuente in ("PubMed, NCBI (literatura científica). https://pubmed.ncbi.nlm.nih.gov",
                   "ScienceDirect (Elsevier) y Web of Science (Clarivate). Cuartiles: SCImago Journal Rank.",
                   f"Libro: {r['libro']}, capítulo 13.",
                   "Catálogo de plantas medicinales del Perú."):
        pdf.parrafo(f"• {fuente}", tam=8.5, alto=4.4)
    return bytes(pdf.output())
