"""PubMed (NCBI E-utilities): búsqueda de papers, abstracts, nivel de evidencia y enlaces."""
import datetime as dt
import threading
import time
import xml.etree.ElementTree as ET
from urllib.parse import quote_plus

import config
from fuentes import http

EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
FILTRO_IDIOMA = "english[Language]"
FILTRO_PERTINENCIA = ("(extract*[tiab] OR \"essential oil\"[tiab] OR activit*[tiab] OR effect*[tiab] "
                      "OR compound*[tiab] OR pharmacolog*[tiab] OR therap*[tiab] OR clinical[tiab] "
                      "OR medicinal[tiab] OR toxic*[tiab] OR bioactiv*[tiab] OR phytochem*[tiab])")

_candado = threading.Lock()
_ultima = [0.0]


def _esperar_turno():
    intervalo = 0.11 if config.ajustes()["NCBI_API_KEY"] else 0.35
    with _candado:
        espera = _ultima[0] + intervalo - time.monotonic()
        if espera > 0:
            time.sleep(espera)
        _ultima[0] = time.monotonic()


def _parametros_base() -> dict:
    a = config.ajustes()
    p = {"db": "pubmed", "tool": "plantas_medicinales_peru"}
    if a["NCBI_API_KEY"]:
        p["api_key"] = a["NCBI_API_KEY"]
    if a["NCBI_EMAIL"]:
        p["email"] = a["NCBI_EMAIL"]
    return p


EXCLUSIONES = 'NOT "Published Erratum"[pt] NOT "Retracted Publication"[pt]'


def _bloque_nombres(nombre_cientifico: str, alternativos: list[str] | None = None) -> str:
    partes = [f'"{nombre_cientifico}"[tiab]', f'"{nombre_cientifico}"[mh]']
    partes += [f'"{t}"[tiab]' for t in (alternativos or []) if t.lower() != nombre_cientifico.lower()]
    return "(" + " OR ".join(partes) + ")"


def consulta_planta(nombre_cientifico: str, tema: str | None = None,
                    alternativos: list[str] | None = None) -> str:
    q = _bloque_nombres(nombre_cientifico, alternativos)
    q += f" AND {tema}" if tema else f" AND {FILTRO_PERTINENCIA}"
    return f"{q} AND {FILTRO_IDIOMA} {EXCLUSIONES}"


def consulta_base(nombre_cientifico: str, alternativos: list[str] | None = None) -> str:
    return f"{_bloque_nombres(nombre_cientifico, alternativos)} AND {FILTRO_IDIOMA} {EXCLUSIONES}"


def marcar_termino_alternativo(articulos: list[dict], nombre_cientifico: str,
                               alternativos: list[str] | None) -> list[dict]:
    principal = nombre_cientifico.lower()
    for a in articulos:
        texto = f"{a['titulo']} {a['resumen']}".lower()
        a["termino_alternativo"] = ""
        if principal in texto:
            continue
        for t in alternativos or []:
            if t.lower() in texto:
                a["termino_alternativo"] = t
                break
    return articulos


def corpus_planta(nombre_cientifico: str, maximo: int = 300,
                  alternativos: list[str] | None = None) -> list[dict]:
    _, ids = buscar_ids(consulta_base(nombre_cientifico, alternativos), maximo)
    articulos = []
    for i in range(0, len(ids), 200):
        articulos += obtener_articulos(ids[i : i + 200])
    return marcar_termino_alternativo(articulos, nombre_cientifico, alternativos)


def contar(consulta: str, anios_recientes: int | None = None) -> int:
    p = {**_parametros_base(), "term": consulta, "retmode": "json", "retmax": 0}
    if anios_recientes:
        p.update({"datetype": "pdat", "mindate": str(dt.date.today().year - anios_recientes + 1),
                  "maxdate": "3000"})
    _esperar_turno()
    d = http.get_json(f"{EUTILS}/esearch.fcgi", p)
    return int(d.get("esearchresult", {}).get("count", 0))


# Conexión con PubMed (E-utilities de NCBI): búsqueda de PMID
def buscar_ids(consulta: str, maximo: int = 8, anios_recientes: int | None = None,
               orden: str = "relevance") -> tuple[int, list[str]]:
    p = {**_parametros_base(), "term": consulta, "retmode": "json", "retmax": maximo, "sort": orden}
    if anios_recientes:
        hoy = dt.date.today()
        p.update({"datetype": "pdat", "mindate": str(hoy.year - anios_recientes), "maxdate": "3000"})
    _esperar_turno()
    d = http.get_json(f"{EUTILS}/esearch.fcgi", p).get("esearchresult", {})
    return int(d.get("count", 0)), d.get("idlist", [])


# Descarga de los registros completos de PubMed (XML) por PMID
def obtener_articulos(pmids: list[str]) -> list[dict]:
    if not pmids:
        return []
    _esperar_turno()
    xml = http.get_text(f"{EUTILS}/efetch.fcgi",
                        {**_parametros_base(), "id": ",".join(pmids), "retmode": "xml"})
    return parsear_xml(xml)


def buscar_candidatos(consulta: str, anio_desde: int, maximo: int = 100) -> tuple[int, list[dict]]:
    # Papers de PubMed publicados desde anio_desde, ordenados por relevancia
    p = {**_parametros_base(), "term": consulta, "retmode": "json", "retmax": maximo, "sort": "relevance",
         "datetype": "pdat", "mindate": str(anio_desde), "maxdate": "3000"}
    _esperar_turno()
    d = http.get_json(f"{EUTILS}/esearch.fcgi", p).get("esearchresult", {})
    ids = d.get("idlist", [])
    articulos = []
    for i in range(0, len(ids), 100):
        articulos += obtener_articulos(ids[i : i + 100])
    return int(d.get("count", 0)), articulos


def contar_desde(consulta: str, anio_desde: int) -> int:
    p = {**_parametros_base(), "term": consulta, "retmode": "json", "retmax": 0,
         "datetype": "pdat", "mindate": str(anio_desde), "maxdate": "3000"}
    _esperar_turno()
    return int(http.get_json(f"{EUTILS}/esearch.fcgi", p).get("esearchresult", {}).get("count", 0))


def buscar_papers(consulta: str, maximo: int = 8, anios_recientes: int = 10,
                  nombre: str | None = None, alternativos: list[str] | None = None) -> dict:
    total = contar(consulta)
    candidatos = maximo * 2
    _, ids = buscar_ids(consulta, candidatos, anios_recientes)
    if len(ids) < candidatos and total > len(ids):
        _, extra = buscar_ids(consulta, candidatos)
        ids += [i for i in extra if i not in ids][: candidatos - len(ids)]
    articulos = obtener_articulos(ids)
    orden_nivel = {"Alta": 0, "Media": 1, "Baja": 2}
    if nombre is None:
        nombre = consulta.split('"')[1] if consulta.count('"') >= 2 else ""
    if nombre:
        marcar_termino_alternativo(articulos, nombre, alternativos)
    en_titulo_claves = [t.lower() for t in [nombre, nombre.split(" ")[0]] + (alternativos or []) if t]
    anio_min = dt.date.today().year - anios_recientes

    def pertinencia(a):
        titulo = a["titulo"].lower()
        en_titulo = any(t in titulo for t in en_titulo_claves)
        reciente = (a["anio"] or 0) >= anio_min
        return (not en_titulo, not reciente, orden_nivel.get(a["nivel_evidencia"], 3), -(a["anio"] or 0))

    articulos = sorted(articulos, key=pertinencia)[:maximo]
    articulos.sort(key=lambda a: (-(a["anio"] or 0), orden_nivel.get(a["nivel_evidencia"], 3)))
    return {"total": total, "consulta": consulta, "articulos": articulos,
            "url_busqueda": f"https://pubmed.ncbi.nlm.nih.gov/?term={quote_plus(consulta)}"}


_IDIOMAS = {"eng": "Inglés", "spa": "Español", "por": "Portugués", "fre": "Francés"}


def _texto(nodo) -> str:
    return "".join(nodo.itertext()).strip() if nodo is not None else ""


def parsear_xml(xml: str) -> list[dict]:
    raiz = ET.fromstring(xml)
    salida = []
    for art in raiz.iter("PubmedArticle"):
        cit = art.find("MedlineCitation")
        a = cit.find("Article")
        pmid = _texto(cit.find("PMID"))

        partes = []
        for t in a.findall("Abstract/AbstractText"):
            etiqueta = t.get("Label")
            partes.append(f"{etiqueta}: {_texto(t)}" if etiqueta else _texto(t))
        resumen = "\n".join(p for p in partes if p)

        autores = []
        for au in a.findall("AuthorList/Author"):
            apellido, iniciales = _texto(au.find("LastName")), _texto(au.find("Initials"))
            if apellido:
                autores.append(f"{apellido} {iniciales}".strip())
            elif au.find("CollectiveName") is not None:
                autores.append(_texto(au.find("CollectiveName")))

        anio = _anio(a, cit)
        ids = {i.get("IdType"): _texto(i) for i in art.findall("PubmedData/ArticleIdList/ArticleId")}
        doi = ids.get("doi") or next(
            (_texto(e) for e in a.findall("ELocationID") if e.get("EIdType") == "doi"), "")
        pmc = ids.get("pmc", "")
        tipos = [_texto(t) for t in a.findall("PublicationTypeList/PublicationType")]
        mesh = [_texto(m.find("DescriptorName")) for m in cit.findall("MeshHeadingList/MeshHeading")]
        idiomas = [_IDIOMAS.get(_texto(l), _texto(l)) for l in a.findall("Language")]
        revista = a.find("Journal")

        issns = [_texto(i) for i in a.findall("Journal/ISSN")]
        enlace = _texto(cit.find("MedlineJournalInfo/ISSNLinking"))
        if enlace:
            issns.append(enlace)
        issns = list(dict.fromkeys(i for i in issns if i))

        tipo_estudio = clasificar_tipo_estudio(tipos, mesh, f"{_texto(a.find('ArticleTitle'))} {resumen}")
        salida.append({
            "pmid": pmid,
            "titulo": _texto(a.find("ArticleTitle")),
            "autores": autores,
            "revista": _texto(revista.find("Title")) if revista is not None else "",
            "revista_abrev": _texto(revista.find("ISOAbbreviation")) if revista is not None else "",
            "volumen": _texto(revista.find("JournalIssue/Volume")) if revista is not None else "",
            "numero": _texto(revista.find("JournalIssue/Issue")) if revista is not None else "",
            "paginas": _texto(a.find("Pagination/MedlinePgn")),
            "anio": anio,
            "idioma": ", ".join(idiomas),
            "tipos_publicacion": tipos,
            "mesh": mesh,
            "tipo_estudio": tipo_estudio,
            "nivel_evidencia": nivel_evidencia(tipos, tipo_estudio),
            "resumen": resumen,
            "doi": doi,
            "issn": issns,
            "bases": ["PubMed"],
            "pmcid": pmc,
            "url_pubmed": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
            "url_doi": f"https://doi.org/{doi}" if doi else "",
            "url_pmc": f"https://pmc.ncbi.nlm.nih.gov/articles/{pmc}/" if pmc else "",
        })
    return salida


def _anio(articulo, cita) -> int | None:
    for ruta in ("Journal/JournalIssue/PubDate/Year", "ArticleDate/Year"):
        t = _texto(articulo.find(ruta))
        if t.isdigit():
            return int(t)
    medline = _texto(articulo.find("Journal/JournalIssue/PubDate/MedlineDate"))
    if medline[:4].isdigit():
        return int(medline[:4])
    t = _texto(cita.find("DateCompleted/Year"))
    return int(t) if t.isdigit() else None


def clasificar_tipo_estudio(tipos: list[str], mesh: list[str], texto: str) -> str:
    t = set(tipos)
    texto = texto.lower()
    if "systematic review" in texto or "meta-analysis" in texto or "metaanálisis" in texto:
        t.add("Systematic Review")
    if any(k in texto for k in ("this review", "we review", "reviews the", "review of the literature",
                                "literature review", "narrative review", "overview of",
                                "summarize the state of knowledge", "all available studies")):
        t.add("Review")
    if "randomized" in texto and ("placebo" in texto or "controlled trial" in texto):
        t.add("Randomized Controlled Trial")
    if t & {"Meta-Analysis", "Systematic Review"}:
        return "Revisión sistemática / metaanálisis"
    if t & {"Randomized Controlled Trial", "Clinical Trial", "Clinical Trial, Phase I",
            "Clinical Trial, Phase II", "Clinical Trial, Phase III", "Controlled Clinical Trial"}:
        return "Ensayo clínico (humanos)"
    if "Review" in t:
        return "Revisión narrativa"
    claves_animal = ("rats", " rat ", "mice", " mouse", "murine", "wistar", "rabbit", "zebrafish", "in vivo")
    claves_vitro = ("in vitro", "cell line", "cells", "bacterial strains", "ic50", "mic ", "in silico",
                    "docking", "antioxidant activity", "dpph")
    if "Humans" in mesh and "Animals" not in mesh and any(
            k in texto for k in ("patients", "participants", "volunteers", "subjects")):
        return "Estudio en humanos"
    if "Animals" in mesh or any(k in texto for k in claves_animal):
        return "Estudio en animales"
    if any(k in texto for k in claves_vitro):
        return "In vitro / in silico"
    return "Fitoquímico / otro"


def nivel_evidencia(tipos: list[str], tipo_estudio: str) -> str:
    t = set(tipos)
    if t & {"Meta-Analysis", "Systematic Review", "Randomized Controlled Trial"} or             tipo_estudio == "Revisión sistemática / metaanálisis":
        return "Alta"
    if tipo_estudio in ("Ensayo clínico (humanos)", "Estudio en humanos", "Revisión narrativa"):
        return "Media"
    return "Baja"


def cita_vancouver(a: dict) -> str:
    autores = a["autores"][:6]
    lista = ", ".join(autores) + (", et al" if len(a["autores"]) > 6 else "")
    vol = f";{a['volumen']}" if a.get("volumen") else ""
    num = f"({a['numero']})" if a.get("numero") else ""
    pag = f":{a['paginas']}" if a.get("paginas") else ""
    doi = f" doi:{a['doi']}" if a.get("doi") else ""
    return (f"{lista}. {a['titulo'].rstrip('.')}. {a.get('revista_abrev') or a['revista']}. "
            f"{a['anio'] or 's.f.'}{vol}{num}{pag}.{doi}" + (f" PMID: {a['pmid']}." if a.get("pmid") else ""))


def cita_apa(a: dict) -> str:
    def formato(autor: str) -> str:
        partes = autor.split(" ")
        if len(partes) < 2:
            return autor
        iniciales = " ".join(f"{c}." for c in partes[-1])
        return f"{' '.join(partes[:-1])}, {iniciales}"

    autores = [formato(x) for x in a["autores"]]
    if len(autores) > 20:
        autores = autores[:19] + ["..."] + autores[-1:]
    if len(autores) > 1:
        lista = ", ".join(autores[:-1]) + ", & " + autores[-1]
    else:
        lista = autores[0] if autores else "Anónimo"
    vol = f", {a['volumen']}" if a.get("volumen") else ""
    num = f"({a['numero']})" if a.get("numero") else ""
    pag = f", {a['paginas']}" if a.get("paginas") else ""
    doi = f" https://doi.org/{a['doi']}" if a.get("doi") else f" {a['url_pubmed']}"
    return f"{lista} ({a['anio'] or 's.f.'}). {a['titulo'].rstrip('.')}. {a['revista']}{vol}{num}{pag}.{doi}"
