"""
consultar.py — Probar un cliente propio contra el motor, de forma interactiva.

FASE 2, PASO 4.

POR QUÉ EXISTE
--------------
`test_motor.py` prueba casos que alguien escribió. `reporte.py` prueba 50
sintéticos. Falta lo más importante: que quien conoce el negocio pueda
meter un caso real que ya sabe cómo terminó, y verificar si el motor
coincide.

Ese es el único tipo de prueba que valida el motor de verdad. Un caso donde
la respuesta correcta se conoce de antemano es evidencia; un caso generado
al azar solo verifica consistencia interna.

CÓMO SE USA
-----------
    python3 consultar.py            pregunta el idioma y arranca
    python3 consultar.py --en       arranca directo en inglés
    python3 consultar.py --es       arranca directo en español

DOS COSAS QUE HACE Y VALE LA PENA NOTAR
---------------------------------------
1. NO pregunta los 30 campos. Pregunta por orden de poder discriminante y
   se detiene apenas la respuesta ya no puede cambiar. Si el cliente tiene
   licencia extranjera, con esa sola respuesta descarta 5 carriers.

2. Enter deja el campo en blanco. Un campo sin responder NO es "no" — es
   "no lo sé", y el motor lo trata distinto: devuelve INDETERMINADO y dice
   qué falta, en vez de asumir.

RESTRICCIÓN: no guarda nada en disco. No escribas datos reales de clientes.
"""

from __future__ import annotations

import sys

from idioma import elegir_idioma
from motor import evaluar
from perfil_cliente import PerfilCliente
from preguntas import (
    _AFIRMATIVO,
    _NEGATIVO,
    _UNIDADES_DIAS,
    _UNIDADES_MESES,
    PREGUNTAS,
    parsear_duracion,
)
from reglas_carriers import ORDEN_DE_PREGUNTAS
from traducciones import CAMPOS, RESUMEN, _t, redactar, resumen

ANCHO = 70


class _CanceladoError(Exception):
    """El usuario cortó con Ctrl+C o Ctrl+D."""


def _leer(prompt: str) -> str:
    """input() que convierte Ctrl+C y Ctrl+D en una salida limpia.

    Sin esto, cortar a mitad de la consulta escupe un traceback feo. Un
    traceback en una herramienta que va a usar un CSR es ruido que hace
    parecer que algo se rompió.
    """
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt) as exc:
        raise _CanceladoError from exc


def _preguntar(campo: str, idioma: str):
    """Devuelve el valor, o None si el usuario dejó en blanco.

    None significa "no lo sé", no "no". El motor los trata distinto: con
    None devuelve INDETERMINADO y dice qué falta; con False evalúa la regla.
    """
    tipo, es, en, opciones = PREGUNTAS[campo]
    texto = es if idioma == "es" else en
    saltar = " [Enter = no sé]" if idioma == "es" else " [Enter = unknown]"

    if tipo == "opcion":
        print(f"\n  {texto}{saltar}")
        idx = 1 if idioma == "es" else 2
        for op in opciones:
            print(f"    {op[0]}) {op[idx]}")
        while True:
            v = _leer("  > ")
            if not v:
                return None
            for op in opciones:
                if v == op[0] or v.lower() in (op[1].lower(), op[2].lower()):
                    return op[3]
            aviso = (
                f"  Escribe una de las opciones: "
                f"{', '.join(o[0] for o in opciones)} (o Enter si no lo sabes)."
                if idioma == "es"
                else f"  Type one of: {', '.join(o[0] for o in opciones)} "
                f"(or Enter if unknown)."
            )
            print(aviso)

    v = _leer(f"\n  {texto}{saltar}\n  > ")
    if not v:
        return None
    if tipo == "sino":
        # Repregunta en vez de asumir. Antes, una respuesta no reconocida
        # (por ejemplo "Uber" o "0") se guardaba como None sin avisar, y el
        # motor evaluaba con un dato faltante sin que nadie lo notara.
        # Un fallo silencioso es peor que uno visible.
        while True:
            r = v.strip().lower()
            if r in _AFIRMATIVO:
                return True
            if r in _NEGATIVO:
                return False
            aviso = (
                "  No entendí. Responde sí o no (o Enter si no lo sabes)."
                if idioma == "es"
                else "  Didn't catch that. Answer yes or no (or Enter if unknown)."
            )
            print(aviso)
            v = _leer("  > ")
            if not v:
                return None
    if tipo == "entero":
        try:
            return int(v.replace(",", "").replace(".", ""))
        except ValueError:
            return None
    if tipo in ("duracion_meses", "duracion_dias"):
        unidades = _UNIDADES_MESES if tipo == "duracion_meses" else _UNIDADES_DIAS
        while True:
            valor = parsear_duracion(v, unidades, 1)
            if valor is not None:
                return valor
            aviso = (
                "  No entendí. Ejemplos: '24', '2 años', '18 meses'."
                if idioma == "es"
                else "  Didn't catch that. Examples: '24', '2 years', '18 months'."
            )
            print(aviso)
            v = _leer("  > ")
            if not v:
                return None
    if tipo == "numero":
        try:
            return float(v.replace(",", "."))
        except ValueError:
            return None
    return v


def main() -> int:
    try:
        return _consulta()
    except _CanceladoError:
        print("\n\n  Consulta cancelada.\n")
        return 0


def _consulta() -> int:
    idioma = elegir_idioma()
    es = idioma == "es"

    print("\n" + "═" * ANCHO)
    print("  " + ("CONSULTA DE ELEGIBILIDAD" if es else "ELIGIBILITY CHECK"))
    print("═" * ANCHO)
    print(
        "\n  "
        + (
            "Enter sin escribir nada = 'no lo sé'. El motor lo trata distinto\n"
            "  de un 'no': dirá qué falta en vez de asumir."
            if es
            else "Enter with no input = 'unknown'. The engine treats that\n"
            "  differently from a 'no': it will say what is missing."
        )
    )

    datos: dict = {"id_caso": "CONSULTA"}

    # Primero los campos con mayor poder de descarte. Después de cada uno se
    # reevalúa: si ya no quedan carriers vivos, no tiene sentido seguir.
    for campo in ORDEN_DE_PREGUNTAS:
        if campo not in PREGUNTAS:
            continue
        datos[campo] = _preguntar(campo, idioma)

        parcial = evaluar(PerfilCliente(**datos))
        if not parcial.hay_opciones:
            print(
                "\n  "
                + (
                    "⚠ Ningún carrier disponible ya. No hace falta seguir preguntando."
                    if es
                    else "⚠ No carrier available anymore. No need to keep asking."
                )
            )
            break

    # Campos restantes, solo si todavía hay algo que decidir
    else:
        for campo in PREGUNTAS:
            if campo in datos:
                continue
            parcial = evaluar(PerfilCliente(**datos))
            if not parcial.indeterminados and not parcial.siguiente_pregunta:
                break
            datos[campo] = _preguntar(campo, idioma)

    perfil = PerfilCliente(**datos)
    res = evaluar(perfil)

    print("\n" + "═" * ANCHO)
    print("  " + ("RESULTADO" if es else "RESULT"))
    print("═" * ANCHO + "\n")
    if "--detalle" in sys.argv:
        print(redactar(res, idioma))
    else:
        print(resumen(res, idioma))
        print("\n  " + _t(RESUMEN, "detalle", idioma))

    faltan = perfil.campos_faltantes()
    if faltan:
        print(
            "\n  "
            + ("Sin responder: " if es else "Unanswered: ")
            + ", ".join(_t(CAMPOS, f, idioma) for f in faltan[:6])
            + (" ..." if len(faltan) > 6 else "")
        )
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
