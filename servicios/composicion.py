"""Composición química por origen: extracción con IA desde los papers y verificación contra el texto fuente."""
import json
import re
import unicodedata

import config
from fuentes import http, quimica, taxonomia, texto_completo
from ia import prompts
from ia.proveedores import ErrorIA

CARPETA = config.RAIZ / "cache" / "composicion"
PALABRAS_COMPOSICION = ("essential oil", "composition", "gc-ms", "gc/ms", "chemical profile", "constituents",
                        "phytochemical", "hplc", "chemotype", "volatile", "major compounds", "content of")
TERPENOS = re.compile(
    r"nepetalacton|piperiton|ascaridol|isocitral|myrtenol|verbenol|verbenon|carveol|isopulegol|thujon|pinen|limonen|myrcen|ocimen|terpinen|terpineol|terpinolen|sabinen|carven|carvon|carvacrol|thymol|cymen|"
    r"menth|pulegon|piperiton|linalo|geraniol|nerol|citral|citronell|cineol|eucalypt|camphor|camphen|borneol|"
    r"fenchol|caryophyll|humulen|farnesen|bisabol|cadinen|germacren|elemen|copaen|selinen|guaiol|phytol|"
    r"squalen|cannabidiol|terpen|^[a-z\-]+ene$")


def normalizar(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = t.replace("’", "'").replace("–", "-").replace("—", "-").replace("−", "-")
    return re.sub(r"\s+", " ", t).strip()


def es_terpenoide(nombre: str) -> bool:
    # Clasificación por el nombre del compuesto (raíces de monoterpenos, sesquiterpenos y diterpenos)
    return bool(TERPENOS.search(normalizar(nombre)))


def _numeros(texto: str) -> list[float]:
    return [float(n.replace(",", ".")) for n in re.findall(r"\d+(?:[.,]\d+)?", texto or "")]


def candidatos(articulos: list[dict], maximo: int = 6) -> list[dict]:
    # Papers con PMID cuyo título o abstract sugiere composición química; se excluyen revisiones
    elegidos = []
    for a in articulos:
        texto = normalizar(f"{a.get('titulo', '')} {a.get('resumen', '')}")
        if a.get("pmid") and any(k in texto for k in PALABRAS_COMPOSICION) \
                and a.get("tipo_estudio") not in ("Revisión sistemática / metaanálisis", "Revisión narrativa"):
            elegidos.append(a)
    elegidos.sort(key=lambda a: (a.get("cuartil", "Q9"), -(a.get("anio") or 0)))
    return elegidos[:maximo]


def _contiene(frase: str, texto: str) -> bool:
    return bool(frase) and normalizar(frase) in texto


def verificar_muestras(crudo: dict, textos: dict[str, str], articulos: dict[str, dict]) -> list[dict]:
    # Cada dato debe traer su frase textual; si no aparece en el paper (o no contiene el dato) se descarta
    normalizados = {p: normalizar(t) for p, t in textos.items()}
    salida = []
    for m in (crudo or {}).get("muestras") or []:
        if not isinstance(m, dict):
            continue
        pmid = re.sub(r"\D", "", str(m.get("pmid", "")))
        texto = normalizados.get(pmid)
        if texto is None:
            continue
        compuestos = []
        for c in m.get("compuestos") or []:
            frase, nombre = str(c.get("frase") or ""), str(c.get("nombre") or "")
            try:
                valor = float(c.get("porcentaje"))
            except (TypeError, ValueError):
                continue
            if (_contiene(frase, texto) and normalizar(nombre) in normalizar(frase)
                    and any(abs(n - valor) < 1e-6 for n in _numeros(frase))):
                compuestos.append({"nombre": nombre, "porcentaje": valor, "frase": frase,
                                   "terpenoide": es_terpenoide(nombre)})
        if not compuestos:
            continue
        lugar = {k: str((m.get("lugar_colecta") or {}).get(k) or "") for k in ("pais", "departamento", "localidad",
                                                                                "altitud")}
        frase_lugar = str(m.get("frase_lugar") or "")
        if _contiene(frase_lugar, texto):
            fn = normalizar(frase_lugar)
            lugar = {k: (v if v and normalizar(v) in fn else "") for k, v in lugar.items()}
        else:
            lugar, frase_lugar = {k: "" for k in lugar}, ""
        metodo, frase_metodo = str(m.get("metodo_extraccion") or ""), str(m.get("frase_metodo") or "")
        if not (_contiene(frase_metodo, texto) and any(w in normalizar(frase_metodo)
                                                       for w in normalizar(metodo).split() if len(w) >= 5)):
            metodo, frase_metodo = "", ""
        tecnica, equipo, frase_equipo = (str(m.get("tecnica_analitica") or ""), str(m.get("equipo") or ""),
                                         str(m.get("frase_equipo") or ""))
        if not _contiene(frase_equipo, texto):
            tecnica, equipo, frase_equipo = "", "", ""
        else:
            fe = normalizar(frase_equipo)
            tecnica = tecnica if normalizar(tecnica).split()[:1] and normalizar(tecnica).split()[0] in fe else ""
            equipo = equipo if equipo and normalizar(equipo).split()[0] in fe else ""
        a = articulos.get(pmid, {})
        salida.append({
            "pmid": pmid, "doi": a.get("doi", ""), "revista": a.get("revista_abrev") or a.get("revista", ""),
            "anio": a.get("anio"), "cuartil": a.get("cuartil", ""), "lugar": lugar, "frase_lugar": frase_lugar,
            "parte_planta": str(m.get("parte_planta") or ""), "tipo_muestra": str(m.get("tipo_muestra") or ""),
            "metodo_extraccion": metodo, "frase_metodo": frase_metodo, "rendimiento_pct": m.get("rendimiento_pct")
            if metodo else None, "tecnica_analitica": tecnica, "equipo": equipo, "frase_equipo": frase_equipo,
            "compuestos": compuestos})
    return salida


def _leer_cache(pmid: str):
    try:
        return json.loads((CARPETA / f"{pmid}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _guardar_cache(pmid: str, muestras: list[dict]) -> None:
    CARPETA.mkdir(parents=True, exist_ok=True)
    (CARPETA / f"{pmid}.json").write_text(json.dumps(muestras, ensure_ascii=False), encoding="utf-8")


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


def contenido_principio(m: dict, nombre_en: str) -> float | None:
    v = _variantes(nombre_en)
    valores = [c["porcentaje"] for c in m["compuestos"] if normalizar(c["nombre"]) in v
               or any(x in normalizar(c["nombre"]) for x in v if len(x) >= 5)]
    return max(valores) if valores else None


def origen_texto(m: dict) -> str:
    lugar = m["lugar"]
    partes = [lugar.get("localidad"), lugar.get("departamento"), "Perú" if es_peru(m) else lugar.get("pais")]
    return ", ".join(p for p in partes if p) or "Sin dato"


def es_peru(m: dict) -> bool:
    lugar = m["lugar"]
    return normalizar(lugar.get("pais")) in ("peru", "perú") or bool(
        taxonomia.normalizar_departamento(lugar.get("departamento") or ""))


def departamento(m: dict) -> str | None:
    return taxonomia.normalizar_departamento(m["lugar"].get("departamento") or "") if es_peru(m) else None


def terpenos_total(m: dict) -> float:
    return round(sum(c["porcentaje"] for c in m["compuestos"] if c["terpenoide"]), 2)


def resumen(muestras: list[dict], nombre_principio_en: str | None) -> dict:
    # Tablas derivadas: contenido del principio mayoritario, terpenos por departamento y calidad
    filas = []
    for m in muestras:
        filas.append({"muestra": m, "origen": origen_texto(m), "departamento": departamento(m),
                      "pais": "Perú" if es_peru(m) else (m["lugar"].get("pais") or ""),
                      "principio": contenido_principio(m, nombre_principio_en) if nombre_principio_en else None,
                      "terpenos": terpenos_total(m)})
    por_dep: dict[str, list[float]] = {}
    terp_dep: dict[str, list[float]] = {}
    for f in filas:
        if f["departamento"]:
            if f["principio"] is not None:
                por_dep.setdefault(f["departamento"], []).append(f["principio"])
            if f["terpenos"]:
                terp_dep.setdefault(f["departamento"], []).append(f["terpenos"])
    media = lambda d: {k: round(sum(v) / len(v), 2) for k, v in d.items()}  # noqa: E731
    return {"filas": filas, "principio_por_departamento": media(por_dep), "terpenos_por_departamento": media(terp_dep),
            "otros_paises": [f for f in filas if not es_peru(f["muestra"]) and f["pais"] and f["principio"] is not None],
            "calidad": sorted([f for f in filas if f["principio"] is not None], key=lambda f: -f["principio"])}
