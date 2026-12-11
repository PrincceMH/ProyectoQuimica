"""Regenera con el modelo principal las fichas y enfermedades guardadas con uno de respaldo."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")

import config
from servicios import cache, enfermedades, ficha

INTENTOS = 4
PAUSA = 90
principal = config.ajustes()["GEMINI_MODELO"]


def con_respaldo(carpeta: str) -> list[tuple[Path, dict]]:
    pendientes = []
    for ruta in sorted((cache.CARPETA / carpeta).glob("*.json")):
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        modelo = datos.get("ia_modelo_real") or ""
        if modelo and not modelo.startswith(principal):
            pendientes.append((ruta, datos))
    return pendientes


def regenerar(descripcion, construir, ruta) -> bool:
    for intento in range(1, INTENTOS + 1):
        t = time.time()
        r = construir()
        modelo = r.get("ia_modelo_real") or "sin IA"
        print(f"  intento {intento}: {modelo} ({time.time() - t:.0f} s)")
        if modelo.startswith(principal):
            r["en_cache"] = True
            cache._guardar(ruta, r)
            print(f"  [ok] {descripcion} guardado con {modelo}")
            return True
        if intento < INTENTOS:
            time.sleep(PAUSA)
    print(f"  [pendiente] {descripcion}: {principal} sigue sin responder; se conserva lo guardado.")
    return False


pendientes_f, pendientes_e = con_respaldo("fichas"), con_respaldo("enfermedades")
print(f"Modelo principal: {principal} · con respaldo: {len(pendientes_f)} fichas, {len(pendientes_e)} enfermedades")
fallos = 0
for ruta, d in pendientes_f:
    par = d.get("parametros") or {}
    print(f"[ficha] {d['nombre_consultado']} (guardada con {d['ia_modelo_real']})")
    fallos += not regenerar(d["nombre_consultado"], lambda d=d, par=par: ficha.construir_ficha(
        d["nombre_consultado"], par.get("n_papers", 8), par.get("anios_recientes", config.ANIOS_DEFECTO)), ruta)
for ruta, d in pendientes_e:
    clave = d["enfermedad"]["clave"]
    print(f"[enfermedad] {clave} (guardada con {d['ia_modelo_real']})")
    fallos += not regenerar(clave, lambda clave=clave: enfermedades.analizar_enfermedad(clave), ruta)
print("\nListo." if not fallos else f"\nTerminado con {fallos} pendientes: vuelve a ejecutar el script más tarde.")
