"""Propiedades medicinales: nivel de evidencia, citas verificadas, criterios Q1-Q2 y caché anterior."""
import datetime as dt

import pytest

from fuentes import http
from servicios import cache, evidencia, ficha, informe_pdf

NOMBRES = ["Minthostachys mollis", "Minthostachys setosa"]
TEXTO_VITRO = ("Minthostachys mollis essential oil showed antibacterial activity against Staphylococcus aureus "
               "in vitro (MIC 0.5 mg/mL).")


def paper(pmid, resumen=TEXTO_VITRO, tipos=None, tipo_estudio="In vitro / in silico", cuartil="Q1", anio=None):
    return {"pmid": pmid, "titulo": f"Estudio {pmid}", "resumen": resumen, "tipos_publicacion": tipos or [],
            "mesh": [], "tipo_estudio": tipo_estudio, "nivel_evidencia": "Baja", "cuartil": cuartil,
            "anio": anio or dt.date.today().year - 1}


@pytest.mark.parametrize("tipos, tipo_estudio, propuesto, esperado", [
    (["Meta-Analysis"], "Revisión sistemática / metaanálisis", "", "Metaanálisis"),
    (["Systematic Review"], "Revisión sistemática / metaanálisis", "", "Revisión sistemática"),
    (["Randomized Controlled Trial"], "Ensayo clínico (humanos)", "", "Ensayo clínico en humanos"),
    ([], "Estudio en animales", "", "In vivo"),
    ([], "In vitro / in silico", "", "In vitro"),
    ([], "Fitoquímico / otro", "", "No determinado"),
    ([], "Fitoquímico / otro", "in vivo", "No determinado"),  # la IA propone algo que el texto no respalda
    ([], "Fitoquímico / otro", "in vitro", "In vitro"),       # el abstract dice «in vitro»
])
def test_nivel_de_evidencia(tipos, tipo_estudio, propuesto, esperado):
    assert evidencia.nivel_articulo(paper("1001", tipos=tipos, tipo_estudio=tipo_estudio), propuesto) == esperado


def test_revision_de_estudios_en_animales_no_es_evidencia_clinica():
    a = paper("1001", resumen="A systematic review of studies in rats.", tipos=["Systematic Review"])
    assert not evidencia.en_humanos("Revisión sistemática", a)
    a["resumen"] = "Systematic review of randomized trials in patients."
    assert evidencia.en_humanos("Revisión sistemática", a)


def referencia(pmid="1001", fragmento="essential oil showed antibacterial activity against Staphylococcus aureus",
               termino="antibacterial"):
    return {"pmid": pmid, "fragmento": fragmento, "fragmento_es": "x", "termino": termino, "tipo_evidencia": "in vitro"}


def verificar(refs, papers):
    items = [{"propiedad": "Antibacteriana", "descripcion": "d", "referencias": refs}]
    return evidencia.verificar_items(items, {p["pmid"]: p for p in papers}, NOMBRES, "propiedades", "propiedad",
                                     evidencia.CAMPOS_PROPIEDAD)


def test_propiedad_solo_in_vitro_no_esta_comprobada_en_humanos():
    ok, desc = verificar([referencia()], [paper("1001")])
    assert not desc and len(ok) == 1
    p = ok[0]
    assert p["nivel"] == "In vitro" and p["evidencia"] == evidencia.PRECLINICA
    assert p["aviso"] == evidencia.AVISO_PRECLINICO and "no comprobada en humanos" in p["aviso"]
    assert p["principio_activo"] == p["parte_planta"] == evidencia.NO_REPORTADO
    assert p["pmids"] == ["1001"]


def test_ensayo_clinico_si_es_evidencia_clinica():
    texto = "Randomized placebo-controlled trial: Minthostachys mollis tea reduced dyspepsia symptoms in patients."
    a = paper("1002", resumen=texto, tipos=["Randomized Controlled Trial"], tipo_estudio="Ensayo clínico (humanos)")
    ok, _ = verificar([referencia("1002", "Minthostachys mollis tea reduced dyspepsia symptoms", "dyspepsia")], [a])
    assert ok[0]["evidencia"] == evidencia.CLINICA and ok[0]["aviso"] == ""


def test_referencia_irrelevante_se_descarta():
    solo_menciona = paper("1003", resumen="Minthostachys mollis is a common Andean plant sold in markets of Peru.")
    otra_especie = paper("1004", resumen="Mentha piperita essential oil showed antibacterial activity against "
                                      "Staphylococcus aureus in vitro.")
    ok, desc = verificar([referencia(), referencia("1003", "is a common Andean plant sold in markets", "antibacterial"),
                          referencia("1004")], [paper("1001"), solo_menciona, otra_especie])
    assert [r["pmid"] for r in ok[0]["referencias"]] == ["1001"]
    motivos = " ".join(d["motivo"] for d in desc)
    assert "no menciona la actividad" in motivos and "no menciona la especie" in motivos


def test_cita_inventada_o_sin_referencias_descarta_la_propiedad():
    ok, desc = verificar([referencia(fragmento="cures all infections in humans quickly")], [paper("1001")])
    assert ok == [] and "cita textual no aparece" in desc[0]["motivo"]


def test_sinonimo_valido_cuenta_como_la_especie():
    a = paper("1005", resumen="Minthostachys setosa essential oil showed antibacterial activity against "
                           "Staphylococcus aureus in vitro.")
    ok, _ = verificar([referencia("1005")], [a])
    assert ok


def test_propiedades_solo_con_papers_q1_q2():
    q1, q2 = paper("1010", cuartil="Q1"), paper("1011", cuartil="Q2")
    q3, sin = paper("1012", cuartil="Q3"), paper("1013", cuartil=None)
    elegidos = ficha.seleccionar_papers_propiedades([q3, q1], [q2, sin, q1])
    assert [a["pmid"] for a in elegidos] == ["1010", "1011"]
    # Una referencia a un paper Q3 se descarta aunque la cita sea correcta
    ok, desc = verificar([referencia("1012")], elegidos)
    assert ok == [] and "Q1-Q2" in desc[0]["motivo"]


def test_ficha_anterior_se_muestra_y_se_regenera(ficha_muna, monkeypatch, tmp_path):
    def sin_red(*a, **k):
        raise http.ErrorFuente("sin red")
    monkeypatch.setattr(http, "get_bytes", sin_red)
    # Formato anterior: propiedades con «pmids» y «fragmento», sin «referencias»
    props = ficha.propiedades(ficha_muna)
    assert props and all(p["referencias"] and p["nivel"] in evidencia.NIVELES and p["evidencia"] for p in props)
    assert "Tipo de evidencia" in ficha.ficha_a_markdown(ficha_muna)
    assert informe_pdf.generar_pdf(ficha_muna)[:5] == b"%PDF-"

    monkeypatch.setattr(cache, "CARPETA", tmp_path)
    vieja = {**ficha_muna, "generado": dt.datetime.now().isoformat(timespec="minutes")}
    vieja.pop("version", None)
    cache._guardar(cache._ruta("fichas", "Minthostachys mollis"), vieja)
    assert cache.fichas_disponibles()  # sigue listada
    llamadas = []
    monkeypatch.setattr(ficha, "construir_ficha", lambda n, *a, **k: (llamadas.append(n) or {
        **vieja, "version": ficha.VERSION_CACHE}))
    f, de_cache = cache.obtener_ficha("Minthostachys mollis")
    assert not de_cache and llamadas and f["version"] == ficha.VERSION_CACHE
    _, de_cache = cache.obtener_ficha("Minthostachys mollis")
    assert de_cache and len(llamadas) == 1


def test_construir_ficha_propiedades_verificadas_y_solo_q1_q2(monkeypatch):
    from fuentes import imagenes, pubmed, quimica, taxonomia
    from ia.proveedores import ProveedorBase
    from servicios import catalogo, composicion, criterios

    class IAFalsa(ProveedorBase):
        nombre, modelo, disponible = "Falsa", "modelo-falso", True

        def generar_json(self, instrucciones, contenido):
            assert "papers_propiedades" in contenido
            return {"propiedades": [
                {"propiedad": "Antibacteriana", "descripcion": "d", "referencias": [referencia("1001")]},
                {"propiedad": "Antioxidante", "descripcion": "d", "referencias": [referencia("1012")]}]}

    q1, q3 = paper("1001", cuartil="Q1"), paper("1012", cuartil="Q3")
    monkeypatch.setattr(taxonomia, "buscar_taxon", lambda n: {"nombre_aceptado": n, "clave_gbif": None})
    monkeypatch.setattr(imagenes, "obtener_fotos", lambda *a: {"fotos": [], "url_taxon": None})
    monkeypatch.setattr(quimica, "compuestos_planta", lambda *a: [])
    monkeypatch.setattr(quimica, "verificar_compuestos", lambda c, corpus: c)
    monkeypatch.setattr(catalogo, "terminos_alternativos", lambda n, c: ["Minthostachys setosa"])
    monkeypatch.setattr(pubmed, "corpus_planta", lambda *a, **k: [])
    monkeypatch.setattr(criterios, "preparar", lambda arts, fallback_crossref=True: arts)
    monkeypatch.setattr(criterios, "buscar_evidencia", lambda *a, **k: {"total": 0, "articulos": [], "criterios": {"c": 1}})
    monkeypatch.setattr(criterios, "buscar_secciones", lambda *a, **k: {
        "articulos": [dict(q1), dict(q3)], "criterios": {"cuartiles": ["Q1", "Q2"]}})
    monkeypatch.setattr(composicion, "extraer", lambda *a, **k: ([], {}))
    f = ficha.construir_ficha("Minthostachys mollis", proveedor=IAFalsa())
    props = f["ia"]["propiedades"]
    assert [p["propiedad"] for p in props] == ["Antibacteriana"]
    assert props[0]["aviso"] == evidencia.AVISO_PRECLINICO and props[0]["referencias"][0]["pmid"] == "1001"
    assert any(d["texto"] == "Antioxidante" for d in f["ia_descartadas"])
    assert f["version"] == ficha.VERSION_CACHE and f["criterios_propiedades"]["cuartiles"] == ["Q1", "Q2"]
    assert "1001" in f["referencias"]
