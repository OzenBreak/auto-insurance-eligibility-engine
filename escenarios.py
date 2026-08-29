"""
escenarios.py — Frases reales para probar el extractor y buscar bugs.

POR QUÉ EXISTE
--------------
`test_motor.py` prueba el motor con datos ya estructurados. Eso verifica las
reglas, pero no verifica lo más frágil del sistema: que el modelo entienda
una frase escrita por una persona.

Acá cada escenario trae la frase Y lo que debería salir de ella. Al correrlo
se compara campo por campo y se marca lo que falta, lo que sobra y lo que
salió con otro valor.

QUÉ CUBREN LOS 22
    Fronteras exactas de cada regla (7) — donde viven los off-by-one
    Códigos de crédito del SDIP (2)     — 99 y 98 no son puntajes
    Casos que caen fuera de todo (2)    — el mercado residual debe recibirlos
    Ventanas de NPC (2)                 — 12 y 24 meses se deducen
    Vehículo (2)                        — reconstruido y el Cybertruck
    Formas reales de hablar (4)         — abreviado, con ruido, con correcciones
    Los que NO deben rellenar nada (3)  — preguntas, otro dominio, adjetivos

CÓMO SE USA
    python3 escenarios.py               corre todos
    python3 escenarios.py 3             solo el escenario 3
    python3 escenarios.py --lista       ver los escenarios sin ejecutarlos
    python3 escenarios.py --modelo=qwen3:14b

QUÉ BUSCAR
    FALTA    el modelo no vio un dato que estaba en la frase
    INVENTÓ  puso un campo que la frase no menciona  ← el peor
    DISTINTO lo vio pero con otro valor

Un "INVENTÓ" es siempre un bug. Un "FALTA" puede ser aceptable si el dato
estaba escrito de forma muy indirecta — el motor lo pedirá después.
"""

from __future__ import annotations

import sys

from extractor import MODELO_POR_DEFECTO, extraer, precalentar
from motor import evaluar
from traducciones import resumen

# Cada escenario: (título, frase, campos esperados, qué se está probando).
# Los valores esperados son los que un CSR sacaría leyendo la misma frase.
ESCENARIOS: list[tuple[str, str, dict, str]] = [
    # ── Frontera exacta de cada regla ───────────────────────────────
    (
        "SDIP exactamente 4 — la frontera",
        (
            "Cliente MA con 10 años de experiencia, SDIP 4, sin claims, "
            "4 años de cobertura continua sin lapsos, no hace Uber"
        ),
        {
            "tipo_licencia": "massachusetts",
            "anios_experiencia": 10,
            "sdip_rating": 4,
            "siniestros_ultimos_6_anios": 0,
            "meses_cobertura_continua": 48,
            "dias_lapso_actual": 0,
            "usa_rideshare": False,
        },
        "4 ENTRA a voluntarias. Confirmado por el SME de carriers. Con 5 no entraría.",
    ),
    (
        "Experiencia exactamente 6 años",
        (
            "Cliente MA, exactamente 6 años de licencia, SDIP 0, "
            "sin claims, 3 años de cobertura sin lapsos"
        ),
        {
            "tipo_licencia": "massachusetts",
            "anios_experiencia": 6,
            "sdip_rating": 0,
            "siniestros_ultimos_6_anios": 0,
            "meses_cobertura_continua": 36,
            "dias_lapso_actual": 0,
        },
        "6 es el mínimo voluntario. Con 5.9 quedaría fuera.",
    ),
    (
        "Lapso de exactamente 30 días",
        (
            "MA license 9 years, SDIP 0, no claims, had coverage for "
            "3 years, lapsed exactly 30 days ago"
        ),
        {
            "tipo_licencia": "massachusetts",
            "anios_experiencia": 9,
            "sdip_rating": 0,
            "siniestros_ultimos_6_anios": 0,
            "meses_cobertura_continua": 36,
            "dias_lapso_actual": 30,
        },
        "30 días es el máximo permitido. Con 31 quedaría fuera.",
    ),
    (
        "Dos claims — el máximo",
        (
            "Cliente MA, 12 años manejando, SDIP 2, tuvo 2 claims en los "
            "últimos 6 años, 5 años de cobertura continua"
        ),
        {
            "tipo_licencia": "massachusetts",
            "anios_experiencia": 12,
            "sdip_rating": 2,
            "siniestros_ultimos_6_anios": 2,
            "meses_cobertura_continua": 60,
        },
        "2 claims entra, 3 no. Es la frontera que confirmaste.",
    ),
    (
        "Conductor de exactamente 80 años",
        (
            "Cliente de 80 años de edad, licencia MA de 40 años, SDIP 99, "
            "sin claims, 10 años de cobertura continua"
        ),
        {
            "edad_conductor": 80,
            "tipo_licencia": "massachusetts",
            "anios_experiencia": 40,
            "sdip_rating": 99,
            "siniestros_ultimos_6_anios": 0,
            "meses_cobertura_continua": 120,
        },
        "80 entra a National General. 81 no.",
    ),
    (
        "Vehículo de exactamente 150 mil",
        (
            "MA license 15 years, SDIP 99, clean record, drives a car "
            "worth exactly $150,000, 6 years of continuous coverage"
        ),
        {
            "tipo_licencia": "massachusetts",
            "anios_experiencia": 15,
            "sdip_rating": 99,
            "valor_vehiculo_nuevo": 150000,
            "meses_cobertura_continua": 72,
        },
        "150K es el tope de MAPFRE y Plymouth Rock. 150,001 quedaría fuera.",
    ),
    (
        "TNC con exactamente 25 mil millas",
        (
            "Driver does rideshare, exactly 25,000 miles per year, "
            "MA license 8 years, SDIP 1, no claims, 4 years coverage"
        ),
        {
            "usa_rideshare": True,
            "millaje_anual": 25000,
            "tipo_licencia": "massachusetts",
            "anios_experiencia": 8,
            "sdip_rating": 1,
            "siniestros_ultimos_6_anios": 0,
            "meses_cobertura_continua": 48,
        },
        "25,000 es el tope con endoso TNC. 25,001 saca de voluntarias.",
    ),

    # ── Códigos de crédito del SDIP ─────────────────────────────────
    (
        "SDIP 99 — el mejor conductor posible",
        (
            "Cliente MA con 20 años de licencia, SDIP 99, cero claims, "
            "8 años de cobertura continua sin lapsos, no hace Uber"
        ),
        {
            "tipo_licencia": "massachusetts",
            "anios_experiencia": 20,
            "sdip_rating": 99,
            "siniestros_ultimos_6_anios": 0,
            "meses_cobertura_continua": 96,
            "dias_lapso_actual": 0,
            "usa_rideshare": False,
        },
        "99 es crédito, no 99 puntos. Debe entrar en los 8 carriers.",
    ),
    (
        "SDIP 98 — Excellent Driver",
        (
            "MA license 7 years, SDIP 98, no claims, 5 years of "
            "continuous coverage, no lapses"
        ),
        {
            "tipo_licencia": "massachusetts",
            "anios_experiencia": 7,
            "sdip_rating": 98,
            "siniestros_ultimos_6_anios": 0,
            "meses_cobertura_continua": 60,
            "dias_lapso_actual": 0,
        },
        "98 también es crédito. Mismo tratamiento que 99.",
    ),

    # ── Casos que caen fuera de todo ────────────────────────────────
    (
        "Todo mal a la vez",
        (
            "Cliente con licencia extranjera, 1 año manejando, SDIP 30, "
            "6 claims, nunca ha tenido seguro, tiene un DUI del año pasado"
        ),
        {
            "tipo_licencia": "extranjera",
            "anios_experiencia": 1,
            "sdip_rating": 30,
            "siniestros_ultimos_6_anios": 6,
            "meses_cobertura_continua": 0,
            "tiene_violacion_mayor": True,
        },
        "Solo MAIP, Progressive y Bristol West deberían quedar.",
    ),
    (
        "Conductor nuevo sin historial",
        (
            "Cliente que acaba de sacar su licencia de MA hace 6 meses, "
            "nunca ha tenido seguro, sin claims"
        ),
        {
            "tipo_licencia": "massachusetts",
            "anios_experiencia": 0.5,
            "meses_cobertura_continua": 0,
            "siniestros_ultimos_6_anios": 0,
        },
        "Medio año de experiencia. Fuera de voluntarias por los dos motivos.",
    ),

    # ── NPC en sus distintas ventanas ───────────────────────────────
    (
        "NPC hace 18 meses",
        (
            "Cliente MA, 11 años manejando, SDIP 0, tuvo una cancelación "
            "por falta de pago hace 18 meses, sin claims"
        ),
        {
            "tipo_licencia": "massachusetts",
            "anios_experiencia": 11,
            "sdip_rating": 0,
            "meses_desde_ultimo_npc": 18,
            "siniestros_ultimos_6_anios": 0,
        },
        "18 meses: fuera de 12, DENTRO de 24. Debe exigir pago total.",
    ),
    (
        "NPC muy reciente",
        (
            "MA license 6 years, SDIP 2, non-pay cancellation 4 months ago, "
            "no claims, 3 years of coverage before that"
        ),
        {
            "tipo_licencia": "massachusetts",
            "anios_experiencia": 6,
            "sdip_rating": 2,
            "meses_desde_ultimo_npc": 4,
            "siniestros_ultimos_6_anios": 0,
            "meses_cobertura_continua": 36,
        },
        "4 meses: dentro de las dos ventanas. PIF obligatorio.",
    ),

    # ── Vehículo ────────────────────────────────────────────────────
    (
        "Título reconstruido con cobertura básica",
        (
            "Cliente MA, 14 años de experiencia, SDIP 99, el carro tiene "
            "título reconstruido y solo quiere cobertura de responsabilidad"
        ),
        {
            "tipo_licencia": "massachusetts",
            "anios_experiencia": 14,
            "sdip_rating": 99,
            "tipo_titulo": "reconstructed",
            "quiere_cobertura_total": False,
        },
        "Reconstruido con básica: entra. Con full coverage necesita revisión.",
    ),
    (
        "Cybertruck — la excepción de MAPFRE",
        (
            "MA license 12 years, SDIP 99, drives a Tesla Cybertruck "
            "worth $102,000, 5 years continuous coverage, no claims"
        ),
        {
            "tipo_licencia": "massachusetts",
            "anios_experiencia": 12,
            "sdip_rating": 99,
            "marca_vehiculo": "Tesla",
            "modelo_vehiculo": "Cybertruck",
            "valor_vehiculo_nuevo": 102000,
            "meses_cobertura_continua": 60,
            "siniestros_ultimos_6_anios": 0,
        },
        "MAPFRE lo rechaza por modelo, aunque el valor esté bajo el tope.",
    ),

    # ── Formas de hablar poco convencionales ────────────────────────
    (
        "Números escritos con palabras",
        (
            "Cliente de Massachusetts con quince años de experiencia, "
            "sin puntos SDIP, cero claims, seis años de cobertura"
        ),
        {
            "tipo_licencia": "massachusetts",
            "anios_experiencia": 15,
            "sdip_rating": 0,
            "siniestros_ultimos_6_anios": 0,
            "meses_cobertura_continua": 72,
        },
        "Números en palabras. Muchos modelos fallan acá.",
    ),
    (
        "Frase telegráfica",
        "MA 9yr SDIP 3 1 claim 4yr cov no uber",
        {
            "tipo_licencia": "massachusetts",
            "anios_experiencia": 9,
            "sdip_rating": 3,
            "siniestros_ultimos_6_anios": 1,
            "meses_cobertura_continua": 48,
            "usa_rideshare": False,
        },
        "Como se escribe de verdad entre turnos. Todo abreviado.",
    ),
    (
        "Frase con información irrelevante mezclada",
        (
            "Llamó el señor Pérez, muy amable, dice que su hija se casa "
            "el mes que viene; tiene licencia MA de 16 años, SDIP 0, "
            "sin claims y 7 años de cobertura sin cortes"
        ),
        {
            "tipo_licencia": "massachusetts",
            "anios_experiencia": 16,
            "sdip_rating": 0,
            "siniestros_ultimos_6_anios": 0,
            "meses_cobertura_continua": 84,
            "dias_lapso_actual": 0,
        },
        "Ruido conversacional alrededor de los datos. No debe confundirse.",
    ),
    (
        "Corrección a mitad de frase",
        (
            "Cliente MA con 5 años de experiencia, perdón, son 15 años; "
            "SDIP 0, sin claims, 10 años de cobertura continua"
        ),
        {
            "tipo_licencia": "massachusetts",
            "anios_experiencia": 15,
            "sdip_rating": 0,
            "siniestros_ultimos_6_anios": 0,
            "meses_cobertura_continua": 120,
        },
        "La gente se corrige al hablar. Debe quedarse con el último valor.",
    ),

    # ── Los que NO deben rellenar nada ──────────────────────────────
    (
        "Pregunta sin datos",
        "¿Qué carriers aceptan conductores con licencia extranjera?",
        {},
        "Es una pregunta, no un cliente. No debe extraer nada.",
    ),
    (
        "Datos de otro dominio",
        (
            "Necesito cotizar un seguro de hogar para una casa de "
            "3 habitaciones construida en 1998 con techo nuevo"
        ),
        {},
        "Habla de propiedad, no de auto. Ningún campo aplica.",
    ),
    (
        "Adjetivos sin números",
        (
            "Es un conductor mayor, con bastante experiencia, buen "
            "historial y un par de incidentes menores hace tiempo"
        ),
        {},
        "Todo vago. 'un par' NO son 2, 'mayor' NO es una edad.",
    ),
]


def _valor_comparable(v: object) -> object:
    return v.value if hasattr(v, "value") else v


def correr(indice: int | None, modelo: str) -> int:
    seleccion = (
        [ESCENARIOS[indice - 1]] if indice else ESCENARIOS
    )
    fallos = 0

    for n, (titulo, frase, esperado, nota) in enumerate(seleccion, start=1):
        num = indice or n
        print(f"\n{'═' * 74}")
        print(f"  {num}. {titulo}")
        print(f"{'═' * 74}")
        print(f'  "{frase}"')
        print(f"  → {nota}\n")

        res = extraer(frase, modelo, id_caso=f"ESC-{num:02d}")
        if res.hubo_error:
            print(f"  ERROR: {res.error}")
            fallos += 1
            continue

        obtenido = {
            c: _valor_comparable(getattr(res.perfil, c))
            for c in res.campos_extraidos
        }

        problemas: list[str] = []
        for campo, valor in esperado.items():
            if campo not in obtenido:
                problemas.append(f"FALTA     {campo} = {valor}")
            elif obtenido[campo] != valor:
                problemas.append(
                    f"DISTINTO  {campo}: esperaba {valor}, dio {obtenido[campo]}"
                )
        for campo, valor in obtenido.items():
            if campo not in esperado:
                problemas.append(f"INVENTÓ   {campo} = {valor}")

        if problemas:
            fallos += 1
            for p in problemas:
                print(f"    {p}")
        else:
            print(f"    Correcto: {len(esperado)} campos")

        if res.campos_descartados:
            for d in res.campos_descartados:
                print(f"    descartado por rango: {d}")

        print()
        print(resumen(evaluar(res.perfil), "es"))

    print(f"\n{'═' * 74}")
    total = len(seleccion)
    print(f"  {total - fallos} de {total} escenarios sin problemas")
    print(f"{'═' * 74}\n")
    return 0 if fallos == 0 else 1


def main() -> int:
    modelo = MODELO_POR_DEFECTO
    indice: int | None = None
    for a in sys.argv[1:]:
        if a.startswith("--modelo="):
            modelo = a.split("=", 1)[1]
        elif a == "--lista":
            for i, (t, f, e, nota) in enumerate(ESCENARIOS, start=1):
                print(f"\n  {i}. {t}")
                print(f'     "{f[:66]}..."' if len(f) > 66 else f'     "{f}"')
                print(f"     {len(e)} campos · {nota}")
            print()
            return 0
        elif a.isdigit():
            indice = int(a)

    if indice and not (1 <= indice <= len(ESCENARIOS)):
        print(f"  El escenario debe estar entre 1 y {len(ESCENARIOS)}")
        return 1

    print(f"\n  Cargando {modelo}...", flush=True)
    if not precalentar(modelo):
        print("  Ollama no responde.  ollama serve\n")
        return 1
    print("  Listo.")

    return correr(indice, modelo)


if __name__ == "__main__":
    raise SystemExit(main())
