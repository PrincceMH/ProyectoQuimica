"""Nivel de evidencia y verificación de referencias (propiedades medicinales y plantas por enfermedad)."""
import re

from servicios import composicion

NO_REPORTADO = "No reportado en el artículo"
NO_DETERMINADO = "No determinado"
# De mayor a menor nivel
NIVELES = ("Metaanálisis", "Revisión sistemática", "Ensayo clínico en humanos", "In vivo", "In vitro",
           NO_DETERMINADO)
CLINICA, PRECLINICA, SIN_DETERMINAR = "Evidencia clínica", "Evidencia preclínica", "Evidencia no determinada"
AVISO_PRECLINICO = "Actividad observada en laboratorio/modelo animal — no comprobada en humanos"
AVISO_NO_DETERMINADO = "Nivel de evidencia no determinado — no comprobada en humanos"
MIN_FRAGMENTO = 20

_ENSAYOS = {"Randomized Controlled Trial", "Clinical Trial", "Clinical Trial, Phase I", "Clinical Trial, Phase II",
            "Clinical Trial, Phase III", "Clinical Trial, Phase IV", "Controlled Clinical Trial", "Pragmatic Clinical Trial"}
# Palabras del propio texto del paper que respaldan una clasificación propuesta por la IA
_PALABRAS = {
    "Ensayo clínico en humanos": ("randomized", "randomised", "clinical trial", "placebo", "patients", "participants",
                                  "volunteers"),
    "In vivo": ("in vivo", "rats", "mice", "mouse", "murine", "wistar", "rabbit", "zebrafish", "animal model"),
    "In vitro": ("in vitro", "cell line", "cells", "strains", "ic50", "mic ", "dpph", "assay"),
}
_HUMANOS = ("patients", "participants", "volunteers", "humans", "clinical trial", "randomized", "randomised")
# Nombres aceptados en la respuesta de la IA para cada nivel
_SINONIMOS_NIVEL = {"in vitro": "In vitro", "in vivo": "In vivo", "animales": "In vivo", "animal": "In vivo",
                    "ensayo clinico en humanos": "Ensayo clínico en humanos", "ensayo clinico": "Ensayo clínico en humanos",
                    "humanos": "Ensayo clínico en humanos", "revision sistematica": "Revisión sistemática",
                    "metaanalisis": "Metaanálisis", "meta-analisis": "Metaanálisis"}

CAMPOS_PROPIEDAD = ("descripcion", "principio_activo", "parte_planta", "preparacion", "metodo", "resultados")
CAMPOS_ENFERMEDAD = ("principios_activos", "actividad", "mecanismo", "preparacion", "resultados", "toxicidad")


def texto_articulo(a: dict) -> str:
    return composicion.normalizar(f"{a.get('titulo', '')} {a.get('resumen', '')}")


def nivel_articulo(a: dict, propuesto_ia: str = "") -> str:
    # 1) tipos de publicación de PubMed, 2) clasificación por MeSH y abstract (pubmed.clasificar_tipo_estudio),
    # 3) propuesta de la IA solo si el propio texto del paper la respalda; si no, «No determinado»
    tipos = set(a.get("tipos_publicacion") or [])
    texto = texto_articulo(a)
    if "Meta-Analysis" in tipos:
        return "Metaanálisis"
    if "Systematic Review" in tipos:
        return "Revisión sistemática"
    if tipos & _ENSAYOS:
        return "Ensayo clínico en humanos"
    tipo = a.get("tipo_estudio")
    if tipo == "Revisión sistemática / metaanálisis":
        return "Metaanálisis" if "meta-analysis" in texto or "metaanalisis" in texto else "Revisión sistemática"
    if tipo == "Ensayo clínico (humanos)":
        return "Ensayo clínico en humanos"
    if tipo == "Estudio en animales":
        return "In vivo"
    if tipo == "In vitro / in silico":
        return "In vitro"
    propuesto = _SINONIMOS_NIVEL.get(composicion.normalizar(propuesto_ia), "")
    if propuesto in _PALABRAS and any(k in texto for k in _PALABRAS[propuesto]):
        return propuesto
    return NO_DETERMINADO


def mejor_nivel(niveles) -> str:
    return min(niveles, key=lambda n: NIVELES.index(n) if n in NIVELES else len(NIVELES), default=NO_DETERMINADO)


def en_humanos(nivel: str, a: dict) -> bool:
    # Un ensayo clínico es evidencia en humanos; una revisión, solo si revisa estudios en humanos
    if nivel == "Ensayo clínico en humanos":
        return True
    return nivel in ("Metaanálisis", "Revisión sistemática") and any(k in texto_articulo(a) for k in _HUMANOS)


def etiqueta(humanos: bool, nivel: str) -> str:
    if humanos:
        return CLINICA
    return PRECLINICA if nivel in ("In vivo", "In vitro", "Metaanálisis", "Revisión sistemática") else SIN_DETERMINAR


def aviso(humanos: bool, nivel: str) -> str:
    if humanos:
        return ""
    return AVISO_NO_DETERMINADO if nivel == NO_DETERMINADO else AVISO_PRECLINICO


def menciona_especie(a: dict, nombres: list[str]) -> bool:
    texto = texto_articulo(a)
    return any(n and composicion.normalizar(n) in texto for n in nombres)


def _pmid(p) -> str:
    m = re.search(r"\d{4,9}", str(p or ""))
    return m.group(0) if m else ""


def verificar_referencia(ref: dict, articulos: dict[str, dict], nombres: list[str]) -> str:
    # Devuelve el motivo del rechazo, o "" si la referencia es válida
    pmid = _pmid(ref.get("pmid"))
    if pmid not in articulos:
        return f"PMID {pmid or '?'} fuera de los papers Q1-Q2 que cumplen los criterios"
    a = articulos[pmid]
    if not menciona_especie(a, nombres):
        return f"PMID {pmid} no menciona la especie ni sus sinónimos"
    fragmento = composicion.normalizar(ref.get("fragmento"))
    if len(fragmento) < MIN_FRAGMENTO or fragmento not in texto_articulo(a):
        return f"PMID {pmid}: la cita textual no aparece en el abstract"
    termino = composicion.normalizar(ref.get("termino"))
    if len(termino) < 4 or termino not in fragmento:
        return f"PMID {pmid}: la cita no menciona la actividad estudiada"
    return ""


def verificar_items(items, articulos: dict[str, dict], nombres: list[str], seccion: str,
                    clave_texto: str, campos: tuple[str, ...]) -> tuple[list[dict], list[dict]]:
    # Cada referencia debe: estar entre los papers permitidos, mencionar la especie (o un sinónimo) y traer
    # una cita textual del abstract que nombre la actividad. Sin referencias válidas, el ítem se descarta.
    conservados, descartadas = [], []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        refs, motivos, vistos = [], [], set()
        for ref in item.get("referencias") or []:
            if not isinstance(ref, dict):
                continue
            motivo = verificar_referencia(ref, articulos, nombres)
            pmid = _pmid(ref.get("pmid"))
            if motivo:
                motivos.append(motivo)
                continue
            if pmid in vistos:
                continue
            vistos.add(pmid)
            a = articulos[pmid]
            nivel = nivel_articulo(a, ref.get("tipo_evidencia", ""))
            refs.append({"pmid": pmid, "fragmento": ref.get("fragmento", ""),
                         "fragmento_es": ref.get("fragmento_es", ""), "termino": ref.get("termino", ""),
                         "nivel": nivel, "en_humanos": en_humanos(nivel, a)})
        texto = str(item.get(clave_texto) or "")[:80]
        if not refs:
            descartadas.append({"seccion": seccion, "texto": texto,
                                "motivo": "; ".join(motivos) or "no cita ningún paper"})
            continue
        for m in motivos:
            descartadas.append({"seccion": seccion, "texto": texto, "motivo": f"referencia quitada: {m}"})
        limpio = {**item, "referencias": refs, "pmids": [r["pmid"] for r in refs]}
        for c in campos:
            limpio[c] = str(limpio.get(c) or "").strip() or NO_REPORTADO
        resumir(limpio)
        conservados.append(limpio)
    return conservados, descartadas


def resumir(item: dict) -> dict:
    # Nivel del ítem = mejor nivel de sus referencias; «clínica» solo con evidencia en humanos
    refs = item.get("referencias") or []
    humanos = any(r.get("en_humanos") for r in refs)
    nivel = mejor_nivel([r.get("nivel") for r in refs if r.get("en_humanos")] if humanos
                        else [r.get("nivel") for r in refs])
    item.update({"nivel": nivel, "evidencia": etiqueta(humanos, nivel), "aviso": aviso(humanos, nivel)})
    return item
