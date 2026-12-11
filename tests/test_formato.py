"""Formato de compuestos en español y cursivas de nombres científicos."""
import pytest

from servicios import formato


@pytest.mark.parametrize("entrada, esperado", [
    ("pulegone", "pulegona"), ("limonene", "limoneno"), ("beta-pinene", "β-pineno"),
    ("alpha-pinene", "α-pineno"), ("menthone", "mentona"), ("Linalool", "linalol"),
    ("β-caryophyllene oxide", "óxido de β-cariofileno"), ("spathulenol", "espatulenol"),
    ("gallic acid", "ácido gálico"), ("3,5-dicaffeoylquinic acid", "ácido 3,5-dicafeoilquínico"),
    ("epigallocatechin gallate", "galato de epigalocatequina"), ("macamide 1", "macamida 1"),
    ("quercetin 3-O-glucoside", "quercetina 3-O-glucósido"), ("benzyl isothiocyanate", "isotiocianato de bencilo"),
])
def test_nombres_en_espanol(entrada, esperado):
    assert formato.nombre_compuesto(entrada) == esperado


def test_nombre_sistematico_se_deja_igual():
    iupac = "(3R,3aS,6R)-6-metil-3-propan-2-il-hexahidroindeno-2,5-diona"
    assert formato.nombre_compuesto(iupac) == iupac


def test_signo_menos_unico_y_estereo():
    assert formato.nombre_compuesto("(−)-menthone") == "(-)-mentona"
    assert formato.nombre_compuesto("(+)-neoisomenthol", sin_estereo=True) == "neoisomentol"
    assert formato.nombre_compuesto("ácido (E)-clorogénico", sin_estereo=True) == "ácido clorogénico"


def test_lista_resumida_sin_repetidos():
    lista = formato.lista_compuestos(["pulegone", "limonene", "(+)-limonene", "beta-pinene", "alpha-pinene", "menthone"])
    assert lista == ["pulegona", "limoneno", "β-pineno", "α-pineno", "mentona"]


def test_cursiva_binomio_con_autor_sin_cursiva():
    assert formato.cursivas("Minthostachys mollis (Benth.) Griseb.", ["Minthostachys mollis"]) \
        == "*Minthostachys mollis* (Benth.) Griseb."


def test_cursiva_microorganismos_en_textos_de_la_ia():
    t = formato.cursivas("Actividad contra Candida albicans y Bacillus subtilis; E. coli resistente.")
    assert "*Candida albicans*" in t and "*Bacillus subtilis*" in t and "*E. coli*" in t


def test_cursiva_no_duplica_asteriscos():
    assert formato.cursivas("*Candida albicans* crece") == "*Candida albicans* crece"


def test_cursiva_no_toca_palabras_comunes():
    assert formato.cursivas("La planta crece en la sierra") == "La planta crece en la sierra"


def test_autor_de_foto():
    assert formato.autor_foto("(c) Mayriliz Coro, some rights reserved (CC BY-NC), uploaded by Mayriliz Coro") == "Mayriliz Coro"
    assert formato.autor_foto("Cbaile19, no known copyright restrictions (public domain)") == "Cbaile19"
    assert formato.autor_foto("no rights reserved, uploaded by Ana") == "Ana"
    assert formato.autor_foto("") == "autor desconocido"
