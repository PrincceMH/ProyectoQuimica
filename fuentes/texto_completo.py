"""Texto completo de papers de acceso abierto (PMC) mediante Europe PMC."""
import re
import xml.etree.ElementTree as ET

from fuentes import http

EUROPEPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest"
SECCIONES_UTILES = ("method", "material", "result", "composition", "chemical", "analysis", "experimental")


def _texto(nodo) -> str:
    return re.sub(r"\s+", " ", "".join(nodo.itertext())).strip()


# Conexión con Europe PMC: texto completo de artículos PMC Open Access
def texto_pmc(pmcid: str, limite: int = 14000) -> str:
    if not pmcid:
        return ""
    try:
        xml = http.get_text(f"{EUROPEPMC}/{pmcid}/fullTextXML")
        raiz = ET.fromstring(xml)
    except (http.ErrorFuente, ET.ParseError):
        return ""
    partes = []
    for sec in raiz.iter("sec"):
        titulo = _texto(sec.find("title")).lower() if sec.find("title") is not None else ""
        if any(k in titulo for k in SECCIONES_UTILES):
            partes.append(" ".join(_texto(p) for p in sec.findall("p")))
    texto = " ".join(p for p in partes if p) or " ".join(_texto(p) for p in raiz.iter("p"))
    return texto[:limite]
