"""Informe PDF de la ficha (sin internet: las imágenes que no se descargan se omiten)."""
import io

import pytest
from PIL import Image

from fuentes import http, quimica
from servicios import informe_pdf


def png_falso(cid, tam=600):
    """Imagen 2D simulada: fondo gris de PubChem con un trazo negro."""
    im = Image.new("RGB", (200, 200), quimica.FONDO_PUBCHEM)
    im.paste((0, 0, 0), (80, 80, 120, 120))
    salida = io.BytesIO()
    im.save(salida, format="PNG")
    return salida.getvalue()


def test_imagen_2d_sin_fondo_es_transparente_y_cuadrada(monkeypatch):
    monkeypatch.setattr(http, "get_bytes", lambda url, params=None: png_falso(1))
    im = Image.open(io.BytesIO(quimica.imagen_2d_sin_fondo(442495)))
    assert im.mode == "RGBA" and im.size[0] == im.size[1] and im.getpixel((0, 0))[3] == 0


@pytest.fixture(autouse=True)
def red_caida(monkeypatch):
    """Sin internet: las fotos y la estructura 2D no se descargan y el informe las omite."""
    def caido(*a, **k):
        raise http.ErrorFuente("sin red")
    monkeypatch.setattr(http, "get_bytes", caido)


def test_pdf_de_ficha_completa(ficha_muna):
    datos = informe_pdf.generar_pdf(ficha_muna)
    assert datos[:5] == b"%PDF-" and len(datos) > 10000


def test_pdf_de_ficha_con_datos_limitados(ficha_hercampuri):
    assert informe_pdf.generar_pdf(ficha_hercampuri)[:5] == b"%PDF-"


def test_texto_con_cursivas_para_el_pdf():
    t = informe_pdf._cursivas_pdf("Contra Candida albicans y **negrita**", [])
    assert "__Candida albicans__" in t and "**" not in t


def test_pdf_con_la_estructura_2d(ficha_muna, monkeypatch):
    monkeypatch.setattr(http, "get_bytes", lambda url, params=None: png_falso(1))
    assert informe_pdf.generar_pdf(ficha_muna)[:5] == b"%PDF-"
