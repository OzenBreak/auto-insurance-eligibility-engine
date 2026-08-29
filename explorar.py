"""
explorar.py — Ver clientes individuales de la cohorte, en detalle.

FASE 2, PASO 3.

POR QUÉ EXISTE
--------------
`reporte.py` responde "¿cómo se reparte el negocio?". Esto responde "¿por
qué ESTE cliente terminó ahí?".

Son preguntas distintas y la segunda es la que aparece cuando alguien mira
la simulación por encima del hombro: *"muéstrame uno"*. Sin esto la
respuesta es un porcentaje, y un porcentaje no convence a nadie de que el
motor razona bien.

CÓMO SE USA
-----------
    python3 explorar.py                     lista los 50 con su resultado
    python3 explorar.py REAL-007            ficha completa de ese cliente
    python3 explorar.py DIF-001-sdip-en-limite
    python3 explorar.py --sin-voluntario    filtra los que solo van a residuales
    python3 explorar.py --con-banderas      los que requieren revisión humana
    python3 explorar.py REAL-007 --en       la ficha en inglés
    python3 explorar.py --es               fuerza español, sin preguntar

TODO es sintético. Los identificadores son seriales, nunca nombres.
"""

from __future__ import annotations

import sys
from collections.abc import Callable

from generador import generar
from idioma import elegir_idioma
from motor import ResultadoCarrier, ResultadoEvaluacion, evaluar
from perfil_cliente import PerfilCliente, TipoLicencia, TipoVehiculo
from reglas_carriers import CARRIERS, TipoMercado
from traducciones import BANDERAS, CAMPOS, CONDICIONES, MOTIVOS, _t

ANCHO = 74
VOLUNTARIOS = {c.nombre for c in CARRIERS if c.tipo_mercado is TipoMercado.VOLUNTARIO}


def _linea(char: str = "─") -> str:
    return char * ANCHO


# Los valores de los enum son identificadores internos ("massachusetts",
# "reconstructed"). Se traducen acá para que la ficha se lea igual de bien
# en los dos idiomas.
_LICENCIAS = {
    "massachusetts": ("Massachusetts", "Massachusetts"),
    "fuera_de_estado": ("Otro estado", "Out of state"),
    "extranjera": ("Extranjera", "Foreign"),
}
_TITULOS = {
    "clear": ("Limpio", "Clear"),
    "salvage": ("Salvage", "Salvage"),
    "reconstructed": ("Reconstruido", "Reconstructed"),
}


def _valor_licencia(v: TipoLicencia | None, idioma: str) -> str:
    if v is None:
        return "?"
    par = _LICENCIAS.get(v.value)
    return par[0 if idioma == "es" else 1] if par else v.value


def _valor_titulo(v: TipoVehiculo | None, idioma: str) -> str:
    if v is None:
        return "?"
    par = _TITULOS.get(v.value)
    return par[0 if idioma == "es" else 1] if par else v.value


def _si_no(v: bool | None, idioma: str) -> str:
    if v is None:
        return "?"
    if idioma == "en":
        return "yes" if v else "no"
    return "sí" if v else "no"


def ficha(c: PerfilCliente, res: ResultadoEvaluacion, idioma: str = "es") -> str:
    """Ficha completa de un cliente: datos de entrada y decisión por carrier.

    El orden es deliberado: primero QUÉ SE SABE, después QUÉ SE DECIDIÓ. Así
    quien la lee puede verificar la decisión contra los datos sin saltar de
    un lado a otro.
    """
    o: list[str] = []
    es = idioma == "es"

    o.append(_linea("═"))
    o.append(f"  {c.id_caso}")
    o.append(_linea("═"))

    # --- Datos de entrada -------------------------------------------------
    o.append("\n  " + ("PERFIL" if es else "PROFILE"))
    o.append("  " + _linea("─")[:ANCHO - 2])

    exp_total = c.anios_experiencia_totales
    credito = (
        exp_total is not None
        and c.anios_experiencia is not None
        and exp_total != c.anios_experiencia
    )

    filas: list[tuple[str, str]] = [
        (
            "Licencia" if es else "License",
            _valor_licencia(c.tipo_licencia, idioma),
        ),
        (
            "Experiencia" if es else "Experience",
            f"{c.anios_experiencia} "
            + ("años" if es else "yrs")
            + (
                f"  (+{c.anios_licencia_extranjera} "
                + ("extranjeros traducidos = " if es else "foreign translated = ")
                + f"{exp_total})"
                if credito
                else ""
            ),
        ),
        (
            "SDIP",
            f"{c.sdip_rating}"
            + (
                "  (" + ("crédito, 0 puntos" if es else "credit, 0 points") + ")"
                if c.sdip_rating in (98, 99)
                else "  " + ("puntos" if es else "points")
            ),
        ),
        (
            "Violación mayor" if es else "Major violation",
            _si_no(c.tiene_violacion_mayor, idioma),
        ),
        (
            "Siniestros 6 años" if es else "Claims 6 yrs",
            f"{c.siniestros_ultimos_6_anios}"
            + (
                f"  (${c.valor_total_siniestros_anual:,}/"
                + ("año)" if es else "yr)")
                if c.valor_total_siniestros_anual
                else ""
            ),
        ),
        (
            "Cobertura previa" if es else "Prior coverage",
            f"{c.meses_cobertura_continua} "
            + ("meses" if es else "months")
            + f", {c.dias_lapso_actual} "
            + ("días de lapso" if es else "days lapse"),
        ),
        (
            "NPC 24 meses" if es else "NPC 24 months",
            _si_no(c.npc_ultimos_24_meses, idioma)
            + (f"  ({c.npc_ultimos_12_meses} " + ("en 12m)" if es else "in 12m)")
               if c.npc_ultimos_24_meses else ""),
        ),
        (
            "Vehículo" if es else "Vehicle",
            f"{c.marca_vehiculo} {c.modelo_vehiculo}  ${c.valor_vehiculo_nuevo:,}"
            if c.marca_vehiculo
            else "?",
        ),
        (
            "Título" if es else "Title",
            _valor_titulo(c.tipo_titulo, idioma),
        ),
        (
            "Cobertura total" if es else "Full coverage",
            _si_no(c.quiere_cobertura_total, idioma),
        ),
        (
            "Rideshare",
            _si_no(c.usa_rideshare, idioma)
            + (f"  ({c.millaje_anual:,} " + ("millas/año)" if es else "mi/yr)")
               if c.millaje_anual else ""),
        ),
        (
            "Edad" if es else "Age",
            f"{c.edad_conductor}",
        ),
        (
            "Vehículos / conductores" if es else "Vehicles / drivers",
            f"{c.num_vehiculos} / {c.num_conductores}"
            + (f"  ({c.conductores_excluidos} "
               + ("excluidos)" if es else "excluded)")
               if c.conductores_excluidos else ""),
        ),
    ]
    for etiqueta, valor in filas:
        o.append(f"  {etiqueta:<26} {valor}")

    # --- Decisión ----------------------------------------------------------
    o.append("\n  " + ("RESULTADO" if es else "RESULT"))
    o.append("  " + _linea("─")[:ANCHO - 2])

    def bloque(
        titulo: str,
        items: list[ResultadoCarrier],
        detalle: Callable[[ResultadoCarrier], list[str]],
    ) -> None:
        if not items:
            return
        o.append(f"\n  {titulo}")
        for r in items:
            marca = "vol" if r.carrier in VOLUNTARIOS else "res"
            o.append(f"    [{marca}] {r.carrier}")
            o.extend(f"          · {texto}" for texto in detalle(r))

    bloque(
        "ELEGIBLE" if es else "ELIGIBLE",
        res.elegibles,
        lambda r: [_t(BANDERAS, b, idioma) for b in r.banderas],
    )
    bloque(
        "ELEGIBLE CON CONDICIONES" if es else "ELIGIBLE WITH CONDITIONS",
        res.con_condiciones,
        lambda r: [_t(CONDICIONES, x, idioma) for x in r.condiciones]
        + [_t(BANDERAS, b, idioma) for b in r.banderas],
    )
    bloque(
        "FALTA INFORMACIÓN" if es else "MISSING INFORMATION",
        res.indeterminados,
        lambda r: [_t(CAMPOS, f.campo, idioma) for f in r.faltantes],
    )
    bloque(
        "NO ELEGIBLE" if es else "NOT ELIGIBLE",
        res.descartados,
        lambda r: [_t(MOTIVOS, m, idioma) for m in r.motivos],
    )

    if res.banderas_globales:
        o.append("\n  " + ("PARA REVISAR" if es else "FOR REVIEW"))
        o.extend(f"    · {_t(BANDERAS, b, idioma)}" for b in res.banderas_globales)

    if res.siguiente_pregunta:
        campo = _t(CAMPOS, res.siguiente_pregunta, idioma)
        o.append(
            "\n  "
            + ("SIGUIENTE PREGUNTA: " if es else "NEXT QUESTION: ")
            + campo
        )

    o.append("")
    return "\n".join(o)


def resumen_linea(
    c: PerfilCliente, res: ResultadoEvaluacion, idioma: str = "es"
) -> str:
    """Una línea por cliente, para la vista de lista."""
    vivos = {r.carrier for r in (*res.elegibles, *res.con_condiciones)}
    vol = len(vivos & VOLUNTARIOS)
    res_n = len(vivos) - vol
    es = idioma == "es"
    if not vivos:
        estado = "SIN OPCIONES" if es else "NO OPTIONS"
    elif vol:
        estado = f"vol:{vol} res:{res_n}"
    else:
        estado = (
            f"solo residual ({res_n})" if es else f"residual only ({res_n})"
        )
    banderas = " ⚑" if res.banderas_globales else ""
    return f"  {c.id_caso:<32} {estado:<22}{banderas}"


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    idioma = elegir_idioma(sys.argv)

    clientes = generar()
    evaluados = [(c, evaluar(c)) for c in clientes]

    # Ficha individual
    if args:
        buscado = args[0].upper()
        for c, res in evaluados:
            if c.id_caso.upper() == buscado or c.id_caso.upper().startswith(buscado):
                print(ficha(c, res, idioma))
                return 0
        print(f"No existe el caso '{args[0]}'. Corre sin argumentos para ver la lista.")
        return 1

    # Filtros
    filtrados = evaluados
    titulo = f"COHORTE COMPLETA ({len(evaluados)})"
    if "--sin-voluntario" in flags:
        filtrados = [
            (c, r) for c, r in evaluados
            if not {x.carrier for x in (*r.elegibles, *r.con_condiciones)} & VOLUNTARIOS
        ]
        titulo = f"SOLO MERCADO RESIDUAL ({len(filtrados)})"
    elif "--con-banderas" in flags:
        filtrados = [(c, r) for c, r in evaluados if r.banderas_globales]
        titulo = f"CON BANDERA DE REVISIÓN ({len(filtrados)})"

    if idioma == "en":
        titulo = (titulo.replace("COHORTE COMPLETA", "FULL COHORT")
                  .replace("SOLO MERCADO RESIDUAL", "RESIDUAL MARKET ONLY")
                  .replace("CON BANDERA DE REVISIÓN", "FLAGGED FOR REVIEW"))
    print(f"\n{_linea('═')}\n  {titulo}\n{_linea('═')}\n")
    for c, res in filtrados:
        print(resumen_linea(c, res, idioma))
    if filtrados:
        pista = "Ver uno en detalle" if idioma == "es" else "See one in detail"
        print(f"\n  {pista}:  python3 explorar.py {filtrados[0][0].id_caso}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
