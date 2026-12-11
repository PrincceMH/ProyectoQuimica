"""Composición por origen: cada dato debe estar respaldado por una frase textual del paper."""
from servicios import composicion, ficha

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
    assert r["lugar"] == {"pais": "", "departamento": "", "localidad": "", "altitud": ""}
    assert r["equipo"] == "" and r["tecnica_analitica"] == ""
    assert r["metodo_extraccion"] == "hidrodestilación Clevenger"


def test_pmid_que_no_se_entrego_se_ignora():
    assert composicion.verificar_muestras({"muestras": [muestra(pmid="999")]}, TEXTOS, ARTICULOS) == []


def test_resumen_por_departamento_y_calidad():
    r = composicion.verificar_muestras({"muestras": [muestra()]}, TEXTOS, ARTICULOS)
    res = composicion.resumen(r, "pulegone")
    assert res["principio_por_departamento"] == {"Cusco": 62.4} and res["terpenos_por_departamento"] == {"Cusco": 83.7}
    assert res["calidad"][0]["principio"] == 62.4
    otro = muestra(lugar_colecta={"pais": "Argentina", "departamento": "", "localidad": "", "altitud": ""},
                   frase_lugar="Essential oil of Minthostachys mollis collected in Cusco, Peru (3400 m a.s.l.)")
    assert composicion.es_terpenoide("beta-caryophyllene") and not composicion.es_terpenoide("eugenol methyl ether")
    assert otro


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
