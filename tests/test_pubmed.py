"""PubMed: lectura del XML, niveles de evidencia, citas y búsqueda (respuestas simuladas)."""
from fuentes import pubmed

XML = """<?xml version="1.0"?><PubmedArticleSet><PubmedArticle><MedlineCitation>
<PMID>12345678</PMID><Article><Journal><JournalIssue><Volume>5</Volume><Issue>2</Issue>
<PubDate><Year>2023</Year></PubDate></JournalIssue><Title>Journal of Tests</Title><ISOAbbreviation>J Test</ISOAbbreviation></Journal>
<ArticleTitle>Effects of <i>Uncaria tomentosa</i> in rats.</ArticleTitle><Pagination><MedlinePgn>10-20</MedlinePgn></Pagination>
<Abstract><AbstractText Label="METHODS">Wistar rats received the extract.</AbstractText></Abstract>
<AuthorList><Author><LastName>Perez</LastName><Initials>A</Initials></Author><Author><LastName>Soto</LastName><Initials>B</Initials></Author></AuthorList>
<Language>eng</Language><PublicationTypeList><PublicationType>Journal Article</PublicationType></PublicationTypeList>
</Article><MeshHeadingList><MeshHeading><DescriptorName>Animals</DescriptorName></MeshHeading></MeshHeadingList></MedlineCitation>
<PubmedData><ArticleIdList><ArticleId IdType="doi">10.1000/xyz</ArticleId></ArticleIdList></PubmedData></PubmedArticle></PubmedArticleSet>"""


def test_parsear_xml():
    [a] = pubmed.parsear_xml(XML)
    assert a["pmid"] == "12345678" and a["anio"] == 2023 and a["idioma"] == "Inglés"
    assert a["titulo"] == "Effects of Uncaria tomentosa in rats."
    assert a["autores"] == ["Perez A", "Soto B"] and a["doi"] == "10.1000/xyz"
    assert a["tipo_estudio"] == "Estudio en animales" and a["nivel_evidencia"] == "Baja"


def test_niveles_de_evidencia():
    assert pubmed.nivel_evidencia(["Meta-Analysis"], "Revisión") == "Alta"
    assert pubmed.nivel_evidencia([], "Revisión sistemática / metaanálisis") == "Alta"
    assert pubmed.nivel_evidencia([], "Estudio en humanos") == "Media"
    assert pubmed.nivel_evidencia([], "Revisión narrativa") == "Media"
    assert pubmed.nivel_evidencia([], "In vitro / in silico") == "Baja"


def test_clasificar_tipo_de_estudio():
    assert pubmed.clasificar_tipo_estudio([], [], "a systematic review of trials") == "Revisión sistemática / metaanálisis"
    assert pubmed.clasificar_tipo_estudio([], [], "randomized placebo trial") == "Ensayo clínico (humanos)"
    assert pubmed.clasificar_tipo_estudio([], [], "antioxidant activity by DPPH") == "In vitro / in silico"
    assert pubmed.clasificar_tipo_estudio([], ["Humans"], "patients were enrolled") == "Estudio en humanos"


def test_cita_vancouver():
    [a] = pubmed.parsear_xml(XML)
    c = pubmed.cita_vancouver(a)
    assert c.startswith("Perez A, Soto B. Effects of Uncaria tomentosa in rats.") and "PMID: 12345678" in c


def test_consulta_incluye_nombre_y_alternativos():
    q = pubmed.consulta_planta("Minthostachys mollis", None, ["Mentha mollis"])
    assert '"Minthostachys mollis"' in q and '"Mentha mollis"' in q


def test_buscar_papers_con_respuestas_simuladas(monkeypatch):
    [base] = pubmed.parsear_xml(XML)
    monkeypatch.setattr(pubmed, "contar", lambda q, anios=None: 1)
    monkeypatch.setattr(pubmed, "buscar_ids", lambda q, n, anios=None, **k: (1, ["12345678"]))
    monkeypatch.setattr(pubmed, "obtener_articulos", lambda ids: [dict(base)])
    r = pubmed.buscar_papers('"Uncaria tomentosa"', 5, 10, nombre="Uncaria tomentosa")
    assert r["total"] == 1 and r["articulos"][0]["pmid"] == "12345678"
