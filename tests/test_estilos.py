"""Hoja de estilos: las fotos de la interfaz se incrustan como WebP."""
import base64
import re

from ui import estilos


def test_las_fotos_del_encabezado_se_incrustan_como_webp():
    fotos = re.findall(r"data:image/webp;base64,([A-Za-z0-9+/=]+)", estilos.CSS)
    assert len(fotos) == 2  # banner de helechos y maceta
    for foto in fotos:
        datos = base64.b64decode(foto)
        assert datos[:4] == b"RIFF" and datos[8:12] == b"WEBP"
