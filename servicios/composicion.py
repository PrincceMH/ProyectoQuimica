"""Composición química por origen: extracción con IA desde los papers y verificación contra el texto fuente.

Cada valor (concentración, unidad, lugar, solvente, equipo, condiciones, rendimiento, calidad) debe estar
respaldado por una frase textual presente en el resumen o en el texto completo del paper; si no, se descarta
o queda como «No reportado en el artículo». Las comparaciones solo se hacen entre grupos comparables
(misma unidad, mismo tipo de muestra y, entre departamentos, método analítico compatible).
"""
import json
import re
import unicodedata

import config
from fuentes import http, quimica, taxonomia, texto_completo
from fuentes.bases import NO_REPORTADO
from ia import prompts
from ia.proveedores import ErrorIA

CARPETA = config.RAIZ / "cache" / "composicion"
# Versión del esquema de la caché por paper: al cambiar, los resultados viejos se regeneran
VERSION_CACHE = 2
PALABRAS_COMPOSICION = ("essential oil", "composition", "gc-ms", "gc/ms", "chemical profile", "constituents",
                        "phytochemical", "hplc", "chemotype", "volatile", "major compounds", "content of")
TERPENOS = re.compile(
    r"nepetalacton|piperiton|ascaridol|isocitral|myrtenol|verbenol|verbenon|carveol|isopulegol|thujon|pinen|limonen|myrcen|ocimen|terpinen|terpineol|terpinolen|sabinen|carven|carvon|carvacrol|thymol|cymen|"
    r"menth|pulegon|piperiton|linalo|geraniol|nerol|citral|citronell|cineol|eucalypt|camphor|camphen|borneol|"
    r"fenchol|caryophyll|humulen|farnesen|bisabol|cadinen|germacren|elemen|copaen|selinen|guaiol|phytol|"
    r"squalen|cannabidiol|terpen|^[a-z\-]+ene$")

NOTA_CONCENTRACION = ("La concentración de un compuesto no equivale a actividad biológica, eficacia terapéutica "
                      "ni calidad de la muestra.")
SIN_EVIDENCIA = "No se encontró evidencia científica suficiente bajo los criterios de búsqueda establecidos"
SIN_EVIDENCIA_DEPARTAMENTO = ("No se encontró evidencia científica suficiente para determinar qué departamento "
                              "del Perú presenta la mayor concentración de este compuesto")
SIN_EVIDENCIA_TERPENOS = ("No se encontró evidencia científica suficiente para determinar qué departamento "
                          "del Perú presenta el mayor contenido total de terpenos y terpenoides")

FAMILIAS = ("monoterpeno", "sesquiterpeno", "terpenoide", "terpeno", "flavonoide", "alcaloide",
            "compuesto fenólico", "otro")
TERPENICAS = ("monoterpeno", "sesquiterpeno", "terpenoide", "terpeno")
# Tipo de muestra: categoría → palabras clave (español o inglés); el orden importa (hidroalcohólico antes que etanólico)
TIPOS_MUESTRA = {
    "aceite esencial": ("aceite esencial", "essential oil"), "aceite fijo": ("aceite fijo", "fixed oil"),
    "extracto hidroalcohólico": ("hidroalcoh", "hydroalcoh", "hydroethanol"),
    "extracto etanólico": ("etanol", "ethanol"), "extracto metanólico": ("metanol", "methanol"),
    "extracto acuoso": ("acuoso", "aqueous"), "fracción": ("fraccion", "fraction"),
    "compuesto aislado": ("aislado", "isolated"), "infusión": ("infusion",), "solución": ("solucion", "solution"),
    "extracto total/crudo": ("crudo", "total", "crude"), "otro": ("otro", "other"),
}
# Técnicas de extracción: etiqueta en español → raíces que deben aparecer en la frase del paper (en inglés)
TECNICAS_EXTRACCION = {
    "hidrodestilación": ("hydrodistill", "hydro-distill", "clevenger"), "arrastre de vapor": ("steam",),
    "maceración": ("macerat",), "soxhlet": ("soxhlet",), "ultrasonido": ("ultrason", "sonicat"),
    "microondas": ("microwave",), "fluidos supercríticos": ("supercritical",), "prensado en frío": ("cold press",
                                                                                                     "cold-press"),
    "percolación": ("percolat",), "decocción": ("decoct",), "infusión": ("infus",),
    "solventes": ("solvent", "extracted with"),
}
DIMENSIONES_CALIDAD = {
    "concentracion": "Mayor concentración del principio activo", "rendimiento": "Mayor rendimiento de extracción",
    "pureza": "Mayor pureza", "actividad_biologica": "Mayor actividad biológica",
    "otro": "Mayor calidad según el criterio del artículo",
}


def normalizar(texto: str) -> str:
    t = unicodedata.normalize("NFKD", str(texto or ""))
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = t.replace("’", "'").replace("–", "-").replace("—", "-").replace("−", "-")
    return re.sub(r"\s+", " ", t).strip()


def _compacto(texto: str) -> str:
    return re.sub(r"[^a-z0-9%]", "", normalizar(texto))


def es_terpenoide(nombre: str) -> bool:
    # Clasificación por el nombre del compuesto (raíces de monoterpenos, sesquiterpenos y diterpenos)
    return bool(TERPENOS.search(normalizar(nombre)))


def _numeros(texto: str) -> list[float]:
    return [float(n.replace(",", ".")) for n in re.findall(r"\d+(?:[.,]\d+)?", str(texto or ""))]


def _numero(v) -> float | None:
    try:
        return float(str(v).replace(",", ".")) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _numero_en(valor: float, frase: str) -> bool:
    return any(abs(n - valor) < 1e-6 for n in _numeros(frase))


def _respaldado(valor, frase: str) -> bool:
    # Un valor textual debe aparecer en la frase; uno numérico, con todos sus números
    v = str(valor or "").strip()
    if not v or not frase:
        return False
    numeros = _numeros(v)
    if numeros:
        return all(_numero_en(n, frase) for n in numeros)
    return _compacto(v) in _compacto(frase)


def _unidad_respaldada(unidad: str, frase: str) -> bool:
    u = _compacto(unidad)
    if not u:
        return False
    f = _compacto(frase)
    if u == "%":
        return "%" in f or "percent" in f
    return u in f or _compacto(unidad.split()[0]) in f


def candidatos(articulos: list[dict], maximo: int = 6) -> list[dict]:
    # Papers con PMID cuyo título o abstract sugiere composición química; se excluyen revisiones
    elegidos, vistos = [], set()
    for a in articulos:
        texto = normalizar(f"{a.get('titulo', '')} {a.get('resumen', '')}")
        if a.get("pmid") and a["pmid"] not in vistos and any(k in texto for k in PALABRAS_COMPOSICION) \
                and a.get("tipo_estudio") not in ("Revisión sistemática / metaanálisis", "Revisión narrativa"):
            vistos.add(a["pmid"])
            elegidos.append(a)
    elegidos.sort(key=lambda a: (a.get("cuartil", "Q9"), -(a.get("anio") or 0)))
    return elegidos[:maximo]


def _contiene(frase: str, texto: str) -> bool:
    return bool(frase) and normalizar(frase) in texto


def familia_quimica(nombre: str, propuesta: str = "") -> str:
    p = normalizar(propuesta)
    for f in FAMILIAS:
        if p and (p == normalizar(f) or p.startswith(normalizar(f))):
            return f
    if "fenol" in p or "phenol" in p:
        return "compuesto fenólico"
    return "terpenoide" if es_terpenoide(nombre) else "otro"


def tipo_muestra(valor: str) -> str:
    v = normalizar(valor)
    if not v:
        return ""
    for tipo, claves in TIPOS_MUESTRA.items():
        if v == normalizar(tipo) or any(normalizar(k) in v for k in claves):
            return tipo
    return "otro"


def _tecnica_respaldada(tecnica: str, texto_paper: str, frase: str) -> bool:
    t, f = normalizar(tecnica), normalizar(frase)
    if not t or not f:
        return False
    for etiqueta, raices in TECNICAS_EXTRACCION.items():
        if normalizar(etiqueta) in t:  # técnica conocida: su nombre en inglés debe estar en la frase
            return any(r in f for r in raices)
    return _respaldado(texto_paper, frase) or any(w in f for w in t.split() if len(w) >= 5)


def verificar_muestras(crudo: dict, textos: dict[str, str], articulos: dict[str, dict]) -> list[dict]:
    # Cada dato debe traer su frase textual; si no aparece en el paper (o no contiene el dato) se descarta
    normalizados = {p: normalizar(t) for p, t in textos.items()}
    resumenes = {p: normalizar(f"{a.get('titulo', '')}\n{a.get('resumen', '')}") for p, a in articulos.items()}
    salida = []
    for m in (crudo or {}).get("muestras") or []:
        if not isinstance(m, dict):
            continue
        pmid = re.sub(r"\D", "", str(m.get("pmid", "")))
        texto = normalizados.get(pmid)
        if texto is None:
            continue

        def origen(frase: str) -> str:
            # Trazabilidad: del resumen si la frase está en él; si no, del texto completo (PMC)
            return "resumen" if _contiene(frase, resumenes.get(pmid, "")) else "texto completo"

        def citada(clave: str) -> str:
            frase = str(m.get(clave) or "")
            return frase if _contiene(frase, texto) else ""

        compuestos = []
        for c in m.get("compuestos") or []:
            if not isinstance(c, dict):
                continue
            frase, nombre = str(c.get("frase") or ""), str(c.get("nombre") or "")
            valor = _numero(c.get("concentracion", c.get("porcentaje")))
            if valor is None or not (_contiene(frase, texto) and normalizar(nombre) in normalizar(frase)
                                     and _numero_en(valor, frase)):
                continue
            unidad = str(c.get("unidad") or ("%" if c.get("porcentaje") is not None else "")).strip()
            unidad = unidad if _unidad_respaldada(unidad, frase) else ""
            familia = familia_quimica(nombre, c.get("familia") or "")
            compuestos.append({"nombre": nombre, "familia": familia, "concentracion": valor, "unidad": unidad,
                               "porcentaje": valor if unidad == "%" else None, "frase": frase,
                               "terpenoide": familia in TERPENICAS or es_terpenoide(nombre),
                               "origen_dato": origen(frase)})
        if not compuestos:
            continue

        claves_lugar = ("pais", "departamento", "provincia", "distrito", "localidad", "altitud")
        frase_lugar = citada("frase_lugar")
        lugar = {k: str((m.get("lugar_colecta") or {}).get(k) or "") for k in claves_lugar}
        lugar = {k: (v if frase_lugar and normalizar(v) in normalizar(frase_lugar) else "") for k, v in lugar.items()}

        frase_muestra, frase_metodo, frase_rend = citada("frase_muestra"), citada("frase_metodo"), \
            citada("frase_rendimiento")
        frases_ext = " || ".join(x for x in (frase_metodo, frase_rend, frase_muestra) if x)

        def ext(clave: str) -> str:
            v = str(m.get(clave) or "").strip()
            return v if _respaldado(v, frases_ext) else ""

        metodo = str(m.get("metodo_extraccion") or "")
        if not _tecnica_respaldada(metodo, str(m.get("metodo_texto") or ""), frase_metodo):
            metodo = ""
        rendimiento = _numero(m.get("rendimiento", m.get("rendimiento_pct")))
        rendimiento = rendimiento if rendimiento is not None and _numero_en(rendimiento, frases_ext) else None
        unidad_rend = str(m.get("unidad_rendimiento") or ("%" if rendimiento is not None else "")).strip()
        if rendimiento is None or not _unidad_respaldada(unidad_rend, frases_ext):
            unidad_rend = ""

        frase_equipo = citada("frase_equipo")

        def ana(clave: str) -> str:
            v = str(m.get(clave) or "").strip()
            return v if _respaldado(v, frase_equipo) else ""

        ident = ana("tecnica_identificacion") or ana("tecnica_analitica")
        cuant = ana("tecnica_cuantificacion")

        calidad = []
        for q in m.get("calidad") or []:
            if not isinstance(q, dict):
                continue
            frase, dim = str(q.get("frase") or ""), str(q.get("dimension") or "")
            resultado = str(q.get("resultado") or "")
            if (_contiene(frase, texto) and dim in DIMENSIONES_CALIDAD and str(q.get("criterio") or "").strip()
                    and all(_numero_en(n, frase) for n in _numeros(resultado))):
                calidad.append({"dimension": dim, "criterio": str(q["criterio"]), "resultado": resultado,
                                "frase": frase, "origen_dato": origen(frase)})
        citas = lambda clave, campo: [  # noqa: E731
            {campo: str(x.get(campo) or ""), "frase": str(x["frase"]), "origen_dato": origen(str(x["frase"]))}
            for x in m.get(clave) or [] if isinstance(x, dict) and _contiene(str(x.get("frase") or ""), texto)]

        a = articulos.get(pmid, {})
        doi = a.get("doi", "")
        salida.append({
            "pmid": pmid, "doi": doi, "revista": a.get("revista_abrev") or a.get("revista", ""),
            "anio": a.get("anio"), "cuartil": a.get("cuartil", ""),
            "enlace": f"https://doi.org/{doi}" if doi else f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
            "lugar": lugar, "frase_lugar": frase_lugar,
            "parte_planta": str(m.get("parte_planta") or ""), "tipo_muestra": tipo_muestra(m.get("tipo_muestra")),
            "solvente": ext("solvente"), "concentracion_solvente": ext("concentracion_solvente"),
            "frase_muestra": frase_muestra,
            "metodo_extraccion": metodo, "frase_metodo": frase_metodo, "equipo_extraccion": ext("equipo_extraccion"),
            "temperatura": ext("temperatura"), "tiempo": ext("tiempo"), "rendimiento": rendimiento,
            "unidad_rendimiento": unidad_rend, "rendimiento_pct": rendimiento if unidad_rend == "%" else None,
            "frase_rendimiento": frase_rend,
            "tecnica_identificacion": ident, "tecnica_cuantificacion": cuant,
            "tecnica_analitica": " / ".join(dict.fromkeys(x for x in (ident, cuant) if x)),
            "instrumento": ana("instrumento"), "equipo": ana("equipo"), "frase_equipo": frase_equipo,
            "compuestos": compuestos, "calidad": calidad, "factores": citas("factores", "factor"),
            "comparacion_tecnicas": citas("comparacion_tecnicas", "conclusion"),
            "origen_frases": {k: origen(v) for k, v in (("frase_lugar", frase_lugar), ("frase_muestra", frase_muestra),
                                                         ("frase_metodo", frase_metodo), ("frase_rendimiento", frase_rend),
                                                         ("frase_equipo", frase_equipo)) if v},
            "origen_dato": "texto completo" if any(c["origen_dato"] == "texto completo" for c in compuestos)
            else "resumen"})
    return salida


def normalizar_muestra(m: dict) -> dict:
    # Compatibilidad con fichas en caché de versiones anteriores: lo que falta queda «no reportado»
    m = dict(m)
    m["lugar"] = {k: str((m.get("lugar") or {}).get(k) or "") for k in ("pais", "departamento", "provincia",
                                                                         "distrito", "localidad", "altitud")}
    for k in ("doi", "revista", "cuartil", "frase_lugar", "parte_planta", "solvente", "concentracion_solvente",
              "frase_muestra", "metodo_extraccion", "frase_metodo", "equipo_extraccion", "temperatura", "tiempo",
              "frase_rendimiento", "tecnica_analitica", "tecnica_cuantificacion", "instrumento", "equipo",
              "frase_equipo"):
        m[k] = str(m.get(k) or "")
    m["tipo_muestra"] = tipo_muestra(m.get("tipo_muestra"))
    m.setdefault("tecnica_identificacion", m["tecnica_analitica"])
    if m.get("rendimiento") is None and m.get("rendimiento_pct") is not None:
        m["rendimiento"], m["unidad_rendimiento"] = m["rendimiento_pct"], "%"
    m.setdefault("rendimiento", None)
    m["unidad_rendimiento"] = str(m.get("unidad_rendimiento") or "")
    pmid = str(m.get("pmid") or "")
    m["pmid"] = pmid
    m.setdefault("enlace", f"https://doi.org/{m['doi']}" if m["doi"] else
                 (f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else ""))
    for k in ("calidad", "factores", "comparacion_tecnicas"):
        m[k] = list(m.get(k) or [])
    m["origen_frases"] = dict(m.get("origen_frases") or {})
    comps = []
    for c in m.get("compuestos") or []:
        c = dict(c)
        c["concentracion"] = _numero(c.get("concentracion", c.get("porcentaje")))
        c["unidad"] = str(c.get("unidad") if "unidad" in c else ("%" if c.get("porcentaje") is not None else ""))
        c["familia"] = c.get("familia") or familia_quimica(c.get("nombre", ""))
        c.setdefault("terpenoide", c["familia"] in TERPENICAS or es_terpenoide(c.get("nombre", "")))
        c.setdefault("porcentaje", c["concentracion"] if c["unidad"] == "%" else None)
        c.setdefault("origen_dato", NO_REPORTADO)
        c["frase"] = str(c.get("frase") or "")
        comps.append(c)
    m["compuestos"] = comps
    m.setdefault("origen_dato", NO_REPORTADO)
    return m


def _leer_cache(pmid: str):
    try:
        datos = json.loads((CARPETA / f"{pmid}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    # Caché de una versión anterior del esquema (lista sin versión): se regenera
    if not isinstance(datos, dict) or datos.get("version") != VERSION_CACHE:
        return None
    return datos.get("muestras") or []


def _guardar_cache(pmid: str, muestras: list[dict]) -> None:
    CARPETA.mkdir(parents=True, exist_ok=True)
    (CARPETA / f"{pmid}.json").write_text(json.dumps({"version": VERSION_CACHE, "muestras": muestras},
                                                     ensure_ascii=False), encoding="utf-8")


def extraer(proveedor, articulos: list[dict], nombre: str, progreso=None, por_llamada: int = 2) -> tuple[list[dict], dict]:
    # La extracción por paper se guarda en caché (los modelos gratuitos tienen límites de uso)
    avisar = progreso or (lambda _t: None)
    muestras, errores = [], {}
    pendientes = []
    for a in articulos:
        previo = _leer_cache(a["pmid"])
        if previo is not None:
            muestras += previo
        else:
            pendientes.append(a)
    if not proveedor.disponible:
        return muestras, {"ia": "Sin clave de API"} if pendientes else {}
    for i in range(0, len(pendientes), por_llamada):
        lote = pendientes[i:i + por_llamada]
        avisar(f"Composición por origen (IA): papers {i + 1}-{i + len(lote)} de {len(pendientes)}")
        textos = {a["pmid"]: f"{a['titulo']}\n{a.get('resumen', '')}\n"
                             f"{texto_completo.texto_pmc(a.get('pmcid', ''), 9000)}" for a in lote}
        contenido = json.dumps({"planta": nombre, "papers": [{"pmid": p, "texto": t[:11000]}
                                                              for p, t in textos.items()]}, ensure_ascii=False)
        try:
            crudo = proveedor.generar_json(prompts.COMPOSICION, "DATOS:\n" + contenido)
        except (ErrorIA, http.ErrorFuente) as e:
            errores["ia"] = str(e)
            continue
        verificadas = verificar_muestras(crudo, textos, {a["pmid"]: a for a in lote})
        for a in lote:
            propias = [m for m in verificadas if m["pmid"] == a["pmid"]]
            _guardar_cache(a["pmid"], propias)
            muestras += propias
    return muestras, errores


def _variantes(nombre_en: str) -> set[str]:
    return {normalizar(v) for v in quimica.variantes_nombre(nombre_en)} | {normalizar(nombre_en)}


def _es_compuesto(c: dict, variantes: set[str]) -> bool:
    n = normalizar(c["nombre"])
    return n in variantes or any(x in n for x in variantes if len(x) >= 5)


def contenido_principio(m: dict, nombre_en: str) -> float | None:
    v = _variantes(nombre_en)
    valores = [c["porcentaje"] for c in m["compuestos"] if c.get("porcentaje") is not None and _es_compuesto(c, v)]
    return max(valores) if valores else None


def origen_texto(m: dict) -> str:
    lugar = m["lugar"]
    partes = [lugar.get("localidad"), lugar.get("distrito"), lugar.get("provincia"), lugar.get("departamento"),
              "Perú" if es_peru(m) else lugar.get("pais")]
    return ", ".join(dict.fromkeys(p for p in partes if p)) or "Sin dato"


def es_peru(m: dict) -> bool:
    lugar = m["lugar"]
    return normalizar(lugar.get("pais")) in ("peru", "perú") or bool(
        taxonomia.normalizar_departamento(lugar.get("departamento") or ""))


def departamento(m: dict) -> str | None:
    return taxonomia.normalizar_departamento(m["lugar"].get("departamento") or "") if es_peru(m) else None


def terpenos_total(m: dict) -> float:
    return round(sum(c["porcentaje"] for c in m["compuestos"] if c["terpenoide"] and c.get("porcentaje") is not None), 2)


# --- Comparabilidad ---
def familia_metodo(m: dict) -> str:
    # Familia del método analítico (GC, LC, UV-Vis, RMN); "" si no se reporta
    t = normalizar(f"{m.get('tecnica_cuantificacion', '')} {m.get('tecnica_identificacion', '')} "
                   f"{m.get('tecnica_analitica', '')}")
    if re.search(r"(?<![a-z])gc|gas chromat|cromatografia de gases", t):
        return "GC"
    if re.search(r"hplc|uplc|(?<![a-z])lc(?![a-z])|liquid chromat|cromatografia liquida", t):
        return "LC"
    if re.search(r"uv-vis|spectrophotomet|espectrofotomet", t):
        return "UV-Vis"
    if re.search(r"nmr|rmn", t):
        return "RMN"
    return ""


def grupo_comparable(m: dict, c: dict) -> tuple[str, str] | None:
    # Solo se ordenan juntos valores con la misma unidad y el mismo tipo de muestra
    if c.get("concentracion") is None or not c.get("unidad") or not m.get("tipo_muestra"):
        return None
    return normalizar(c["unidad"]), m["tipo_muestra"]


def compuesto_mayoritario(m: dict) -> dict | None:
    # Compuesto de mayor concentración de la muestra, dentro de la unidad más usada en ella
    comps = [c for c in m["compuestos"] if c.get("concentracion") is not None and c.get("unidad")]
    if not comps:
        return None
    unidades = [normalizar(c["unidad"]) for c in comps]
    unidad = max(set(unidades), key=unidades.count)
    return max((c for c in comps if normalizar(c["unidad"]) == unidad), key=lambda c: c["concentracion"])


def referencias(muestras: list[dict]) -> dict[str, dict]:
    # Numeración de las referencias en el orden en que aparecen
    refs: dict[str, dict] = {}
    for m in muestras:
        clave = m.get("pmid") or m.get("doi")
        if clave and clave not in refs:
            refs[clave] = {"n": len(refs) + 1, "url": m.get("enlace", ""), "pmid": m.get("pmid", ""),
                           "texto": " · ".join(str(x) for x in (
                               f"PMID {m['pmid']}" if m.get("pmid") else "", m.get("doi") and f"DOI {m['doi']}",
                               f"{m.get('revista', '')} {m.get('anio') or ''}".strip(),
                               m.get("cuartil") or "Sin cuartil") if x)}
    return refs


def _ref(m: dict, refs: dict) -> dict:
    r = refs.get(m.get("pmid") or m.get("doi")) or {"n": "", "url": m.get("enlace", "")}
    return {"ref": f"[{r['n']}]", "enlace": r["url"]}


def _origen_frase(m: dict, clave: str) -> str:
    return (m.get("origen_frases") or {}).get(clave) or NO_REPORTADO


def _o_nr(valor) -> str:
    return str(valor) if valor not in (None, "") else NO_REPORTADO


def _valor(c_valor, unidad: str) -> str:
    return f"{c_valor:g} {unidad}".strip() if c_valor is not None else NO_REPORTADO


def principios_mayoritarios(muestras: list[dict], refs: dict | None = None) -> list[dict]:
    # Grupos comparables (unidad + tipo de muestra) ordenados por abundancia; el primero de cada grupo es el mayoritario
    refs = refs if refs is not None else referencias(muestras)
    grupos: dict = {}
    for m in muestras:
        for c in m["compuestos"]:
            clave = grupo_comparable(m, c) or ("", "")
            grupos.setdefault(clave, []).append({
                "compuesto": c["nombre"], "familia": c.get("familia") or "otro", "concentracion": c["concentracion"],
                "unidad": c.get("unidad") or NO_REPORTADO, "parte": _o_nr(m.get("parte_planta")),
                "tipo_muestra": _o_nr(m.get("tipo_muestra")), "origen": origen_texto(m),
                "origen_dato": c.get("origen_dato") or NO_REPORTADO, "frase": c.get("frase", ""),
                "pmid": m.get("pmid", ""), **_ref(m, refs)})
    salida = []
    for clave, filas in grupos.items():
        comparable = clave != ("", "")
        if comparable:
            filas.sort(key=lambda f: -(f["concentracion"] or 0))
        for i, f in enumerate(filas):
            f["mayoritario"] = comparable and i == 0
        salida.append({"comparable": comparable, "unidad": filas[0]["unidad"] if comparable else "",
                       "tipo_muestra": clave[1], "filas": filas,
                       "etiqueta": (f"{filas[0]['unidad']} · {clave[1]}" if comparable
                                    else "Sin unidad o tipo de muestra reportado (no se ordena)")})
    salida.sort(key=lambda g: (not g["comparable"], -len(g["filas"])))
    return salida


def _compuesto_objetivo(muestras: list[dict], compuesto_en: str | None) -> tuple[str, set[str]] | None:
    if compuesto_en:
        return compuesto_en, _variantes(compuesto_en)
    mayores = [normalizar(c["nombre"]) for c in filter(None, map(compuesto_mayoritario, muestras))]
    if not mayores:
        return None
    nombre = max(set(mayores), key=mayores.count)
    return nombre, {nombre}


def _mejor_grupo(entradas: list[dict], clave, distinto: str = "departamento") -> list[dict]:
    # Grupo comparable con más elementos distintos (departamentos o muestras)
    grupos: dict = {}
    for e in entradas:
        grupos.setdefault(clave(e), []).append(e)
    return max(grupos.values(), key=lambda g: (len({e[distinto] for e in g}), len(g)), default=[])


def _destacar(grupo: list[dict]) -> dict | None:
    # Solo con ≥2 departamentos con resultados comparables
    if len({e["departamento"] for e in grupo}) < 2:
        return None
    mejor = max(grupo, key=lambda e: e["valor"])
    return {**mejor, "n_departamentos": len({e["departamento"] for e in grupo})}


def comparar_departamentos(muestras: list[dict], compuesto_en: str | None = None, refs: dict | None = None) -> dict:
    refs = refs if refs is not None else referencias(muestras)
    peru = [m for m in muestras if es_peru(m)]
    filas = []
    for m in peru:
        mayor = compuesto_mayoritario(m)
        lugar = m["lugar"]
        filas.append({"departamento": departamento(m) or NO_REPORTADO,
                      "localidad": ", ".join(x for x in (lugar.get("provincia"), lugar.get("distrito"),
                                                         lugar.get("localidad")) if x) or NO_REPORTADO,
                      "compuesto": mayor["nombre"] if mayor else NO_REPORTADO,
                      "concentracion": _valor(mayor["concentracion"], mayor["unidad"]) if mayor else NO_REPORTADO,
                      "tipo_muestra": _o_nr(m.get("tipo_muestra")),
                      "tecnica": _o_nr(m.get("tecnica_analitica")), "pmid": m.get("pmid", ""), **_ref(m, refs)})
    objetivo = _compuesto_objetivo(muestras, compuesto_en)
    entradas = []
    if objetivo:
        for m in peru:
            dep, metodo = departamento(m), familia_metodo(m)
            for c in m["compuestos"]:
                if dep and metodo and grupo_comparable(m, c) and _es_compuesto(c, objetivo[1]):
                    entradas.append({"departamento": dep, "valor": c["concentracion"], "unidad": c["unidad"],
                                     "tipo_muestra": m["tipo_muestra"], "metodo": metodo, "pmid": m.get("pmid", ""),
                                     **_ref(m, refs)})
    grupo = _mejor_grupo(entradas, lambda e: (normalizar(e["unidad"]), e["tipo_muestra"], e["metodo"]))
    terp = []
    for m in peru:
        dep, metodo = departamento(m), familia_metodo(m)
        if dep and metodo and m.get("tipo_muestra") and any(c["terpenoide"] and c.get("porcentaje") is not None
                                                             for c in m["compuestos"]):
            terp.append({"departamento": dep, "valor": terpenos_total(m), "unidad": "%",
                         "tipo_muestra": m["tipo_muestra"], "metodo": metodo, "pmid": m.get("pmid", ""),
                         **_ref(m, refs)})
    grupo_t = _mejor_grupo(terp, lambda e: (e["tipo_muestra"], e["metodo"]))
    destacado, destacado_t = _destacar(grupo), _destacar(grupo_t)
    if grupo:
        mapa = {}
        for e in grupo:
            mapa[e["departamento"]] = max(mapa.get(e["departamento"], 0), e["valor"])
        etiqueta = grupo[0]["unidad"]
    else:
        mapa, etiqueta = {}, "muestra(s)"
        for m in peru:
            if departamento(m):
                mapa[departamento(m)] = mapa.get(departamento(m), 0) + 1
    factores = [{**x, "departamento": departamento(m) or NO_REPORTADO, **_ref(m, refs)}
                for m in peru for x in m.get("factores") or []]
    return {"filas": filas, "compuesto": objetivo[0] if objetivo else "", "grafico": grupo,
            "destacado": destacado, "mensaje": "" if destacado else SIN_EVIDENCIA_DEPARTAMENTO,
            "terpenos": grupo_t, "destacado_terpenos": destacado_t,
            "mensaje_terpenos": "" if destacado_t else SIN_EVIDENCIA_TERPENOS,
            "mapa": mapa, "etiqueta_mapa": etiqueta, "factores": factores,
            "otros_paises": [m for m in muestras if not es_peru(m) and m["lugar"].get("pais")]}


def _conclusion_mayor(entradas: list[dict], criterio: str) -> str:
    if len(entradas) < 2:
        return ""
    e = max(entradas, key=lambda x: x["valor"])
    return f"{e['origen']} ({e['valor']:g} {e['unidad']}) {e['ref']} — criterio: {criterio}"


def calidad(muestras: list[dict], compuesto_en: str | None = None, refs: dict | None = None) -> list[dict]:
    # Dimensiones separadas; cada conclusión nombra su criterio y su referencia. La calidad nunca se
    # deduce solo de la concentración.
    refs = refs if refs is not None else referencias(muestras)
    objetivo = _compuesto_objetivo(muestras, compuesto_en)
    salida = []
    conc = []
    if objetivo:
        for m in muestras:
            for c in m["compuestos"]:
                if grupo_comparable(m, c) and _es_compuesto(c, objetivo[1]):
                    conc.append({"muestra": id(m), "origen": origen_texto(m), "valor": c["concentracion"], "unidad": c["unidad"],
                                 "tipo_muestra": m["tipo_muestra"], "resultado": _valor(c["concentracion"], c["unidad"]),
                                 "frase": c.get("frase", ""), "pmid": m.get("pmid", ""), **_ref(m, refs)})
    rend = [{"muestra": id(m), "origen": origen_texto(m), "valor": m["rendimiento"], "unidad": m["unidad_rendimiento"],
             "tipo_muestra": m.get("tipo_muestra") or NO_REPORTADO,
             "resultado": _valor(m["rendimiento"], m["unidad_rendimiento"]), "frase": m.get("frase_rendimiento")
             or m.get("frase_metodo", ""), "pmid": m.get("pmid", ""), **_ref(m, refs)}
            for m in muestras if m.get("rendimiento") is not None and m.get("unidad_rendimiento")]
    for clave, entradas, base in (("concentracion", conc, f"concentración de {objetivo[0] if objetivo else ''}"),
                                  ("rendimiento", rend, "rendimiento de extracción")):
        grupo = _mejor_grupo(entradas, lambda e: (normalizar(e["unidad"]), e["tipo_muestra"]), distinto="muestra")
        criterio = (f"{base} en {grupo[0]['unidad']}, {grupo[0]['tipo_muestra']}" if grupo else base)
        salida.append({"clave": clave, "titulo": DIMENSIONES_CALIDAD[clave], "criterio": criterio,
                       "filas": [{**e, "criterio": criterio} for e in entradas],
                       "conclusion": _conclusion_mayor(grupo, criterio)})
    for clave in ("pureza", "actividad_biologica", "otro"):
        filas = [{"origen": origen_texto(m), "criterio": q["criterio"], "resultado": q.get("resultado") or "",
                  "frase": q["frase"], "pmid": m.get("pmid", ""), **_ref(m, refs)}
                 for m in muestras for q in m.get("calidad") or [] if q.get("dimension") == clave]
        salida.append({"clave": clave, "titulo": DIMENSIONES_CALIDAD[clave],
                       "criterio": "según lo declarado en cada artículo", "filas": filas, "conclusion": ""})
    for d in salida:
        d["mensaje"] = "" if d["filas"] else SIN_EVIDENCIA
    return salida


def extracciones(muestras: list[dict], refs: dict | None = None) -> dict:
    refs = refs if refs is not None else referencias(muestras)
    filas = []
    for m in muestras:
        mayores = sorted((c for c in m["compuestos"] if c.get("concentracion") is not None),
                         key=lambda c: -c["concentracion"])[:3]
        filas.append({"tecnica": _o_nr(m.get("metodo_extraccion")), "equipo": _o_nr(m.get("equipo_extraccion")),
                      "solvente": _o_nr(" ".join(x for x in (m.get("solvente"), m.get("concentracion_solvente"))
                                                if x)),
                      "temperatura": _o_nr(m.get("temperatura")), "tiempo": _o_nr(m.get("tiempo")),
                      "rendimiento": _valor(m.get("rendimiento"), m.get("unidad_rendimiento") or ""),
                      "parte": _o_nr(m.get("parte_planta")), "tipo_muestra": _o_nr(m.get("tipo_muestra")),
                      "principios": ", ".join(c["nombre"] for c in mayores) or NO_REPORTADO,
                      "origen": origen_texto(m), "origen_dato": _origen_frase(m, "frase_metodo"),
                      "pmid": m.get("pmid", ""), **_ref(m, refs)})
    comparaciones = [{**x, "pmid": m.get("pmid", ""), **_ref(m, refs)}
                     for m in muestras for x in m.get("comparacion_tecnicas") or []]
    return {"filas": filas, "comparaciones": comparaciones}


def instrumentacion(muestras: list[dict], refs: dict | None = None) -> list[dict]:
    refs = refs if refs is not None else referencias(muestras)
    filas = []
    for m in muestras:
        mayor = compuesto_mayoritario(m)
        filas.append({"compuesto": mayor["nombre"] if mayor else NO_REPORTADO,
                      "extraccion": _o_nr(m.get("metodo_extraccion")), "tipo_muestra": _o_nr(m.get("tipo_muestra")),
                      "identificacion": _o_nr(m.get("tecnica_identificacion")),
                      "cuantificacion": _o_nr(m.get("tecnica_cuantificacion")),
                      "instrumento": _o_nr(m.get("instrumento")), "marca_modelo": _o_nr(m.get("equipo")),
                      "resultado": _valor(mayor["concentracion"], mayor["unidad"]) if mayor else NO_REPORTADO,
                      "origen_dato": _origen_frase(m, "frase_equipo"), "pmid": m.get("pmid", ""), **_ref(m, refs)})
    return filas


def analizar(muestras: list[dict], compuesto_en: str | None = None) -> dict:
    # Todas las tablas de la sección de composición (pantalla, PDF y Markdown)
    muestras = [normalizar_muestra(m) for m in muestras or []]
    refs = referencias(muestras)
    return {"muestras": muestras, "referencias": refs,
            "principios": principios_mayoritarios(muestras, refs),
            "departamentos": comparar_departamentos(muestras, compuesto_en, refs),
            "calidad": calidad(muestras, compuesto_en, refs),
            "extraccion": extracciones(muestras, refs), "instrumentacion": instrumentacion(muestras, refs)}
