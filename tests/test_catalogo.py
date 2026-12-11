"""Integridad del CSV del catálogo y búsquedas, sin internet."""
import pandas as pd

import config
from servicios import catalogo

COLUMNAS = ["nombre_comun", "nombre_cientifico", "familia", "region_peru", "origen", "enfermedades",
            "uso_tradicional", "cita_libro", "terminos_pubmed", "foto_principal"]


def test_columnas_del_csv():
    crudo = pd.read_csv(config.DATA / "plantas_peru.csv", dtype=str, keep_default_na=False)
    assert list(crudo.columns) == COLUMNAS


def test_hay_50_plantas_sin_repetir():
    df = catalogo.cargar_plantas()
    assert len(df) == 50
    assert catalogo.plantas_repetidas() == []


def test_campos_obligatorios_y_origen():
    df = catalogo.cargar_plantas()
    for col in ("nombre_comun", "nombre_cientifico", "familia", "region_peru", "origen", "enfermedades"):
        assert (df[col] != "").all(), f"columna vacía: {col}"
    assert set(df["origen"]) == {"Nativa", "Introducida"}


def test_todas_las_enfermedades_del_csv_existen_en_el_libro():
    claves = {e["clave"] for e in catalogo.cargar_enfermedades()}
    usadas = {e for lista in catalogo.cargar_plantas()["lista_enfermedades"] for e in lista}
    assert usadas <= claves


def test_temas_del_libro_y_temas_agregados():
    temas = catalogo.cargar_enfermedades()
    assert sum(1 for t in temas if t["codigo"]) == 63 and len(temas) == 87
    assert catalogo.etiqueta_enfermedad(catalogo.enfermedad("diabetes")) == "13.23 Diabetes tipo 2"
    assert catalogo.etiqueta_enfermedad(catalogo.enfermedad("covid19")) == "COVID-19"
    assert all(t["consulta_pubmed"] and t["sistema"] and t["terminos_libres"] for t in temas)
    assert {"Respiratorio", "Digestivo", "Metabólico", "Cardiovascular", "Renal y urinario",
            "Dolor e inflamación", "Piel", "Mental y sueño", "Otros"} <= set(catalogo.sistemas())


def test_categorias_del_catalogo_de_enfermedades():
    cats = catalogo.categorias()
    assert {"Metabólicas", "Cardiovasculares", "Digestivas", "Respiratorias", "Dermatológicas",
            "Inflamatorias y dolor", "Infecciosas", "Neurológicas", "Sueño y salud mental", "Hepáticas y renales",
            "Oncológicas"} <= set(cats)
    temas = catalogo.cargar_enfermedades()
    assert all(t["categoria"] in cats and t["nombre_medico"] for t in temas)
    assert len({t["clave"] for t in temas}) == len(temas)  # sin duplicados
    metabolicas = {e["clave"] for e in catalogo.enfermedades_por_categoria("Metabólicas")}
    assert {"diabetes", "obesidad", "dislipidemia"} <= metabolicas and "asma" not in metabolicas
    assert len(catalogo.enfermedades_por_categoria(None)) == len(temas)


def test_busqueda_de_enfermedad_por_nombre_cientifico_y_sin_tildes():
    claves = lambda texto, cat=None: [e["clave"] for e in catalogo.buscar_enfermedades(texto, cat)]
    assert "hipertension" in claves("hypertension") and "hipertension" in claves("HIPERTENSION")
    assert claves("migrana") == ["migrana"] and "migrana" in claves("Migraine")
    assert "artrosis" in claves("osteoartritis")  # duplicado unido como sinónimo
    assert "colon_irritable" in claves("sindrome del intestino irritable")
    assert claves("psoriasis", "Dermatológicas") == ["psoriasis"] and claves("psoriasis", "Digestivas") == []


def test_tema_agregado_evalua_plantas_de_temas_afines():
    nombres = set(catalogo.plantas_por_enfermedad("dislipidemia")["nombre_cientifico"])
    assert nombres and nombres >= set(catalogo.plantas_por_enfermedad("colesterol")["nombre_cientifico"])


def test_aviso_oncologico_solo_en_cancer():
    assert catalogo.es_oncologica(catalogo.enfermedad("cancer"))
    assert catalogo.es_oncologica({"clave": "cancer", "nombre": "Cáncer"})  # resultado guardado sin categoría
    assert not catalogo.es_oncologica(catalogo.enfermedad("diabetes"))


def test_foto_principal_son_numeros():
    for valor in catalogo.cargar_plantas()["foto_principal"]:
        assert valor == "" or valor.isdigit()
    assert catalogo.id_foto_principal({"foto_principal": "710229861"}) == 710229861
    assert catalogo.id_foto_principal({"foto_principal": ""}) is None
    assert catalogo.id_foto_principal(None) is None


def test_busqueda_sin_tildes_ni_mayusculas():
    assert catalogo.normalizar("  Muña ") == "muna"
    r = catalogo.buscar_en_catalogo("MUNA")
    assert list(r["nombre_cientifico"]) == ["Minthostachys mollis"]
    assert catalogo.buscar_en_catalogo("xyz sin resultado").empty


def test_plantas_por_enfermedad():
    nombres = set(catalogo.plantas_por_enfermedad("diabetes")["nombre_cientifico"])
    assert "Smallanthus sonchifolius" in nombres


def test_cita_pendiente_si_falta():
    assert catalogo.cita_libro({"cita_libro": ""}) == catalogo.CITA_PENDIENTE
    assert catalogo.cita_libro({"cita_libro": "Cap. 13"}) == "Cap. 13"


def test_especie_repetida_se_ignora(monkeypatch, tmp_path):
    csv = tmp_path / "plantas.csv"
    csv.write_text(",".join(COLUMNAS) + "\nMuña,Minthostachys mollis,Lamiaceae,Sierra,Nativa,resfrios,,,,\n"
                   "Otra muña,Minthostachys mollis,Lamiaceae,Sierra,Nativa,resfrios,,,,\n", encoding="utf-8")
    monkeypatch.setattr(catalogo, "RUTA_PLANTAS", csv)
    catalogo._leer_csv.cache_clear()
    try:
        assert len(catalogo.cargar_plantas()) == 1
        assert catalogo.plantas_repetidas() == ["Minthostachys mollis"]
    finally:
        monkeypatch.undo()
        catalogo._leer_csv.cache_clear()


# --- Resolución de nombres con fuentes externas caídas -------------------------
def _fuentes(monkeypatch, taxon=None, inaturalist=None, comun=None):
    """Simula GBIF/iNaturalist: cada fuente devuelve su valor o lanza ErrorFuente si es None."""
    import pytest
    from fuentes import http, taxonomia

    def responder(valor):
        def fuente(*a, **k):
            if valor is None:
                raise http.ErrorFuente("Error de red: sin conexión")
            return valor
        return fuente
    monkeypatch.setattr(taxonomia, "buscar_taxon", responder(taxon))
    monkeypatch.setattr(taxonomia, "buscar_inaturalist", responder(inaturalist))
    monkeypatch.setattr(taxonomia, "buscar_por_nombre_comun", responder(comun))
    monkeypatch.setattr(taxonomia, "registros_peru", lambda clave: 0)
    return pytest, http


def test_resolver_sin_red_avisa_el_fallo_en_vez_de_sin_resultados(monkeypatch):
    pytest, http = _fuentes(monkeypatch)
    with pytest.raises(http.ErrorFuente, match="No se pudo consultar"):
        catalogo.resolver_nombre("Zingiber oficinale")


def test_resolver_sin_coincidencias_devuelve_lista_vacia(monkeypatch):
    _fuentes(monkeypatch, taxon={"tipo_coincidencia": "NONE", "rango": ""}, inaturalist=[], comun=[])
    assert catalogo.resolver_nombre("asdfqwer") == []


def test_resolver_con_una_fuente_caida_devuelve_lo_encontrado(monkeypatch):
    _fuentes(monkeypatch, inaturalist=[{"nombre_cientifico": "Matricaria chamomilla", "nombre_comun": "Camomila"}],
             comun=[])
    r = catalogo.resolver_nombre("camomila")
    assert [c["nombre_cientifico"] for c in r] == ["Matricaria chamomilla"]


def _sin_red_externa(monkeypatch):
    from fuentes import taxonomia

    def prohibido(*a, **k):
        raise AssertionError("una coincidencia exacta del catálogo no debe consultar GBIF ni iNaturalist")
    for nombre in ("buscar_taxon", "buscar_inaturalist", "buscar_por_nombre_comun", "registros_peru"):
        monkeypatch.setattr(taxonomia, nombre, prohibido)


def test_alias_entre_parentesis_es_coincidencia_exacta_sin_red(monkeypatch):
    _sin_red_externa(monkeypatch)
    for texto, cientifico in [("kion", "Zingiber officinale"), ("Jengibre", "Zingiber officinale"),
                              ("Kion (jengibre)", "Zingiber officinale"), ("palillo", "Curcuma longa"),
                              ("CURCUMA", "Curcuma longa")]:
        r = catalogo.resolver_nombre(texto)
        assert [c["nombre_cientifico"] for c in r] == [cientifico], texto


def test_nombre_comun_exacto_sigue_sin_consultar_la_red(monkeypatch):
    _sin_red_externa(monkeypatch)
    assert [c["nombre_cientifico"] for c in catalogo.resolver_nombre("muña")] == ["Minthostachys mollis"]
    assert [c["nombre_cientifico"] for c in catalogo.resolver_nombre("Lepidium meyenii")] == ["Lepidium meyenii"]
