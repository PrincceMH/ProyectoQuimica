"""Criterios de calidad: cuartil SJR por ISSN, antigüedad, bases bibliográficas y duplicados por DOI."""
import datetime as dt

import pytest

import config
from fuentes import bases, http, pubmed, sjr
from servicios import criterios
from tests.conftest import RespuestaFalsa

HOY = dt.date.today().year


@pytest.fixture
def tabla_sjr(monkeypatch, tmp_path):
    archivo = tmp_path / "sjr.csv"
    archivo.write_text(
        "Rank;Sourceid;Title;Type;Issn;SJR;SJR Best Quartile\n"
        '1;1;Revista Uno;journal;"15424863, 00079235";5,1;Q1\n'
        '2;2;Revista Dos;journal;"12345678";1,2;Q2\n'
        '3;3;Revista Tres;journal;"87654321";0,6;Q3\n'
        '4;4;Revista Cuatro;journal;"11112222";0,2;Q4\n', encoding="utf-8")
    monkeypatch.setattr(sjr, "ARCHIVO", archivo)
    sjr.recargar()
    yield
    sjr.recargar()


def paper(pmid, issn, anio=HOY - 1, doi="", titulo="Minthostachys mollis estudio"):
    return {"pmid": pmid, "titulo": titulo, "anio": anio, "issn": issn, "doi": doi, "nivel_evidencia": "Baja",
            "tipo_estudio": "In vitro / in silico", "resumen": "", "bases": ["PubMed"], "autores": []}


def test_cuartil_por_issn_impreso_o_electronico(tabla_sjr):
    assert sjr.disponible()
    assert sjr.cuartil(["1542-4863"]) == "Q1" and sjr.cuartil(["0007-9235"]) == "Q1"
    assert sjr.cuartil(["0000-0000", "1234-5678"]) == "Q2"
    assert sjr.cuartil(["9999-9999"]) == "Sin cuartil" and sjr.cuartil([]) == "Sin cuartil"


def test_sin_archivo_sjr_no_hay_cuartiles(monkeypatch, tmp_path):
    monkeypatch.setattr(sjr, "ARCHIVO", tmp_path / "no_existe.csv")
    sjr.recargar()
    assert not sjr.disponible() and sjr.cuartil(["1542-4863"]) == "Sin cuartil"


def test_pagina_de_verificacion_no_se_toma_como_lista(monkeypatch, tmp_path):
    archivo = tmp_path / "sjr.csv"
    archivo.write_text("<!DOCTYPE html><html>Just a moment...</html>", encoding="utf-8")
    monkeypatch.setattr(sjr, "ARCHIVO", archivo)
    sjr.recargar()
    assert not sjr.disponible()


def test_filtro_de_cuartil_y_antiguedad(tabla_sjr):
    papers = criterios.preparar([paper("1", ["1542-4863"]), paper("2", ["1234-5678"]), paper("3", ["8765-4321"]),
                                 paper("4", ["1111-2222"]), paper("5", ["1542-4863"], anio=HOY - 9)],
                                fallback_crossref=False)
    q13 = [a["pmid"] for a in criterios.filtrar(papers, 7, config.CUARTILES_FICHA)]
    q12 = [a["pmid"] for a in criterios.filtrar(papers, 7, config.CUARTILES_ENFERMEDAD)]
    assert q13 == ["1", "2", "3"] and q12 == ["1", "2"]
    assert "4" not in q13 and "5" not in q13


def test_q4_y_sin_cuartil_se_excluyen_en_la_ficha(tabla_sjr):
    papers = criterios.preparar([paper("1", ["1111-2222"]), paper("2", ["9999-9999"])], fallback_crossref=False)
    assert criterios.filtrar(papers, 7, config.CUARTILES_FICHA) == []


def test_duplicados_por_doi_y_sellos_de_origen():
    pm = [paper("1", ["1542-4863"], doi="10.1016/j.x.2024.01.001")]
    otras = [bases._paper(titulo="x", doi="10.1016/J.X.2024.01.001", bases=[bases.WOS], url_wos="https://wos/1"),
             bases._paper(titulo="y", doi="10.1000/otro", bases=[bases.SCIENCEDIRECT])]
    unidos = bases.marcar_origen(bases.fusionar(pm, otras))
    assert len(unidos) == 2
    primero = unidos[0]
    # El DOI 10.1016/ no basta para sellar ScienceDirect: solo cuenta lo que devolvió cada base
    assert set(primero["bases"]) == {"PubMed", "Web of Science"} and primero["url_wos"]
    assert primero["wos"] == "verificado" and primero["sciencedirect"] == "sin verificar"
    assert unidos[1]["sciencedirect"] == "verificado"


def test_sellos_sin_claves(monkeypatch):
    monkeypatch.setattr(config, "ajustes", lambda: {"ELSEVIER_API_KEY": "", "WOS_API_KEY": ""})
    assert bases.estado() == {"PubMed": "Activa", "ScienceDirect": "Sin clave", "Web of Science": "Sin clave"}
    a = bases.marcar_origen([paper("1", [], doi="10.1016/j.x.2024.01.001"), paper("2", [], doi="10.1002/x")])
    assert a[0]["bases"] == ["PubMed"] and not a[0].get("url_sciencedirect")
    assert a[0]["url_doi"] == "https://doi.org/10.1016/j.x.2024.01.001"
    assert a[1]["bases"] == ["PubMed"] and a[1]["wos"] == "sin verificar"


def test_conectores_sin_clave_no_hacen_peticiones(monkeypatch):
    monkeypatch.setattr(config, "ajustes", lambda: {"ELSEVIER_API_KEY": "", "WOS_API_KEY": ""})
    assert bases.buscar_sciencedirect("x", 2019, 2026) == [] and bases.buscar_wos("x", 2019, 2026) == []


def test_conectores_con_clave_leen_la_respuesta(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ajustes", lambda: {"ELSEVIER_API_KEY": "k", "WOS_API_KEY": "k"})
    monkeypatch.setattr(bases, "CACHE", tmp_path)
    llamadas = []

    def pedir(metodo, url, **kw):
        llamadas.append(metodo)
        if metodo == "PUT":
            return RespuestaFalsa(200, {"results": [
                {"doi": "10.1016/a", "title": "T1", "authors": [{"name": "A B"}], "sourceTitle": "J",
                 "publicationDate": "2024-05-01", "uri": "https://sd/1"}]})
        return RespuestaFalsa(200, {"hits": [
            {"title": "T2", "source": {"sourceTitle": "J2", "publishYear": 2023}, "identifiers": {
                "doi": "10.1/b", "issn": "1234-5678"}, "links": {"record": "https://wos/2"}}]})

    monkeypatch.setattr(http, "pedir", pedir)
    sd = bases.buscar_sciencedirect("x", 2019, 2026)
    assert sd[0]["doi"] == "10.1016/a" and sd[0]["anio"] == 2024 and sd[0]["bases"] == ["ScienceDirect"]
    llamadas.clear()
    w = bases.buscar_wos("x", 2019, 2026)
    assert w[0]["issn"] == ["1234-5678"] and w[0]["url_wos"] == "https://wos/2"
    bases.buscar_wos("x", 2019, 2026)  # la segunda vez sale de la caché (límite de 50 consultas por día)
    assert len(llamadas) == 1


def test_buscar_evidencia_aplica_los_filtros_y_cuenta_etapas(tabla_sjr, monkeypatch):
    monkeypatch.setattr(pubmed, "contar", lambda q, *a: 50)
    monkeypatch.setattr(pubmed, "buscar_candidatos", lambda q, desde, maximo=100: (
        30, [paper("1", ["1542-4863"]), paper("2", ["9999-9999"]), paper("3", ["8765-4321"])]))
    r = criterios.buscar_evidencia("Minthostachys mollis", [], None, "", 7, config.CUARTILES_ENFERMEDAD, 5)
    assert [a["pmid"] for a in r["articulos"]] == ["1"]
    c = r["criterios"]
    assert (c["encontrados"], c["revisados"], c["cumplen"]) == (30, 3, 1) and c["etapas"][-1][1] == 1
    assert c["anio_desde"] == HOY - 7 and c["cuartiles"] == ["Q1", "Q2"] and c["sjr_disponible"]
    assert "Sin publicaciones" not in " ".join(criterios.lineas(c))


def test_ninguno_cumple_no_relaja_los_filtros(tabla_sjr, monkeypatch):
    monkeypatch.setattr(pubmed, "contar", lambda q, *a: 5)
    monkeypatch.setattr(pubmed, "buscar_candidatos", lambda q, desde, maximo=100: (2, [paper("1", ["9999-9999"])]))
    r = criterios.buscar_evidencia("Planta x", [], None, "", 7, config.CUARTILES_FICHA, 5)
    assert r["articulos"] == [] and r["criterios"]["cumplen"] == 0
    assert f"Sin publicaciones que cumplan los criterios (Q1-Q3, {HOY - 7}-{HOY})" in criterios.lineas(r["criterios"])
