"""Descarga la lista SJR de SCImago a data/sjr.csv."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fuentes import http, sjr

try:
    print("Guardado en", sjr.descargar())
except http.ErrorFuente as e:
    print("Error:", e)
    print(f"Descarga manual: abre {sjr.URL} en el navegador y guarda el archivo como data/sjr.csv")
    sys.exit(1)
