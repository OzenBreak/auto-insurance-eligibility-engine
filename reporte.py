"""
reporte.py — Corre el motor sobre toda la cohorte y muestra el agregado.

FASE 2, PASO 2.

QUÉ RESPONDE
------------
Las pruebas unitarias dicen "esta regla funciona". Esto dice "el sistema
completo produce resultados que tienen sentido de negocio".

Son preguntas distintas, y la segunda solo se puede responder a escala:

  - ¿Cómo se reparte el negocio entre voluntarios y residuales?
  - ¿Hay algún carrier que nunca recibe nada? Eso sería regla mal transcrita
  - ¿Cuál es la causa de descarte más común? Ahí está el cuello de botella
  - ¿Cuántos clientes se quedan sin ninguna opción? Si es alto, algo está mal

CÓMO USARLO
-----------
    python3 reporte.py            genera, evalúa y reporta
    python3 reporte.py --en       todo en inglés, sin preguntar
    python3 reporte.py --es       todo en español, sin preguntar
    python3 reporte.py --guardar  además escribe clientes.json

Esto NO es un CRM. Es un banco de pruebas. La diferencia importa: un CRM
guarda clientes reales y acá no hay ni uno.
"""

from __future__ import annotations

import sys
from collections import Counter

from generador import generar, guardar
from idioma import elegir_idioma
from motor import evaluar
from perfil_cliente import PerfilCliente
from reglas_carriers import CARRIERS, TipoMercado
from traducciones import MOTIVOS, _t

ANCHO = 74

# TODO el texto visible vive acá, igual que en traducciones.py. Ninguna
# cadena en español queda incrustada en la lógica del reporte.
TEXTOS: dict[str, dict[str, str]] = {
    "cohorte": {
        "es": "COHORTE: {n} clientes sintéticos",
        "en": "COHORT: {n} synthetic customers",
    },
    "realistas": {
        "es": "  Realistas: {a}   ·   Casos borde: {b}",
        "en": "  Realistic: {a}   ·   Edge cases: {b}",
    },
    "reparto": {
        "es": "REPARTO POR CARRIER (solo los realistas)",
        "en": "PLACEMENT BY CARRIER (realistic cases only)",
    },
    "nunca": {"es": "  ← NUNCA RECIBE NADA", "en": "  ← NEVER RECEIVES ANY"},
    "donde": {"es": "DÓNDE CAE EL NEGOCIO", "en": "WHERE THE BUSINESS LANDS"},
    "vol": {"es": "Entra a mercado voluntario", "en": "Enters voluntary market"},
    "res": {"es": "Solo mercado residual", "en": "Residual market only"},
    "sin": {"es": "SIN NINGUNA OPCIÓN", "en": "NO OPTIONS AT ALL"},
    "porque": {
        "es": "POR QUÉ SE DESCARTA (todas las evaluaciones)",
        "en": "WHY RISKS ARE DECLINED (all evaluations)",
    },
    "primera": {"es": "PRIMERA PREGUNTA DEL BOT", "en": "BOT'S FIRST QUESTION"},
    "completos": {
        "es": "  Ninguna: todos los perfiles vienen completos",
        "en": "  None: every profile is complete",
    },
    "bordes": {
        "es": "CASOS BORDE — pares dentro/fuera",
        "en": "EDGE CASES — in/out pairs",
    },
    "alertas": {"es": "ALERTAS", "en": "ALERTS"},
    "ok": {
        "es": "  Ninguna. La distribución se ve razonable.",
        "en": "  None. The distribution looks reasonable.",
    },
    "revisar": {"es": "⚠ REVISAR", "en": "⚠ REVIEW"},
    "guardado": {"es": "  Guardado: {r}", "en": "  Saved: {r}"},
    "a_nunca": {
        "es": "{c} no recibió ni un cliente — revisar si su regla "
              "está bien transcrita",
        "en": "{c} received no customers — check whether its rule is "
              "transcribed correctly",
    },
    "a_sin": {
        "es": "{p:.0%} de clientes sin ninguna opción. MAIP es mercado "
              "residual: casi nadie debería quedar fuera",
        "en": "{p:.0%} of customers with no options. MAIP is the residual "
              "market: almost nobody should be left out",
    },
    "a_vol": {
        "es": "Solo {p:.0%} entra a voluntarias. Verificar si las "
              "distribuciones del generador son demasiado severas",
        "en": "Only {p:.0%} enters voluntary carriers. Check whether the "
              "generator distributions are too severe",
    },
    "a_ind": {
        "es": "{n} clientes con carriers en INDETERMINADO pese a perfil "
              "completo — puede indicar un campo que el motor pide y el "
              "generador no llena",
        "en": "{n} customers with carriers in INDETERMINATE despite a "
              "complete profile — may indicate a field the engine asks for "
              "and the generator does not fill",
    },
}
IDIOMA = elegir_idioma(sys.argv)


def _tx(clave: str, **kw: object) -> str:
    return TEXTOS[clave][IDIOMA].format(**kw)


def _titulo(texto: str) -> None:
    print(f"\n{'=' * ANCHO}\n{texto}\n{'=' * ANCHO}")


def _barra(valor: int, total: int, ancho: int = 24) -> str:
    if not total:
        return ""
    return "█" * round(valor / total * ancho)


def main() -> int:
    clientes: list[PerfilCliente] = generar()
    resultados = [(c, evaluar(c)) for c in clientes]

    realistas = [(c, r) for c, r in resultados if c.id_caso.startswith("REAL")]
    dificiles = [(c, r) for c, r in resultados if c.id_caso.startswith("DIF")]

    _titulo(_tx("cohorte", n=len(clientes)))
    print(_tx("realistas", a=len(realistas), b=len(dificiles)))

    # --- Reparto por carrier ---------------------------------------------
    _titulo(_tx("reparto"))
    colocable: Counter[str] = Counter()
    for _, res in realistas:
        for r in (*res.elegibles, *res.con_condiciones):
            colocable[r.carrier] += 1

    n = len(realistas)
    for c in CARRIERS:
        cuenta = colocable[c.nombre]
        marca = _tx("nunca") if cuenta == 0 else ""
        etiqueta = "vol" if c.tipo_mercado is TipoMercado.VOLUNTARIO else "res"
        print(
            f"  {c.nombre:<26} [{etiqueta}] {cuenta:>3}/{n}  "
            f"{_barra(cuenta, n)}{marca}"
        )

    # --- Voluntario vs residual ------------------------------------------
    nombres_vol = {
        c.nombre for c in CARRIERS if c.tipo_mercado is TipoMercado.VOLUNTARIO
    }
    con_vol = sin_opciones = solo_residual = 0
    for _, res in realistas:
        vivos = {r.carrier for r in (*res.elegibles, *res.con_condiciones)}
        if not vivos:
            sin_opciones += 1
        elif vivos & nombres_vol:
            con_vol += 1
        else:
            solo_residual += 1

    _titulo(_tx("donde"))
    reparto = (("vol", con_vol), ("res", solo_residual), ("sin", sin_opciones))
    for clave, valor in reparto:
        etiqueta = _tx(clave)
        pct = valor / n * 100 if n else 0
        print(f"  {etiqueta:<28} {valor:>3}  ({pct:4.1f}%)  {_barra(valor, n)}")

    # --- Causas de descarte ----------------------------------------------
    _titulo(_tx("porque"))
    motivos: Counter[str] = Counter()
    for _, res in resultados:
        for r in res.descartados:
            for m in r.motivos:
                motivos[_t(MOTIVOS, m, IDIOMA)] += 1

    total_motivos = sum(motivos.values())
    for texto, cuenta in motivos.most_common(10):
        pct = cuenta / total_motivos * 100
        print(f"  {texto:<46} {cuenta:>4}  ({pct:4.1f}%)")

    # --- Qué se pregunta primero -----------------------------------------
    _titulo(_tx("primera"))
    preguntas = Counter(
        res.siguiente_pregunta for _, res in resultados if res.siguiente_pregunta
    )
    if preguntas:
        for campo, cuenta in preguntas.most_common(5):
            print(f"  {campo:<40} {cuenta:>3}")
    else:
        print(_tx("completos"))

    # --- Casos borde con resultado inesperado ----------------------------
    _titulo(_tx("bordes"))
    pares = [
        ("sdip-en-limite", "sdip-uno-mas"),
        ("exp-exacta-6", "exp-apenas-menos"),
        ("claims-en-limite", "claims-uno-mas"),
        ("lapso-en-limite", "lapso-uno-mas"),
        ("valor-en-limite", "valor-uno-mas"),
        ("edad-en-limite", "edad-uno-mas"),
        ("tnc-millaje-ok", "tnc-millaje-excedido"),
    ]
    indice = {
        c.id_caso.split("-", 2)[2]: (c, r)
        for c, r in dificiles
        if c.id_caso.count("-") >= 2
    }
    for dentro, fuera in pares:
        if dentro not in indice or fuera not in indice:
            continue
        vd = len(indice[dentro][1].elegibles) + len(indice[dentro][1].con_condiciones)
        vf = len(indice[fuera][1].elegibles) + len(indice[fuera][1].con_condiciones)
        senal = "OK" if vd > vf else _tx("revisar")
        print(f"  {dentro:<24} {vd:>2} carriers │ {fuera:<24} {vf:>2}   {senal}")

    # --- Alertas ----------------------------------------------------------
    _titulo(_tx("alertas"))
    alertas: list[str] = []
    alertas.extend(
        _tx("a_nunca", c=c.nombre) for c in CARRIERS if colocable[c.nombre] == 0
    )
    if n and sin_opciones / n > 0.15:
        alertas.append(_tx("a_sin", p=sin_opciones / n))
    if n and con_vol / n < 0.40:
        alertas.append(_tx("a_vol", p=con_vol / n))
    indeterminados = sum(1 for _, r in resultados if r.indeterminados)
    if indeterminados:
        alertas.append(_tx("a_ind", n=indeterminados))

    if alertas:
        for a in alertas:
            print(f"  ⚠  {a}")
    else:
        print(_tx("ok"))

    if "--guardar" in sys.argv:
        ruta = guardar(clientes, "clientes.json")
        print("\n" + _tx("guardado", r=ruta))

    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
