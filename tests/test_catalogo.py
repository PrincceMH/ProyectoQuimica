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
    assert sum(1 for t in temas if t["codigo"]) == 63 and len(temas) == 81
    assert catalogo.etiqueta_enfermedad(catalogo.enfermedad("diabetes")) == "13.23 Diabetes tipo 2"
    assert catalogo.etiqueta_enfermedad(catalogo.enfermedad("covid19")) == "COVID-19"
    assert all(t["consulta_pubmed"] and t["sistema"] and t["terminos_libres"] for t in temas)
    assert {"Respiratorio", "Digestivo", "Metabólico", "Cardiovascular", "Renal y urinario",
            "Dolor e inflamación", "Piel", "Mental y sueño", "Otros"} <= set(catalogo.sistemas())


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
