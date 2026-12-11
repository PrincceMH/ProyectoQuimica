"""Composición química (LOTUS/Wikidata) y estructuras (PubChem)."""
import io
import re
from functools import lru_cache

from PIL import Image, ImageChops

from fuentes import http

WIKIDATA_SPARQL = "https://query.wikidata.org/sparql"
PUBCHEM = "https://pubchem.ncbi.nlm.nih.gov/rest/pug"

PROPIEDADES = ("MolecularFormula,MolecularWeight,ExactMass,XLogP,TPSA,HBondDonorCount,"
               "HBondAcceptorCount,RotatableBondCount,IUPACName,SMILES,ConnectivitySMILES,Title")

_SUB = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
_NORMAL = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")


def a_subindice(formula: str) -> str:
    return (formula or "").translate(_SUB)


def a_normal(formula: str) -> str:
    return (formula or "").translate(_NORMAL)


def contar_atomos(formula: str) -> dict[str, int]:
    atomos: dict[str, int] = {}
    for elem, num in re.findall(r"([A-Z][a-z]?)(\d*)", a_normal(formula)):
        atomos[elem] = atomos.get(elem, 0) + int(num or 1)
    return atomos


_PALABRAS_N = [
    ("Aminoácidos y péptidos", ["amino", "alanin", "glutam", "arginin", "leucin", "lisin", "lysin",
                                "prolin", "serin", "glicin", "glycin", "tyrosin", "tirosin",
                                "tryptoph", "triptof", "valin", "histidin", "aspart", "cystein",
                                "cistein", "methionin", "metionin", "threonin", "treonin",
                                "asparagin", "peptid", "péptid"]),
]
_PALABRAS = [
    ("Flavonoides", ["flavon", "flavan", "catechin", "catequin", "quercet", "kaempfer", "apigen",
                     "luteol", "rutin", "rutós", "naringen", "hesperid", "anthocyan", "antocian",
                     "cyanidin", "cianidin", "isoflavon", "genistein", "daidzein", "myricet",
                     "proanthocyan", "chrysin", "eriodict", "diosmin", "vitexin", "chromen-4-one"]),
    ("Esteroides y fitoesteroles", ["sterol", "esterol", "stigmast", "estigmast", "campest",
                                    "sitoster", "ergost", "cholest"]),
    ("Saponinas y glucósidos", ["saponin", "glucósid", "glycosid", "glucoside", "ósido", "oside",
                                "pyranosyl", "furanosyl", "pyranosid"]),
    ("Iridoides", ["iridoid", "logan", "secolog", "aucubin", "catalpol", "genipin"]),
    ("Lactonas sesquiterpénicas", ["lactone", "lactona", "enhydrin", "fluctuanin", "uvedalin",
                                   "sonchifol", "melampol", "guaianolid", "eudesmanolid",
                                   "germacranolid",
                                   "methylidene-2-oxo", "longipilin", "polymatin"]),
    ("Compuestos fenólicos", ["phenol", "fenol", "caffe", "cafe", "chlorogen", "clorogén",
                              "gallic", "gálico", "ferul", "cumar", "coumar", "rosmarin",
                              "rosmarín", "tannin", "tanin", "ellag", "elág", "eugenol",
                              "vanill", "sinap", "resveratr", "curcumin", "lignan", "hydroxybenz",
                              "hydroxyphenyl", "acetophenon", "quinic", "quínico"]),
    ("Terpenos y terpenoides", ["terpen", "pinene", "pineno", "limonen", "menthol", "mentol",
                                "menthone", "mentona", "pulegon", "carvon", "carvacrol", "thymol",
                                "timol", "linalo", "geran", "citral", "cineol", "eucalyptol",
                                "camph", "alcanfor", "borneol", "myrcen", "mirceno", "ocimen",
                                "terpinen", "caryophyll", "cariofil", "bisabol", "farnes",
                                "ursolic", "ursólico", "oleanolic", "oleanólico", "betulin",
                                "lupe", "amyrin", "amirina", "phytol", "fitol", "carotene",
                                "caroteno", "lutein", "zeaxant", "quinovic", "quinóvic",
                                "urs-12", "olean-12", "lup-20", "pomolic", "kaur", "picene",
                                "cadin", "muurol", "germacrene", "elemene", "copaen", "cubeben",
                                "piperiton", "menth", "sabinen", "thujon", "fenchon",
                                "germacr", "guaien", "eudesm", "bornyl", "terpinyl", "linalyl",
                                "geranyl", "neryl", "methylcyclohexyl", "spathulenol"]),
    ("Ácidos grasos y lípidos", ["fatty", "graso", "palmit", "stear", "esteár", "oleic", "oleico",
                                 "linole", "linolén", "linolen", "myrist", "mirist", "lauric",
                                 "octen", "hexenal", "hexenol", "nonanal", "decanal"]),
    ("Carbohidratos", ["ose ", "sacar", "sacchar", "inulin", "inulina", "fructo", "glucan",
                       "kestose", "nystose", "sucrose", "sacarosa", "glucose", "glucosa"]),
]


def clasificar_familia(nombre: str, formula: str) -> str:
    n = f" {(nombre or '').lower()} "
    at = contar_atomos(formula)
    c, h, o, nn = at.get("C", 0), at.get("H", 0), at.get("O", 0), at.get("N", 0)

    if nn:
        for familia, claves in _PALABRAS_N:
            if any(k in n for k in claves):
                return familia
        return "Alcaloides" if nn <= 4 and c >= 8 else "Otros compuestos nitrogenados"

    for familia, claves in _PALABRAS:
        if any(k in n for k in claves):
            return familia
    if not c:
        return "Otros / inorgánicos"
    solo_cho = set(at) <= {"C", "H", "O"}
    if not solo_cho:
        return "Otros"
    hc = h / c
    if c >= 36 and o >= 7:
        return "Saponinas y glucósidos"
    if c in (27, 28, 29) and o <= 2:
        return "Esteroides y fitoesteroles"
    if c in (10, 15, 20, 25, 30, 40) and o <= 6 and hc >= 1.3:
        return "Terpenos y terpenoides"
    if c >= 29 and c <= 32 and hc >= 1.4:
        return "Terpenos y terpenoides"
    if c >= 6 and hc < 1.2 and o >= 2:
        return "Compuestos fenólicos"
    if c >= 12 and o <= 2 and hc > 1.6:
        return "Ácidos grasos y lípidos"
    return "Otros"


def _nombre_legible(es: str, en: str, formula: str) -> str:
    def valido(x: str) -> bool:
        return bool(x) and not re.fullmatch(r"Q\d+|CID \d+", x)
    if valido(es):
        return es
    if valido(en):
        return en
    return f"Compuesto {formula}" if formula else es


# Conexión con Wikidata/LOTUS: compuestos reportados en la especie
def compuestos_planta(clave_gbif: int | None, nombre_cientifico: str, limite: int = 400) -> list[dict]:
    filtro_gbif = f'{{ ?taxon wdt:P846 "{clave_gbif}" . }} UNION' if clave_gbif else ""
    nombre = nombre_cientifico.replace('"', "")
    consulta = f"""
    SELECT DISTINCT ?c ?cLabel ?en ?cid ?formula WHERE {{
      {filtro_gbif} {{ ?taxon wdt:P225 "{nombre}" . }}
      ?c p:P703 ?st . ?st ps:P703 ?taxon .
      OPTIONAL {{ ?c rdfs:label ?en . FILTER(LANG(?en) = "en") }}
      OPTIONAL {{ ?c wdt:P662 ?cid . }}
      OPTIONAL {{ ?c wdt:P274 ?formula . }}
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "es,en". }}
    }} LIMIT {limite}"""
    d = http.get_json(WIKIDATA_SPARQL, {"query": consulta, "format": "json"},
                      headers={"Accept": "application/sparql-results+json"})
    vistos: dict[str, dict] = {}
    for b in d.get("results", {}).get("bindings", []):
        qid = b["c"]["value"].rsplit("/", 1)[-1]
        if qid in vistos:
            continue
        formula = a_normal(b.get("formula", {}).get("value", ""))
        etiqueta_en = b.get("en", {}).get("value", "")
        nombre_c = _nombre_legible(b.get("cLabel", {}).get("value", qid), etiqueta_en, formula)
        cid = b.get("cid", {}).get("value")
        vistos[qid] = {
            "qid": qid,
            "nombre": nombre_c,
            "nombre_en": etiqueta_en if _nombre_legible(etiqueta_en, "", "") == etiqueta_en and etiqueta_en else nombre_c,
            "formula": formula,
            "cid": int(cid) if cid and cid.isdigit() else None,
            "familia": clasificar_familia(f"{nombre_c} {etiqueta_en}", formula),
            "wikidata": f"https://www.wikidata.org/wiki/{qid}",
            "pubchem": f"https://pubchem.ncbi.nlm.nih.gov/compound/{cid}" if cid else None,
        }
    return sorted(vistos.values(), key=lambda x: (x["familia"], x["nombre"].lower()))


def cid_por_nombre(nombre: str) -> int | None:
    try:
        d = http.get_json(f"{PUBCHEM}/compound/name/{requests_quote(nombre)}/cids/JSON")
    except http.ErrorFuente:
        return None
    cids = d.get("IdentifierList", {}).get("CID", [])
    return cids[0] if cids else None


def requests_quote(texto: str) -> str:
    from urllib.parse import quote

    return quote(texto, safe="")


# Conexión con PubChem: propiedades fisicoquímicas
def propiedades(cid: int) -> dict:
    d = http.get_json(f"{PUBCHEM}/compound/cid/{cid}/property/{PROPIEDADES}/JSON")
    p = d["PropertyTable"]["Properties"][0]
    datos = {
        "cid": cid,
        "nombre": p.get("Title", ""),
        "formula": p.get("MolecularFormula", ""),
        "peso_molecular": _num(p.get("MolecularWeight")),
        "masa_exacta": _num(p.get("ExactMass")),
        "xlogp": _num(p.get("XLogP")),
        "tpsa": _num(p.get("TPSA")),
        "donadores_h": p.get("HBondDonorCount"),
        "aceptores_h": p.get("HBondAcceptorCount"),
        "enlaces_rotables": p.get("RotatableBondCount"),
        "iupac": p.get("IUPACName", ""),
        "smiles": p.get("SMILES") or p.get("IsomericSMILES") or p.get("CanonicalSMILES", ""),
        "smiles_conectividad": p.get("ConnectivitySMILES") or p.get("CanonicalSMILES", ""),
        "url": f"https://pubchem.ncbi.nlm.nih.gov/compound/{cid}",
        "imagen_2d": url_imagen(cid),
    }
    datos["lipinski"] = evaluar_lipinski(datos)
    return datos


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def evaluar_lipinski(p: dict) -> dict:
    reglas = {
        "Peso molecular ≤ 500 g/mol": p.get("peso_molecular"), "XLogP ≤ 5": p.get("xlogp"),
        "Donadores de H ≤ 5": p.get("donadores_h"), "Aceptores de H ≤ 10": p.get("aceptores_h"),
    }
    limites = [500, 5, 5, 10]
    detalle, violaciones = [], 0
    for (regla, valor), limite in zip(reglas.items(), limites):
        ok = None if valor is None else valor <= limite
        if ok is False:
            violaciones += 1
        detalle.append({"regla": regla, "valor": valor, "cumple": ok})
    return {"cumple": violaciones <= 1, "violaciones": violaciones, "detalle": detalle}


def url_imagen(cid: int, tam: int = 500) -> str:
    return f"{PUBCHEM}/compound/cid/{cid}/PNG?image_size={tam}x{tam}"


FONDO_PUBCHEM = (245, 245, 245)


def imagen_2d_sin_fondo(cid: int, tam: int = 600) -> bytes:
    datos = http.get_bytes(f"{PUBCHEM}/compound/cid/{cid}/PNG", {"image_size": f"{tam}x{tam}"})
    rgb = Image.open(io.BytesIO(datos)).convert("RGB")
    diferencia = ImageChops.difference(rgb, Image.new("RGB", rgb.size, FONDO_PUBCHEM)).convert("L")
    alfa = diferencia.point(lambda v: 255 if v > 0 else 0)
    rgba = rgb.convert("RGBA")
    rgba.putalpha(alfa)
    caja = alfa.getbbox()
    if caja:
        lado = int(max(caja[2] - caja[0], caja[3] - caja[1]) * 1.12) + 8
        cx, cy = (caja[0] + caja[2]) // 2, (caja[1] + caja[3]) // 2
        rgba = rgba.crop((cx - lado // 2, cy - lado // 2, cx - lado // 2 + lado, cy - lado // 2 + lado))
    salida = io.BytesIO()
    rgba.save(salida, format="PNG")
    return salida.getvalue()


def sdf_3d(cid: int) -> str | None:
    try:
        return http.get_text(f"{PUBCHEM}/compound/cid/{cid}/SDF", {"record_type": "3d"})
    except http.ErrorFuente:
        return None


def sinonimos(cid: int, maximo: int = 8) -> list[str]:
    try:
        d = http.get_json(f"{PUBCHEM}/compound/cid/{cid}/synonyms/JSON")
        return d["InformationList"]["Information"][0].get("Synonym", [])[:maximo]
    except (http.ErrorFuente, KeyError, IndexError):
        return []


def sinonimos_lote(cids: list[int], maximo: int = 25) -> dict[int, list[str]]:
    salida: dict[int, list[str]] = {}
    cids = [c for c in dict.fromkeys(cids) if c]
    for i in range(0, len(cids), 100):
        grupo = ",".join(str(c) for c in cids[i : i + 100])
        try:
            d = http.get_json(f"{PUBCHEM}/compound/cid/{grupo}/synonyms/JSON")
        except http.ErrorFuente:
            continue
        for info in d.get("InformationList", {}).get("Information", []):
            salida[info["CID"]] = [s for s in info.get("Synonym", []) if _sinonimo_util(s)][:maximo]
    return salida


_CODIGOS = re.compile(r"\b(UNII|CAS|DTXSID|DTXCID|CHEBI|ChEBI|CHEMBL|NSC|SCHEMBL|ZINC|EINECS|HSDB|BRN|"
                      r"AKOS|MFCD|InChI|BDBM|FEMA|AI3|LS|HY|CS|EC|SMR|MLS|SPECTRUM)\b|\d{3,}|\d+-\d+-\d$")


def _sinonimo_util(s: str) -> bool:
    return 5 <= len(s) <= 60 and not _CODIGOS.search(s)


_GRIEGAS = {"alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ"}


def variantes_nombre(nombre: str) -> set[str]:
    n = (nombre or "").lower().strip()
    if not n:
        return set()
    v = {n}
    sin_prefijo = re.sub(r"^(\([^)]*\)-|dl-|d-|l-)+", "", n)
    v.add(sin_prefijo)
    for palabra, letra in _GRIEGAS.items():
        for x in list(v):
            if palabra in x:
                v.add(x.replace(palabra, letra))
            if letra in x:
                v.add(x.replace(letra, palabra))
    return {x for x in v if len(x) >= 5}


def buscar_menciones(variantes: set[str], articulos: list[dict]) -> list[str]:
    if not variantes:
        return []
    patron = re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(x) for x in
                        sorted(variantes, key=len, reverse=True)) + r")(?![a-z0-9])")
    return [a["pmid"] for a in articulos if patron.search(a["_texto"])]


@lru_cache(maxsize=1)
def farmacos_sinteticos() -> dict[str, str]:
    import csv

    import config
    with open(config.DATA / "farmacos_sinteticos.csv", encoding="utf-8") as f:
        return {fila["nombre_ingles"].strip().lower(): fila["motivo"].strip() for fila in csv.DictReader(f)}


CONFIRMADO = "Confirmado en papers"
SOLO_LOTUS = "Solo LOTUS (sin confirmar)"
POSIBLE_ERROR = "Posible error de la base de datos"


# Verificación cruzada del compuesto contra los papers de PubMed
def verificar_compuestos(compuestos: list[dict], articulos: list[dict]) -> list[dict]:
    for a in articulos:
        a["_texto"] = f"{a.get('titulo', '')} {a.get('resumen', '')}".lower()
    sinon = sinonimos_lote([c["cid"] for c in compuestos if c.get("cid")])
    sinteticos = farmacos_sinteticos()
    for c in compuestos:
        nombres = [c["nombre"], c["nombre_en"]] + sinon.get(c.get("cid"), [])
        c["sinonimos"] = sinon.get(c.get("cid"), [])[:8]
        motivo = next((sinteticos[n.lower()] for n in nombres if n and n.lower() in sinteticos), None)
        variantes = set().union(*(variantes_nombre(n) for n in nombres if n))
        c["pmids_confirmacion"] = buscar_menciones(variantes, articulos)
        if motivo:
            c["verificacion"], c["motivo_alerta"] = POSIBLE_ERROR, motivo
        elif c["pmids_confirmacion"]:
            c["verificacion"] = CONFIRMADO
        else:
            c["verificacion"] = SOLO_LOTUS
    for a in articulos:
        a.pop("_texto", None)
    return compuestos
