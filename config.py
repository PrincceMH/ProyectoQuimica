"""Configuración general del programa."""
import os
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent
DATA = RAIZ / "data"

load_dotenv(RAIZ / ".env")


def _leer(nombre: str, defecto: str = "") -> str:
    valor = os.getenv(nombre)
    if valor:
        return valor.strip()
    try:
        import streamlit as st

        if nombre in st.secrets:
            return str(st.secrets[nombre]).strip()
    except Exception:
        pass
    return defecto


def ajustes() -> dict:
    return {
        "IA_PROVEEDOR": _leer("IA_PROVEEDOR", "gemini").lower(),
        "GEMINI_API_KEY": _leer("GEMINI_API_KEY"),
        "GEMINI_MODELO": _leer("GEMINI_MODELO", "gemini-3.6-flash"),
        "GEMINI_MODELOS_RESPALDO": [
            m.strip()
            for m in _leer(
                "GEMINI_MODELOS_RESPALDO", "gemini-3.5-flash-lite,gemini-3.1-flash-lite"
            ).split(",")
            if m.strip()
        ],
        "OPENAI_API_KEY": _leer("OPENAI_API_KEY"),
        "OPENAI_MODELO": _leer("OPENAI_MODELO", "gpt-6-luna"),
        "NCBI_API_KEY": _leer("NCBI_API_KEY"),
        "NCBI_EMAIL": _leer("NCBI_EMAIL"),
        "ELSEVIER_API_KEY": _leer("ELSEVIER_API_KEY"),
        "WOS_API_KEY": _leer("WOS_API_KEY"),
        "WOS_DAILY_LIMIT": _entero(_leer("WOS_DAILY_LIMIT"), 50),
    }


def _entero(texto: str, defecto: int) -> int:
    return int(texto) if texto.isdigit() else defecto


SISTEMA = "Plantas Medicinales del Perú"
SUBTITULO = "Sistema de consulta fitoquímica con evidencia científica"
ETIQUETA_IA = "Análisis generado con IA a partir de fuentes verificadas"

# Criterios de calidad de los papers
ANIOS_DEFECTO = 7                      # antigüedad máxima (ajustable de 5 a 7 en la barra lateral)
CUARTILES_FICHA = ("Q1", "Q2", "Q3")   # cuartiles aceptados en la ficha de planta
CUARTILES_ENFERMEDAD = ("Q1", "Q2")    # cuartiles aceptados en plantas por enfermedad
ANIOS_PRIORIDAD = 5                    # se priorizan los últimos 5 años; se amplía a 7 si faltan resultados
