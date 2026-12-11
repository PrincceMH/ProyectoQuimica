"""Constructor de consultas especializadas por sección (términos en inglés, sintaxis propia de cada base)."""
from fuentes import bases, pubmed

TIAB, FRASE = '"{}"[tiab]', '"{}"'

DEPARTAMENTOS_PERU = ("Amazonas", "Ancash", "Apurimac", "Arequipa", "Ayacucho", "Cajamarca", "Callao", "Cusco",
                      "Huancavelica", "Huanuco", "Ica", "Junin", "La Libertad", "Lambayeque", "Lima", "Loreto",
                      "Madre de Dios", "Moquegua", "Pasco", "Piura", "Puno", "San Martin", "Tacna", "Tumbes",
                      "Ucayali")

TERMINOS: dict[str, tuple[str, ...]] = {
    "composicion": ("chemical composition", "phytochemical profile", "major compounds", "bioactive compounds"),
    "principios_activos": ("bioactive compounds", "major compounds", "phytochemical profile"),
    "terpenos": ("terpenes", "terpenoids"),
    "aceites": ("essential oil", "volatile compounds"),
    "extraccion": ("extraction methods", "hydrodistillation", "extraction yield"),
    "instrumentacion": ("GC-MS", "HPLC", "LC-MS"),
    "geografia": ("geographical variation", "chemical variability", "Peru") + DEPARTAMENTOS_PERU,
    "calidad": ("chemical quality", "purity", "extraction yield"),
    "propiedades": ("pharmacological activity", "biological activity"),
    "enfermedad": ("pharmacological activity", "biological activity"),
}


def terminos(seccion: str | tuple[str, ...]) -> tuple[str, ...]:
    # Una sección o varias unidas en una sola consulta (términos sin repetir)
    secciones = (seccion,) if isinstance(seccion, str) else tuple(seccion)
    for s in secciones:
        if s not in TERMINOS:
            raise ValueError(f"Sección desconocida: {s}")
    return tuple(dict.fromkeys(t for s in secciones for t in TERMINOS[s]))


def _nombres(nombre_cientifico: str, sinonimos: list[str] | None) -> list[str]:
    vistos, salida = set(), []
    for n in [nombre_cientifico] + list(sinonimos or []):
        if n and n.strip().lower() not in vistos:
            vistos.add(n.strip().lower())
            salida.append(n.strip())
    return salida


def _o(valores, formato: str) -> str:
    return "(" + " OR ".join(formato.format(v.replace('"', "")) for v in valores) + ")"


def consulta_seccion(nombre_cientifico: str, sinonimos: list[str] | None, seccion: str | tuple[str, ...],
                     base: str = bases.PUBMED) -> str:
    # Consulta en inglés: (planta OR sinónimos) AND (términos de la sección), traducida a la sintaxis de la base
    nombres, terms = _nombres(nombre_cientifico, sinonimos), terminos(seccion)
    if base == bases.PUBMED:
        return (f"{_o(nombres, TIAB)} AND {_o(terms, TIAB)} "
                f"AND {pubmed.FILTRO_IDIOMA} {pubmed.EXCLUSIONES}")
    if base == bases.SCIENCEDIRECT:
        return f"{_o(nombres, FRASE)} AND {_o(terms, FRASE)}"
    if base == bases.WOS:
        return f"TS={_o(nombres, FRASE)} AND TS={_o(terms, FRASE)}"
    raise ValueError(f"Base no autorizada: {base}")


def consultas_seccion(nombre_cientifico: str, sinonimos: list[str] | None,
                      seccion: str | tuple[str, ...]) -> dict[str, str]:
    # La misma consulta para las tres bases autorizadas
    return {b: consulta_seccion(nombre_cientifico, sinonimos, seccion, b) for b in bases.BASES}
