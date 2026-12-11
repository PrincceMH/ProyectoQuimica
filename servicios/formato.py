"""Formato uniforme de textos científicos en toda la app (pantalla, Markdown y PDF)."""
import csv
import re
from functools import lru_cache

import config
from servicios import catalogo

_GRIEGAS = [("alpha|alfa", "α"), ("beta", "β"), ("gamma", "γ"), ("delta", "δ")]
_RE_GRIEGAS = [(re.compile(rf"(?<![A-Za-z])(?:{p})(?=[-\s,)]|$)", re.I), g) for p, g in _GRIEGAS]
_PREFIJO = re.compile(r"^((?:\([^()]*\)-|[0-9][0-9,']*-|[αβγδ]-|[A-Za-z]{1,2}-|"
                      r"(?:cis|trans|ent|epi|nor|iso|neo|dihydro|tetrahydro)-)+)(.+)$")
_ESTEREO = re.compile(r"(^|\s)(?:\((?:[+\-−±]|[0-9]*[EZRS](?:,\s*[0-9]*[EZRS])*)\)-|(?:DL|D|L)-(?=[a-záéíóú]))+")
_DESIGNADOR = re.compile(r"(.+?)\s+([A-Z]|[0-9]+[a-z]?|[IVX]+)")
_CONECTORES = ("óxido de ", "acetato de ", "isotiocianato de ", "glucosinolato de ")
_SUFIJOS = [("oside", "ósido"), ("amide", "amida"), ("ene", "eno"), ("one", "ona"), ("eine", "eína"), ("ine", "ina"),
            ("ane", "ano"), ("ide", "ido"), ("ate", "ato"), ("ose", "osa"), ("in", "ina")]
_TILDES = str.maketrans("aeiou", "áéíóú")


@lru_cache(maxsize=1)
def _diccionario() -> dict[str, str]:
    ruta = config.DATA / "nombres_compuestos.csv"
    with ruta.open(encoding="utf-8") as fh:
        return {f["nombre_ingles"].strip().lower(): f["nombre_espanol"].strip()
                for f in csv.DictReader(fh) if f.get("nombre_ingles")}


def _normalizar(nombre: str) -> str:
    n = " ".join(str(nombre or "").split())
    n = n.replace("(−)", "(-)").replace("(–)", "(-)")
    for patron, griega in _RE_GRIEGAS:
        n = patron.sub(griega, n)
    if len(n) > 1 and n[0].isupper() and n[1].islower():
        n = n[0].lower() + n[1:]
    return n


def _separar(n: str) -> tuple[str, str]:
    m = _PREFIJO.match(n)
    return (m.group(1), m.group(2)) if m else ("", n)


def _unir(prefijo: str, nombre_es: str) -> str:
    for conector in _CONECTORES + ("ácido ",):
        if nombre_es.startswith(conector):
            return conector + prefijo + nombre_es[len(conector):]
    return prefijo + nombre_es


def _transliterar(palabra: str) -> str:
    p = palabra
    for a, b in (("chl", "cl"), ("chr", "cr"), ("th", "t"), ("ph", "f"), ("rh", "r"), ("y", "i"),
                 ("ff", "f"), ("ll", "l"), ("nn", "n"), ("ou", "u")):
        p = p.replace(a, b)
    p = re.sub(r"ch(?=[ei])", "qu", p)
    p = re.sub(r"benz(?=[ei])", "benc", p)
    if re.match(r"s[bcdfgklmnpqtv]", p):
        p = "e" + p
    return p


def _regla_palabra(palabra: str) -> str | None:
    for en, es in _SUFIJOS:
        if palabra.endswith(en):
            raiz = _transliterar(palabra[: -len(en)] + es[0])[:-1]
            return raiz + es
    if palabra.endswith(("ol", "al")):
        return _transliterar(palabra)
    if palabra.endswith("yl"):
        return _transliterar(palabra[:-2]) + "ilo"
    return None


def _acido(raiz: str) -> str:
    r = _transliterar(raiz)
    if r[-1] in "aeiou" or re.search(r"[áéíóú]", r):
        return r + "ico"
    i = max(r.rfind(v) for v in "aeiou")
    return (r[:i] + r[i].translate(_TILDES) + r[i + 1:] + "ico") if i >= 0 else r + "ico"


def _palabra_es(palabra: str) -> str | None:
    return _traducir(palabra) or _regla_palabra(palabra)


def _traducir(n: str) -> str | None:
    dic = _diccionario()
    if n.lower() in dic:
        return dic[n.lower()]
    prefijo, base = _separar(n)
    if base.lower() in dic:
        return _unir(prefijo, dic[base.lower()])
    return None


def _por_reglas(n: str) -> str:
    m = _DESIGNADOR.fullmatch(n)
    if m:
        cabeza = _traducir(m.group(1)) or _por_reglas(m.group(1))
        return f"{cabeza} {m.group(2)}" if cabeza != m.group(1) else n
    prefijo, base = _separar(n)
    if re.fullmatch(r"[a-z]+", base):
        r = _regla_palabra(base)
        return _unir(prefijo, r) if r else n
    m = re.fullmatch(r"([a-z][a-z0-9\-]*?)ic acid", base)
    if m:
        raiz = m.group(1)
        if re.search(r"[0-9\-]", raiz):
            return _unir(prefijo, "ácido " + _transliterar(raiz) + "ico")
        return _unir(prefijo, "ácido " + _acido(raiz))
    m = re.fullmatch(r"([a-z]+) ([a-z]+)ate", base)
    if m and _palabra_es(m.group(1)):
        return _unir(prefijo, f"{_transliterar(m.group(2))}ato de {_palabra_es(m.group(1))}")
    partes = n.split(" ")
    if len(partes) == 2:
        traducidas = [_traducir(x) or _por_reglas(x) for x in partes]
        if any(t != x for t, x in zip(traducidas, partes)):
            return " ".join(traducidas)
    m = re.fullmatch(r"([a-z]+) oxide", base)
    if m and _regla_palabra(m.group(1)):
        return _unir(prefijo, "óxido de " + _regla_palabra(m.group(1)))
    m = re.fullmatch(r"([a-z]+)yl acetate", base)
    if m:
        return _unir(prefijo, f"acetato de {_transliterar(m.group(1))}ilo")
    return n


def nombre_compuesto(nombre: str, nombre_en: str | None = None, sin_estereo: bool = False) -> str:
    if not nombre and not nombre_en:
        return ""
    resultado = None
    for candidato in (nombre_en, nombre):
        if candidato:
            resultado = _traducir(_normalizar(candidato))
            if resultado:
                break
    if resultado is None:
        es, en = _normalizar(nombre or ""), _normalizar(nombre_en or "")
        if es and en and es.lower() != en.lower():
            resultado = es
        else:
            resultado = _por_reglas(en or es)
    if sin_estereo:
        resultado = _ESTEREO.sub(r"\1", resultado)
    return resultado


def lista_compuestos(nombres) -> list[str]:
    vistos, salida = set(), []
    for n in nombres or []:
        es = nombre_compuesto(str(n), sin_estereo=True)
        if es and es.lower() not in vistos:
            vistos.add(es.lower())
            salida.append(es)
    return salida


def autor_foto(autor: str) -> str:
    texto = (autor or "").strip()
    m = re.match(r"\(c\)\s*([^,]+)", texto)
    if m:
        return m.group(1).strip()
    primero = texto.split(",")[0].strip()
    subido = re.search(r"uploaded by\s+(.+)$", texto)
    if primero.lower() in ("", "no rights reserved") and subido:
        return subido.group(1).strip()
    return primero or "autor desconocido"


_NO_EPITETO = {"del", "las", "los", "que", "con", "por", "para", "una", "como", "sus", "fue", "son",
               "sobre", "entre", "frente", "contra", "tambien", "mostro", "presento", "fueron", "sin",
               "and", "the", "was", "were", "with", "from", "into", "showed", "species", "strains"}
_LATIN = re.compile(r"(us|a|um|is|i|ii|ae|es|ns|ex|ix|or|er|on|ys|os|as|e|o)$")
_ABREVIADAS = {("E", "coli"), ("S", "aureus"), ("P", "aeruginosa"), ("C", "albicans"), ("B", "subtilis"),
               ("H", "pylori"), ("K", "pneumoniae"), ("L", "monocytogenes"), ("S", "typhimurium"),
               ("A", "niger"), ("E", "faecalis"), ("S", "epidermidis"), ("S", "mutans"),
               ("M", "tuberculosis"), ("C", "elegans"), ("D", "melanogaster")}


@lru_cache(maxsize=1)
def _generos_base() -> frozenset[str]:
    generos = set()
    ruta = config.DATA / "generos_cursiva.txt"
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if linea and not linea.startswith("#"):
            generos.add(linea)
    try:
        for n in catalogo.cargar_plantas()["nombre_cientifico"]:
            if n.split():
                generos.add(n.split()[0])
    except (OSError, KeyError):
        pass
    return frozenset(generos)


def cursivas(texto: str, binomios=()) -> str:
    if not texto:
        return texto or ""
    generos = set(_generos_base())
    epitetos = set(_ABREVIADAS)
    for b in binomios or ():
        partes = str(b).split()
        if len(partes) >= 2 and partes[0][:1].isupper():
            generos.add(partes[0])
            epitetos.add((partes[0][0], partes[1]))
    alternativa = "|".join(sorted(map(re.escape, generos), key=len, reverse=True))
    patron = re.compile(rf"(?<![\*\w])({alternativa})(?:(\s+)(spp?\.|[a-z][a-z\-]{{2,}}))?(?![\w\*])")

    def es_epiteto(palabra: str) -> bool:
        return palabra.lower() not in _NO_EPITETO and bool(_LATIN.search(palabra))

    def reemplazo(m: re.Match) -> str:
        genero, espacio, segundo = m.group(1), m.group(2), m.group(3)
        if segundo and segundo.startswith("sp"):
            return f"*{genero}*{espacio}{segundo}" if segundo in ("sp.", "spp.") else \
                (f"*{genero}{espacio}{segundo}*" if es_epiteto(segundo) else f"*{genero}*{espacio}{segundo}")
        if segundo and es_epiteto(segundo):
            epitetos.add((genero[0], segundo))
            return f"*{genero}{espacio}{segundo}*"
        return f"*{genero}*" + (f"{espacio}{segundo}" if segundo else "")

    texto = patron.sub(reemplazo, texto)

    def abreviada(m: re.Match) -> str:
        return f"*{m.group(0)}*" if (m.group(1), m.group(2)) in epitetos else m.group(0)

    return re.sub(r"(?<![\*\w])([A-Z])\.\s([a-z]{3,})(?![\w\*])", abreviada, texto)


def cursiva_con_autor(nombre: str) -> str:
    m = re.match(r"^([A-Z][a-zë\-]+(?: [a-z\-]+)?(?: (?:subsp\.|var\.|f\.) [a-z\-]+)?)(\s.*)?$",
                 str(nombre or "").strip())
    if not m:
        return str(nombre or "")
    return f"*{m.group(1)}*{m.group(2) or ''}"


def partes_cursiva(texto: str) -> list[tuple[str, bool]]:
    partes = []
    for i, trozo in enumerate(re.split(r"\*([^*\n]+)\*", str(texto or ""))):
        if trozo:
            partes.append((trozo, i % 2 == 1))
    return partes


def binomios_ficha(f: dict) -> list[str]:
    t = f.get("taxonomia") or {}
    nombres = [f.get("nombre_cientifico"), t.get("nombre_aceptado"), t.get("especie")]
    nombres += [x for x in f.get("terminos_alternativos") or [] if len(str(x).split()) >= 2]
    if t.get("basionimo"):
        nombres.append(" ".join(t["basionimo"].split()[:2]))
    return [n for n in nombres if n]
