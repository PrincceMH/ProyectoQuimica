"""Composición por origen: cada dato debe estar respaldado por una frase textual del paper; las comparaciones
solo se hacen entre grupos comparables (unidad, tipo de muestra y método)."""
import json

from fuentes import bases, pubmed
from servicios import composicion, criterios, ficha

TEXTO = ("Essential oil of Minthostachys mollis collected in Cusco, Peru (3400 m a.s.l.) was obtained by "
         "hydrodistillation using a Clevenger apparatus. The oil was analyzed by GC-MS (Agilent 7890B). "
         "Pulegone (62.4%) and menthone (21.3%) were the major compounds.")
TEXTOS = {"111": TEXTO}


def muestra(**cambios):
    m = {"pmid": "111", "lugar_colecta": {"pais": "Peru", "departamento": "Cusco", "localidad": "", "altitud": "3400 m"},
         "frase_lugar": "Essential oil of Minthostachys mollis collected in Cusco, Peru (3400 m a.s.l.)",
         "parte_planta": "hojas", "tipo_muestra": "aceite esencial", "metodo_extraccion": "hidrodestilación Clevenger",
         "rendimiento_pct": None, "frase_metodo": "obtained by hydrodistillation using a Clevenger apparatus",
         "tecnica_analitica": "GC-MS", "equipo": "Agilent 7890B",
         "frase_equipo": "The oil was analyzed by GC-MS (Agilent 7890B)",
         "compuestos": [{"nombre": "Pulegone", "porcentaje": 62.4, "frase": "Pulegone (62.4%) and menthone (21.3%)"},
                        {"nombre": "Menthone", "porcentaje": 21.3, "frase": "Pulegone (62.4%) and menthone (21.3%)"}]}
    m.update(cambios)
    return m


ARTICULOS = {"111": {"doi": "10.1/x", "revista_abrev": "J Ess Oil", "anio": 2022, "cuartil": "Q2"}}


def test_datos_con_frase_textual_se_conservan():
    r = composicion.verificar_muestras({"muestras": [muestra()]}, TEXTOS, ARTICULOS)
    assert len(r) == 1
    m = r[0]
    assert m["metodo_extraccion"] == "hidrodestilación Clevenger" and m["equipo"] == "Agilent 7890B"
    assert m["lugar"]["departamento"] == "Cusco" and m["cuartil"] == "Q2" and m["revista"] == "J Ess Oil"
    assert [c["nombre"] for c in m["compuestos"]] == ["Pulegone", "Menthone"]
    assert all(c["terpenoide"] for c in m["compuestos"]) and composicion.terpenos_total(m) == 83.7


def test_compuesto_con_numero_que_no_esta_en_la_frase_se_descarta():
    m = muestra(compuestos=[{"nombre": "Pulegone", "porcentaje": 70.0, "frase": "Pulegone (62.4%) and menthone (21.3%)"},
                            {"nombre": "Menthone", "porcentaje": 21.3, "frase": "Pulegone (62.4%) and menthone (21.3%)"}])
    r = composicion.verificar_muestras({"muestras": [m]}, TEXTOS, ARTICULOS)
    assert [c["nombre"] for c in r[0]["compuestos"]] == ["Menthone"]


def test_frase_inventada_descarta_el_compuesto_y_la_muestra():
    m = muestra(compuestos=[{"nombre": "Limonene", "porcentaje": 9.9, "frase": "Limonene (9.9%) was abundant"}])
    assert composicion.verificar_muestras({"muestras": [m]}, TEXTOS, ARTICULOS) == []


def test_lugar_y_equipo_sin_frase_textual_se_borran():
    m = muestra(frase_lugar="Collected in Arequipa", frase_equipo="Analyzed with Shimadzu QP2010")
    r = composicion.verificar_muestras({"muestras": [m]}, TEXTOS, ARTICULOS)[0]
    assert set(r["lugar"].values()) == {""}
    assert r["equipo"] == "" and r["tecnica_analitica"] == ""
    assert r["metodo_extraccion"] == "hidrodestilación Clevenger"


def test_pmid_que_no_se_entrego_se_ignora():
    assert composicion.verificar_muestras({"muestras": [muestra(pmid="999")]}, TEXTOS, ARTICULOS) == []


def test_terpenoides_y_contenido_del_principio():
    r = composicion.verificar_muestras({"muestras": [muestra()]}, TEXTOS, ARTICULOS)
    assert composicion.contenido_principio(r[0], "pulegone") == 62.4
    assert composicion.es_terpenoide("beta-caryophyllene") and not composicion.es_terpenoide("eugenol methyl ether")


def test_fragmento_de_propiedad_debe_estar_en_el_abstract():
    articulos = {"1": {"resumen": "The extract showed strong antioxidant activity in DPPH assays."}}
    ia = {"propiedades": [
        {"propiedad": "A", "pmids": ["1"], "fragmento": "strong antioxidant activity in DPPH", "fragmento_es": "x"},
        {"propiedad": "B", "pmids": ["1"], "fragmento": "cures cancer in humans", "fragmento_es": "y"}]}
    ficha.verificar_fragmentos(ia, articulos)
    assert ia["propiedades"][0]["fragmento"] and "fragmento" not in ia["propiedades"][1]


def test_candidatos_excluyen_revisiones_y_sin_composicion():
    arts = [{"pmid": "1", "titulo": "Essential oil composition of X", "resumen": "", "tipo_estudio": "Fitoquímico / otro"},
            {"pmid": "2", "titulo": "Review of essential oil composition", "resumen": "",
             "tipo_estudio": "Revisión narrativa"},
            {"pmid": "3", "titulo": "Clinical trial of X", "resumen": "", "tipo_estudio": "Estudio en humanos"}]
    assert [a["pmid"] for a in composicion.candidatos(arts)] == ["1"]


# --- Verificación extendida ---
TEXTO2 = ("Leaves from Huancayo, Junin, Peru were macerated in ethanol 70% for 48 h at 25 °C. "
          "The yield was 4.2% (w/w). Quercetin content was 3.1 mg/g by HPLC-DAD (Shimadzu LC-20AT). "
          "Plants grown at higher altitude showed higher phenolic content.")


def muestra2(**cambios):
    m = {"pmid": "222", "lugar_colecta": {"pais": "Peru", "departamento": "Junin", "provincia": "Huancayo",
                                          "distrito": "", "localidad": "", "altitud": ""},
         "frase_lugar": "Leaves from Huancayo, Junin, Peru", "parte_planta": "hojas", "tipo_muestra": "extracto etanólico",
         "solvente": "ethanol", "concentracion_solvente": "70%",
         "frase_muestra": "macerated in ethanol 70% for 48 h at 25 °C",
         "metodo_extraccion": "maceración", "metodo_texto": "macerated", "temperatura": "25 °C", "tiempo": "48 h",
         "frase_metodo": "macerated in ethanol 70% for 48 h at 25 °C", "rendimiento": 4.2,
         "unidad_rendimiento": "% (w/w)", "frase_rendimiento": "The yield was 4.2% (w/w)",
         "tecnica_identificacion": "HPLC-DAD", "tecnica_cuantificacion": "HPLC-DAD", "instrumento": "",
         "equipo": "Shimadzu LC-20AT", "frase_equipo": "Quercetin content was 3.1 mg/g by HPLC-DAD (Shimadzu LC-20AT)",
         "compuestos": [{"nombre": "Quercetin", "familia": "flavonoide", "concentracion": 3.1, "unidad": "mg/g",
                         "frase": "Quercetin content was 3.1 mg/g by HPLC-DAD"}],
         "calidad": [], "factores": [{"factor": "altitud",
                                      "frase": "Plants grown at higher altitude showed higher phenolic content"}],
         "comparacion_tecnicas": []}
    m.update(cambios)
    return m


TEXTOS2 = {"111": TEXTO, "222": TEXTO2}
ARTICULOS2 = {**ARTICULOS, "222": {"doi": "", "revista": "Molecules", "anio": 2024, "cuartil": "Q1",
                                   "titulo": "T", "resumen": TEXTO2}}


def test_campos_nuevos_verificados_contra_la_frase():
    m = composicion.verificar_muestras({"muestras": [muestra2()]}, TEXTOS2, ARTICULOS2)[0]
    assert (m["solvente"], m["concentracion_solvente"], m["temperatura"], m["tiempo"]) == ("ethanol", "70%", "25 °C", "48 h")
    assert m["metodo_extraccion"] == "maceración" and m["rendimiento"] == 4.2 and m["unidad_rendimiento"] == "% (w/w)"
    assert m["tecnica_cuantificacion"] == "HPLC-DAD" and m["equipo"] == "Shimadzu LC-20AT"
    assert m["lugar"]["provincia"] == "Huancayo" and m["tipo_muestra"] == "extracto etanólico"
    c = m["compuestos"][0]
    assert (c["unidad"], c["familia"], c["origen_dato"]) == ("mg/g", "flavonoide", "resumen")
    assert m["factores"][0]["factor"] == "altitud"


def test_valores_sin_cita_se_descartan_o_quedan_no_reportados():
    m = muestra2(temperatura="80 °C", tiempo="6 h", solvente="methanol", equipo="Agilent 1260", rendimiento=9.9,
                 metodo_extraccion="soxhlet", instrumento="mass spectrometer",
                 lugar_colecta={"pais": "Peru", "departamento": "Cusco", "provincia": "", "distrito": "",
                                "localidad": "", "altitud": ""},
                 compuestos=[{"nombre": "Quercetin", "concentracion": 3.1, "unidad": "µg/mL",
                              "frase": "Quercetin content was 3.1 mg/g by HPLC-DAD"},
                             {"nombre": "Rutin", "concentracion": 1.0, "unidad": "mg/g", "frase": "Rutin was 1.0 mg/g"}],
                 calidad=[{"dimension": "pureza", "criterio": "HPLC", "resultado": "98%", "frase": "purity was 98%"}],
                 factores=[{"factor": "suelo", "frase": "soil type explains the differences"}])
    r = composicion.verificar_muestras({"muestras": [m]}, TEXTOS2, ARTICULOS2)[0]
    assert r["temperatura"] == r["tiempo"] == r["solvente"] == r["equipo"] == r["instrumento"] == ""
    assert r["rendimiento"] is None and r["metodo_extraccion"] == "" and r["lugar"]["departamento"] == ""
    assert [(c["nombre"], c["unidad"]) for c in r["compuestos"]] == [("Quercetin", "")]  # unidad sin respaldo
    assert r["calidad"] == [] and r["factores"] == []
    filas = composicion.analizar([r])["extraccion"]["filas"][0]
    assert filas["temperatura"] == filas["equipo"] == bases.NO_REPORTADO


# --- Comparabilidad ---
def _m(pmid, dep, valor, unidad="%", tipo="aceite esencial", tecnica="GC-MS", nombre="Pulegone", terp=None):
    comps = [{"nombre": nombre, "concentracion": valor, "unidad": unidad, "frase": "x"}]
    if terp:
        comps.append({"nombre": "Menthone", "concentracion": terp, "unidad": "%", "frase": "x"})
    return {"pmid": pmid, "lugar": {"pais": "Peru", "departamento": dep}, "tipo_muestra": tipo,
            "tecnica_analitica": tecnica, "compuestos": comps}


def test_grupos_comparables_no_mezclan_unidades_ni_tipos_de_muestra():
    an = composicion.analizar([_m("1", "Cusco", 30.0), _m("2", "Junin", 50.0, unidad="mg/g"),
                               _m("3", "Puno", 70.0, tipo="extracto etanólico"), _m("4", "Lima", 40.0)])
    grupos = {g["etiqueta"]: [(x["compuesto"], x["concentracion"], x["mayoritario"]) for x in g["filas"]]
              for g in an["principios"]}
    assert grupos["% · aceite esencial"] == [("Pulegone", 40.0, True), ("Pulegone", 30.0, False)]
    assert grupos["mg/g · aceite esencial"] == [("Pulegone", 50.0, True)]
    assert grupos["% · extracto etanólico"] == [("Pulegone", 70.0, True)]


def test_departamento_destacado_solo_con_dos_comparables():
    an = composicion.analizar([_m("1", "Cusco", 62.4, terp=10), _m("2", "Junin", 40.0, terp=50)], "pulegone")
    d = an["departamentos"]
    assert d["destacado"]["departamento"] == "Cusco" and d["destacado"]["n_departamentos"] == 2 and not d["mensaje"]
    assert d["destacado_terpenos"]["departamento"] == "Junín" and d["destacado_terpenos"]["valor"] == 90.0
    assert d["mapa"] == {"Cusco": 62.4, "Junín": 40.0}


def test_sin_comparables_muestra_el_mensaje_de_evidencia_insuficiente():
    casos = [[_m("1", "Cusco", 62.4)],  # un solo departamento
             [_m("1", "Cusco", 62.4), _m("2", "Junin", 40.0, unidad="mg/g")],  # otra unidad
             [_m("1", "Cusco", 62.4), _m("2", "Junin", 40.0, tipo="extracto acuoso")],  # otro tipo de muestra
             [_m("1", "Cusco", 62.4), _m("2", "Junin", 40.0, tecnica="HPLC")],  # método incompatible
             [_m("1", "Cusco", 62.4), _m("2", "Junin", 40.0, tecnica="")]]  # método no reportado
    for muestras in casos:
        d = composicion.analizar(muestras, "pulegone")["departamentos"]
        assert d["destacado"] is None
        assert d["mensaje"] == ("No se encontró evidencia científica suficiente para determinar qué departamento "
                                "del Perú presenta la mayor concentración de este compuesto")


def test_calidad_por_dimension_y_sin_datos():
    cal = {d["clave"]: d for d in composicion.analizar([_m("1", "Cusco", 62.4), _m("2", "Junin", 40.0)],
                                                       "pulegone")["calidad"]}
    assert "Cusco" in cal["concentracion"]["conclusion"] and "criterio" in cal["concentracion"]["conclusion"]
    for clave in ("rendimiento", "pureza", "actividad_biologica", "otro"):
        assert cal[clave]["filas"] == [] and cal[clave]["mensaje"] == (
            "No se encontró evidencia científica suficiente bajo los criterios de búsqueda establecidos")
    # una sola muestra: hay dato, pero no hay «mayor» que concluir
    unica = {d["clave"]: d for d in composicion.analizar([_m("1", "Cusco", 62.4)], "pulegone")["calidad"]}
    assert unica["concentracion"]["filas"] and unica["concentracion"]["conclusion"] == ""


def test_referencias_numeradas_y_enlazadas():
    an = composicion.analizar([_m("5", "Cusco", 1.0), _m("6", "Junin", 2.0), _m("5", "Puno", 3.0)])
    assert {k: (r["n"], r["url"]) for k, r in an["referencias"].items()} == {
        "5": (1, "https://pubmed.ncbi.nlm.nih.gov/5/"), "6": (2, "https://pubmed.ncbi.nlm.nih.gov/6/")}
    assert {f["ref"] for f in an["instrumentacion"]} == {"[1]", "[2]"}


# --- Compatibilidad con cachés anteriores ---
def test_ficha_en_cache_antigua_carga_sin_campos_nuevos(ficha_muna):
    an = composicion.analizar(ficha_muna["composicion_origen"]["muestras"], "pulegone")
    m = an["muestras"][0]
    assert m["compuestos"][0]["unidad"] == "%" and m["compuestos"][0]["origen_dato"] == bases.NO_REPORTADO
    assert m["unidad_rendimiento"] == "%" and m["solvente"] == "" and m["tecnica_identificacion"] == "GC-MS"
    ins = an["instrumentacion"][0]
    assert ins["instrumento"] == bases.NO_REPORTADO and ins["marca_modelo"] == "Agilent 7890B"
    assert an["departamentos"]["destacado"] is None and an["departamentos"]["mapa"] == {"Cusco": 62.4}


def test_cache_por_paper_de_version_anterior_se_regenera(tmp_path, monkeypatch):
    monkeypatch.setattr(composicion, "CARPETA", tmp_path)
    (tmp_path / "1.json").write_text(json.dumps([{"pmid": "1"}]), encoding="utf-8")
    assert composicion._leer_cache("1") is None
    composicion._guardar_cache("1", [{"pmid": "1"}])
    assert composicion._leer_cache("1") == [{"pmid": "1"}]


# --- Búsqueda especializada por secciones ---
def test_busqueda_por_secciones_une_duplicados_y_usa_cache(monkeypatch):
    import config
    import datetime as dt
    hoy = dt.date.today().year
    monkeypatch.setattr(config, "ajustes", lambda: {"ELSEVIER_API_KEY": "", "WOS_API_KEY": ""})
    consultas = []

    def falso(q, desde, maximo=100):
        consultas.append(q)
        return 1, [{"pmid": "7", "titulo": "Essential oil", "anio": hoy, "doi": "", "issn": [], "bases": ["PubMed"],
                    "resumen": "x", "revista": ""}]

    monkeypatch.setattr(pubmed, "buscar_candidatos", falso)
    monkeypatch.setattr(criterios, "preparar", lambda ps, **k: [p.update(cuartil="Q2") or p for p in ps])
    r = criterios.buscar_secciones("Minthostachys mollis", ["Bystropogon mollis"])
    assert len(consultas) == 3 and '"essential oil"[tiab]' in consultas[0] and '"Junin"[tiab]' in consultas[2]
    assert '"GC-MS"[tiab]' in consultas[1] and '"extraction yield"[tiab]' in consultas[1]
    assert [a["pmid"] for a in r["articulos"]] == ["7"]
    assert r["articulos"][0]["secciones"] == ["composicion", "metodos", "geografia"]
    assert r["criterios"]["bases"] == ["PubMed"]
    criterios.buscar_secciones("Minthostachys mollis", ["Bystropogon mollis"])
    assert len(consultas) == 3  # segunda vez: desde la caché
