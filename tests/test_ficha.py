"""Ficha: indicadores, sello «Datos limitados», fotos y exportación a Markdown."""
from servicios import ficha as servicio
from servicios.ficha import datos_limitados, fotos_ordenadas, ficha_a_markdown


def test_datos_limitados_con_poca_evidencia(ficha_hercampuri):
    motivo = datos_limitados(ficha_hercampuri)
    assert "1 de 5 papers" in motivo and "compuestos confirmados" in motivo


def test_ficha_completa_no_es_limitada(ficha_muna):
    assert datos_limitados(ficha_muna) == ""


def test_umbrales_exactos():
    def con(papers, confirmados):
        return {"kpi": {"papers": papers, "compuestos_confirmados": confirmados}}
    assert datos_limitados(con(5, 3)) == ""
    assert "4 de 5 papers" in datos_limitados(con(4, 3))
    assert "2 de 3 compuestos" in datos_limitados(con(5, 2))


def test_foto_principal_va_primero(ficha_muna):
    fotos = fotos_ordenadas(ficha_muna)
    assert fotos[0]["id"] == 710229861


def test_calcular_kpi(ficha_muna):
    k = servicio.calcular_kpi(ficha_muna)
    assert k["papers"] == 21 and k["mejor_nivel"] == "Media" and k["compuestos"] == 40


def test_markdown_con_cursivas_y_aviso(ficha_muna, ficha_hercampuri):
    md = ficha_a_markdown(ficha_muna)
    assert "*Minthostachys mollis*" in md and "pulegona" in md
    assert "Información educativa. No reemplaza la consulta médica." in md
    assert "Datos limitados" not in md
    assert "Datos limitados" in ficha_a_markdown(ficha_hercampuri)
