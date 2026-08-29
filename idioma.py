"""
idioma.py — Selección de idioma compartida por las tres herramientas.

Existe para no repetir la misma función en `consultar.py`, `explorar.py` y
`reporte.py`. Si mañana entra un tercer idioma, se agrega acá una vez.

El idioma se PREGUNTA en vez de exigir un flag, porque quien va a usar esto
es un CSR en una llamada, no alguien que recuerda argumentos de terminal.
Los flags --es y --en siguen existiendo para saltarse el paso, y son los que
se usan cuando el comando corre dentro de un script.
"""

from __future__ import annotations

import sys

ANCHO = 70


def elegir_idioma(argv: list[str] | None = None) -> str:
    """Devuelve 'es' o 'en'. Pregunta solo si no viene por flag."""
    args = argv if argv is not None else sys.argv
    if "--en" in args:
        return "en"
    if "--es" in args:
        return "es"

    print("\n" + "═" * ANCHO)
    print("  IDIOMA / LANGUAGE")
    print("═" * ANCHO)
    print("\n    1) Español   (por defecto)")
    print("    2) English")
    while True:
        try:
            v = input("\n  > ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return "es"
        if not v or v in ("1", "es", "español", "espanol", "spanish"):
            return "es"
        if v in ("2", "en", "ingles", "inglés", "english"):
            return "en"
        print("  1 = Español · 2 = English")
