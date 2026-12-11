"""Descarga la lista SJR de SCImago a data/sjr.csv (uso: python scripts/descargar_sjr.py [año])."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fuentes import http, sjr

anio = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else None
try:
    print("Guardado en", sjr.descargar(anio))
    print("Año de la edición SJR:", sjr.anio_lista() or "desconocido (indícalo: python scripts/descargar_sjr.py 2024)")
except http.ErrorFuente as e:
    print("Error:", e)
    print(f"Descarga manual: abre {sjr.URL} en el navegador, guarda el archivo como data/sjr.csv "
          "y escribe el año de la edición en data/sjr_anio.txt")
    sys.exit(1)
