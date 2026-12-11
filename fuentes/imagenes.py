"""Imágenes nítidas de la planta: iNaturalist (fotos 'large') con respaldo en GBIF."""
from fuentes import http

INAT = "https://api.inaturalist.org/v1"
GBIF = "https://api.gbif.org/v1"

LICENCIAS = {"cc-by": "CC BY", "cc-by-nc": "CC BY-NC", "cc-by-sa": "CC BY-SA",
             "cc-by-nc-sa": "CC BY-NC-SA", "cc-by-nd": "CC BY-ND", "cc-by-nc-nd": "CC BY-NC-ND",
             "cc0": "CC0 (dominio público)", "pd": "Dominio público"}


def _a_grande(url: str) -> str:
    for tam in ("square", "small", "medium", "thumb"):
        url = url.replace(f"/{tam}.", "/large.")
    return url


LICENCIAS_CC = "cc-by,cc-by-nc,cc-by-sa,cc-by-nc-sa,cc0"
PERU_INAT = 7513


def _coincide(r: dict, nombre: str) -> bool:
    limpio = lambda t: " ".join((t or "").replace("×", " ").lower().split())
    return limpio(nombre) in (limpio(r.get("name")), limpio(r.get("matched_term")))


def _foto(p: dict) -> dict | None:
    url = p.get("large_url") or _a_grande(p.get("url") or p.get("medium_url") or "")
    if not url or not p.get("id"):
        return None
    return {
        "id": p["id"],
        "url": url,
        "miniatura": p.get("medium_url") or url.replace("/large.", "/medium."),
        "autor": p.get("attribution", ""),
        "licencia": LICENCIAS.get(p.get("license_code") or "", "Todos los derechos reservados"),
        "enlace": f"https://www.inaturalist.org/photos/{p['id']}",
        "fuente": "iNaturalist",
    }


def _fotos_observaciones(taxon_id: int, en_peru: bool, cantidad: int) -> list[dict]:
    params = {"taxon_id": taxon_id, "photos": "true", "order_by": "votes", "per_page": cantidad,
              "photo_license": LICENCIAS_CC}
    if en_peru:
        params.update({"place_id": PERU_INAT, "quality_grade": "research"})
    d = http.get_json(f"{INAT}/observations", params)
    salida = []
    for o in d.get("results", []):
        for p in o.get("photos", []):
            f = _foto(p)
            if f:
                salida.append(f)
    return salida


# Conexión con iNaturalist: solo fotos con licencia libre
def fotos_inaturalist(nombre_cientifico: str, maximo: int = 8, foto_principal: int | None = None) -> dict:
    d = http.get_json(f"{INAT}/taxa", {"q": nombre_cientifico, "is_active": "true", "per_page": 10})
    resultados = d.get("results", [])
    if not resultados:
        return {"taxon_id": None, "url_taxon": None, "fotos": []}
    taxon = next((r for r in resultados if _coincide(r, nombre_cientifico)), resultados[0])
    detalle = http.get_json(f"{INAT}/taxa/{taxon['id']}", {"locale": "es"})["results"][0]
    fotos = [f for f in (_foto(tp.get("photo", {})) for tp in detalle.get("taxon_photos", [])) if f]
    try:
        fotos += _fotos_observaciones(taxon["id"], en_peru=True, cantidad=12)
        if foto_principal and foto_principal not in {f["id"] for f in fotos}:
            fotos += _fotos_observaciones(taxon["id"], en_peru=False, cantidad=60)
    except http.ErrorFuente:
        pass
    unicas = list({f["id"]: f for f in fotos}.values())
    unicas.sort(key=lambda f: (f["id"] != foto_principal, f["licencia"] == "Todos los derechos reservados"))
    return {
        "taxon_id": taxon["id"],
        "nombre_inat": detalle.get("name"),
        "nombre_comun_es": detalle.get("preferred_common_name"),
        "url_taxon": f"https://www.inaturalist.org/taxa/{taxon['id']}",
        "observaciones": detalle.get("observations_count", 0),
        "foto_principal": foto_principal if any(f["id"] == foto_principal for f in unicas) else None,
        "fotos": unicas[:maximo],
    }


def fotos_gbif(clave_gbif: int, maximo: int = 6) -> list[dict]:
    d = http.get_json(f"{GBIF}/occurrence/search",
                      {"taxonKey": clave_gbif, "mediaType": "StillImage", "limit": 20})
    fotos = []
    for r in d.get("results", []):
        for m in r.get("media", []):
            url = m.get("identifier")
            if url and m.get("type") == "StillImage":
                fotos.append({"url": url, "miniatura": url,
                              "autor": m.get("rightsHolder") or m.get("creator") or r.get("recordedBy", ""),
                              "licencia": m.get("license", ""),
                              "enlace": f"https://www.gbif.org/occurrence/{r.get('key')}",
                              "fuente": "GBIF"})
                break
        if len(fotos) >= maximo:
            break
    return fotos


def obtener_fotos(nombre_cientifico: str, clave_gbif: int | None = None,
                  foto_principal: int | None = None) -> dict:
    try:
        res = fotos_inaturalist(nombre_cientifico, foto_principal=foto_principal)
    except http.ErrorFuente:
        res = {"taxon_id": None, "url_taxon": None, "fotos": []}
    if not res["fotos"] and clave_gbif:
        try:
            res["fotos"] = fotos_gbif(clave_gbif)
        except http.ErrorFuente:
            pass
    return res


def foto_catalogo(nombre_cientifico: str, foto_principal: int | None = None) -> dict | None:
    if foto_principal:
        res = fotos_inaturalist(nombre_cientifico, maximo=40, foto_principal=foto_principal)
        if res.get("foto_principal"):
            f = res["fotos"][0]
            return {**f, "url": f["miniatura"]}
    d = http.get_json(f"{INAT}/taxa", {"q": nombre_cientifico, "is_active": "true", "per_page": 5})
    resultados = d.get("results", [])
    r = next((x for x in resultados if _coincide(x, nombre_cientifico)), None)
    p = (r or {}).get("default_photo")
    if not p:
        return None
    if p.get("license_code") not in LICENCIAS:
        try:
            detalle = http.get_json(f"{INAT}/taxa/{r['id']}")["results"][0]
            p = next((tp["photo"] for tp in detalle.get("taxon_photos", [])
                      if (tp.get("photo") or {}).get("license_code") in LICENCIAS), p)
        except (http.ErrorFuente, KeyError, IndexError):
            pass
    f = _foto(p)
    return {**f, "url": p.get("medium_url") or f["miniatura"]} if f else None
