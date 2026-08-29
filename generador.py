"""
generador.py — Clientes sintéticos para probar el motor a escala.

FASE 2, PASO 1.

POR QUÉ EXISTE
--------------
Las 28 aserciones de `test_motor.py` verifican casos que ALGUIEN PENSÓ. Este
módulo genera casos que nadie pensó, y ahí es donde aparecen los problemas
que el diseño no anticipó.

Dos modos, porque responden preguntas distintas:

    REALISTA  ¿cómo se reparte el negocio de verdad?
              Distribuciones plausibles. Si el 80% cae en MAIP o nadie cae
              en Travelers, hay algo mal en la tabla o en estas
              distribuciones — y ambas cosas vale la pena descubrirlas.

    DIFICIL   ¿aguanta el motor los bordes?
              Clientes justo en cada frontera: SDIP exactamente 4, lapso de
              exactamente 30 días, 2 claims, 6.0 años clavados. Ahí es donde
              viven los off-by-one, que es el error que casi se introduce
              con el umbral de SDIP.

CERO IA. Es generación de datos con distribuciones definidas, o sea
transformación determinista. Un LLM haciendo esto sería más lento, más caro
y no reproducible entre corridas.

SEMILLA FIJA por defecto: la misma corrida da los mismos 50 clientes. Sin
eso, un caso que rompe el motor hoy no se puede reproducir mañana.

RESTRICCIÓN NO NEGOCIABLE: cero datos reales. Todo lo de acá es inventado
por `random`, y los identificadores son seriales, nunca nombres.
"""

from __future__ import annotations

import json
import random
from dataclasses import asdict
from pathlib import Path
from typing import Any

from perfil_cliente import PerfilCliente, TipoLicencia, TipoVehiculo
from reglas_carriers import (
    DIAS_LAPSO_MAXIMOS,
    MESES_COBERTURA_MINIMOS,
    MILLAJE_MAXIMO_TNC,
    SDIP_MAXIMO_VOLUNTARIO,
    SINIESTROS_MAXIMOS,
    VALOR_MAXIMO_CLAIMS_ANUAL,
)

SEMILLA_POR_DEFECTO = 20260810

# Marcas comunes en el mercado de MA. Ninguna en la lista de inelegibles de
# MAPFRE — esos casos se generan a propósito en el modo difícil.
_MARCAS = [
    ("Toyota", "Corolla", 24_000),
    ("Honda", "Civic", 26_000),
    ("Nissan", "Sentra", 22_000),
    ("Ford", "Escape", 30_000),
    ("Chevrolet", "Malibu", 27_000),
    ("Hyundai", "Elantra", 23_000),
    ("Subaru", "Outback", 32_000),
    ("Mazda", "CX-5", 31_000),
]


# ---------------------------------------------------------------------------
# Modo realista
# ---------------------------------------------------------------------------


def _sdip_realista(r: random.Random) -> int:
    """Distribución de SDIP tal como aparece en el RMV.

    OJO: 99 y 98 son códigos de crédito, no puntajes. La mayoría de
    conductores tiene récord limpio, así que 99 domina. Un puntaje alto
    (20-45) es raro.
    """
    x = r.random()
    if x < 0.45:
        return 99          # récord impecable, 6+ años sin incidentes
    if x < 0.60:
        return 98          # excelente, 5+ años
    if x < 0.72:
        return 0
    if x < 0.88:
        return r.choice([2, 3, 4])      # una o dos infracciones
    if x < 0.96:
        return r.choice([5, 6, 7, 8, 9])
    return r.randint(10, 25)


def _cliente_realista(r: random.Random, n: int) -> PerfilCliente:
    marca, modelo, valor = r.choice(_MARCAS)

    # La licencia extranjera es minoría pero no rareza en MA.
    x = r.random()
    if x < 0.80:
        licencia = TipoLicencia.MA
    elif x < 0.92:
        licencia = TipoLicencia.OUT_OF_STATE
    else:
        licencia = TipoLicencia.FOREIGN

    anios = round(r.triangular(0.5, 40, 12), 1)

    # El crédito extranjero solo aplica a quien YA tiene licencia de MA.
    anios_ext: float | None = 0.0
    traduccion = False
    if licencia is TipoLicencia.MA and anios < 6 and r.random() < 0.30:
        anios_ext = round(r.uniform(2, 15), 1)
        traduccion = r.random() < 0.60

    tiene_previa = r.random() < 0.85
    meses = r.randint(12, 120) if tiene_previa else 0
    if tiene_previa:
        lapso = 0 if r.random() < 0.70 else r.randint(1, 400)
    else:
        lapso = r.randint(365, 2000)

    npc24 = r.random() < 0.18
    siniestros = 0 if r.random() < 0.70 else r.choices([1, 2, 3, 4], [50, 30, 15, 5])[0]

    titulo = TipoVehiculo.CLEAR
    if r.random() < 0.05:
        titulo = r.choice([TipoVehiculo.SALVAGE, TipoVehiculo.RECONSTRUIDO])

    rideshare = r.random() < 0.08

    return PerfilCliente(
        id_caso=f"REAL-{n:03d}",
        tipo_licencia=licencia,
        anios_experiencia=anios,
        anios_licencia_extranjera=anios_ext,
        tiene_traduccion_oficial=traduccion,
        declaro_primera_licencia_en_llamada=True,
        sdip_rating=_sdip_realista(r),
        tiene_violacion_mayor=r.random() < 0.04,
        siniestros_ultimos_6_anios=siniestros,
        tiene_siniestro_de_alto_valor=r.random() < 0.05,
        valor_total_siniestros_anual=(
            r.randint(1_000, 25_000) if siniestros else 0
        ),
        npc_ultimos_24_meses=npc24,
        npc_ultimos_12_meses=r.randint(0, 2) if npc24 else 0,
        tiene_historial_en_rmv=True,
        tiene_poliza_propiedad_global=r.random() < 0.15,
        puede_pagar_100_por_ciento=r.random() < 0.55,
        meses_cobertura_continua=meses,
        dias_lapso_actual=lapso,
        tipo_titulo=titulo,
        marca_vehiculo=marca,
        modelo_vehiculo=modelo,
        valor_vehiculo_nuevo=valor,
        millaje_anual=(
            r.randint(26_000, 45_000) if rideshare else r.randint(3_000, 22_000)
        ),
        quiere_cobertura_total=r.random() < 0.65,
        usa_rideshare=rideshare,
        convivientes_en_edad_de_manejar=r.choices([0, 1, 2, 3], [40, 35, 18, 7])[0],
        num_vehiculos=r.choices([1, 2, 3], [60, 32, 8])[0],
        num_conductores=r.choices([1, 2, 3], [55, 35, 10])[0],
        conductores_excluidos=0 if r.random() < 0.90 else r.randint(1, 2),
        edad_conductor=int(r.triangular(18, 85, 40)),
        estado_civil=r.choice(["soltero", "casado"]),
    )


# ---------------------------------------------------------------------------
# Modo difícil — bordes exactos
# ---------------------------------------------------------------------------


def _base_limpia(n: int, etiqueta: str) -> dict[str, Any]:
    """Cliente que pasa todo. Cada caso difícil mueve UNA sola variable.

    Así, si el resultado cambia, se sabe exactamente qué lo causó. Mover dos
    variables a la vez hace imposible atribuir el efecto.
    """
    return {
        "id_caso": f"DIF-{n:03d}-{etiqueta}",
        "tipo_licencia": TipoLicencia.MA,
        "anios_experiencia": 12.0,
        "anios_licencia_extranjera": 0.0,
        "tiene_traduccion_oficial": False,
        "declaro_primera_licencia_en_llamada": True,
        "sdip_rating": 99,
        "tiene_violacion_mayor": False,
        "siniestros_ultimos_6_anios": 0,
        "tiene_siniestro_de_alto_valor": False,
        "valor_total_siniestros_anual": 0,
        "npc_ultimos_24_meses": False,
        "npc_ultimos_12_meses": 0,
        "tiene_historial_en_rmv": True,
        "tiene_poliza_propiedad_global": False,
        "puede_pagar_100_por_ciento": True,
        "meses_cobertura_continua": 60,
        "dias_lapso_actual": 0,
        "tipo_titulo": TipoVehiculo.CLEAR,
        "marca_vehiculo": "Toyota",
        "modelo_vehiculo": "Corolla",
        "valor_vehiculo_nuevo": 24_000,
        "millaje_anual": 12_000,
        "quiere_cobertura_total": True,
        "usa_rideshare": False,
        "convivientes_en_edad_de_manejar": 0,
        "num_vehiculos": 1,
        "num_conductores": 1,
        "conductores_excluidos": 0,
        "edad_conductor": 40,
        "estado_civil": "casado",
    }


# Cada entrada es (etiqueta, campos que cambian).
# Los pares "justo dentro / justo fuera" son la razón de ser de este modo:
# ahí viven los off-by-one, que es el error que casi se cuela con el SDIP.
_CASOS_DIFICILES: list[tuple[str, dict[str, Any]]] = [
    # --- Fronteras exactas de SDIP ---
    ("sdip-en-limite", {"sdip_rating": SDIP_MAXIMO_VOLUNTARIO}),
    ("sdip-uno-mas", {"sdip_rating": SDIP_MAXIMO_VOLUNTARIO + 1}),
    ("sdip-credito-99", {"sdip_rating": 99}),
    ("sdip-credito-98", {"sdip_rating": 98}),
    ("sdip-cero", {"sdip_rating": 0}),
    # --- DUI con puntos que alcanzan (el caso "Clean in 3") ---
    ("dui-puntos-ok", {"sdip_rating": 4, "tiene_violacion_mayor": True}),
    ("dui-puntos-altos", {"sdip_rating": 12, "tiene_violacion_mayor": True}),
    # --- Experiencia justo en el umbral ---
    ("exp-exacta-6", {"anios_experiencia": 6.0}),
    ("exp-apenas-menos", {"anios_experiencia": 5.9}),
    ("exp-cero", {"anios_experiencia": 0.2}),
    # --- Crédito por licencia extranjera, acumulativo ---
    ("credito-suma-justo", {
        "anios_experiencia": 1.0, "anios_licencia_extranjera": 5.0,
        "tiene_traduccion_oficial": True}),
    ("credito-sin-traduccion", {
        "anios_experiencia": 1.0, "anios_licencia_extranjera": 5.0,
        "tiene_traduccion_oficial": False}),
    ("credito-sin-anio-ma", {
        "anios_experiencia": 0.5, "anios_licencia_extranjera": 10.0,
        "tiene_traduccion_oficial": True}),
    ("licencia-extranjera", {"tipo_licencia": TipoLicencia.FOREIGN}),
    ("licencia-otro-estado", {"tipo_licencia": TipoLicencia.OUT_OF_STATE}),
    # --- Claims: 2 entra, 3 no ---
    ("claims-en-limite", {"siniestros_ultimos_6_anios": SINIESTROS_MAXIMOS}),
    ("claims-uno-mas", {"siniestros_ultimos_6_anios": SINIESTROS_MAXIMOS + 1}),
    ("claims-monto-limite", {
        "siniestros_ultimos_6_anios": 1,
        "valor_total_siniestros_anual": VALOR_MAXIMO_CLAIMS_ANUAL}),
    ("claims-monto-excedido", {
        "siniestros_ultimos_6_anios": 1,
        "valor_total_siniestros_anual": VALOR_MAXIMO_CLAIMS_ANUAL + 1}),
    # --- Cobertura previa y lapsos ---
    ("lapso-en-limite", {"dias_lapso_actual": DIAS_LAPSO_MAXIMOS}),
    ("lapso-uno-mas", {"dias_lapso_actual": DIAS_LAPSO_MAXIMOS + 1}),
    ("cobertura-exacta-12", {"meses_cobertura_continua": MESES_COBERTURA_MINIMOS}),
    ("cobertura-11-meses", {"meses_cobertura_continua": MESES_COBERTURA_MINIMOS - 1}),
    ("sin-cobertura-previa", {
        "meses_cobertura_continua": 0, "dias_lapso_actual": 900}),
    # --- NPC: no descarta, cambia forma de pago ---
    ("npc-reciente", {"npc_ultimos_24_meses": True, "npc_ultimos_12_meses": 1}),
    ("npc-con-propiedad", {
        "npc_ultimos_24_meses": True, "npc_ultimos_12_meses": 1,
        "tiene_poliza_propiedad_global": True}),
    ("npc-dos-en-12", {"npc_ultimos_24_meses": True, "npc_ultimos_12_meses": 2}),
    # --- Vehículo ---
    ("salvage", {"tipo_titulo": TipoVehiculo.SALVAGE}),
    ("reconstruido-full", {
        "tipo_titulo": TipoVehiculo.RECONSTRUIDO, "quiere_cobertura_total": True}),
    ("reconstruido-basica", {
        "tipo_titulo": TipoVehiculo.RECONSTRUIDO, "quiere_cobertura_total": False}),
    ("valor-en-limite", {"valor_vehiculo_nuevo": 150_000}),
    ("valor-uno-mas", {"valor_vehiculo_nuevo": 150_001}),
    ("cybertruck", {
        "marca_vehiculo": "Tesla", "modelo_vehiculo": "Cybertruck",
        "valor_vehiculo_nuevo": 100_000}),
    ("tesla-normal", {
        "marca_vehiculo": "Tesla", "modelo_vehiculo": "Model 3",
        "valor_vehiculo_nuevo": 45_000}),
    ("marca-inelegible", {
        "marca_vehiculo": "Ferrari", "modelo_vehiculo": "Roma",
        "valor_vehiculo_nuevo": 140_000}),
    # --- TNC y millaje ---
    ("tnc-millaje-ok", {"usa_rideshare": True, "millaje_anual": MILLAJE_MAXIMO_TNC}),
    ("tnc-millaje-excedido", {
        "usa_rideshare": True, "millaje_anual": MILLAJE_MAXIMO_TNC + 1}),
    ("millaje-alto-sin-tnc", {"usa_rideshare": False, "millaje_anual": 40_000}),
    # --- Edad ---
    ("edad-en-limite", {"edad_conductor": 80}),
    ("edad-uno-mas", {"edad_conductor": 81}),
    ("conductor-joven", {"edad_conductor": 18, "anios_experiencia": 0.5}),
    # --- Exclusiones y ratio ---
    ("una-exclusion", {"conductores_excluidos": 1}),
    ("dos-exclusiones", {"conductores_excluidos": 2}),
    ("ratio-sospechoso", {"num_vehiculos": 15, "num_conductores": 1}),
    # --- Combinaciones que deben descartar todo ---
    ("todo-mal", {
        "tipo_licencia": TipoLicencia.FOREIGN, "anios_experiencia": 0.5,
        "sdip_rating": 30, "tiene_violacion_mayor": True,
        "siniestros_ultimos_6_anios": 5, "meses_cobertura_continua": 0,
        "dias_lapso_actual": 1500, "edad_conductor": 85,
        "tipo_titulo": TipoVehiculo.SALVAGE}),
]


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------


def generar(
    n_realistas: int = 25,
    n_dificiles: int = 25,
    semilla: int = SEMILLA_POR_DEFECTO,
) -> list[PerfilCliente]:
    """Genera la cohorte completa.

    Los difíciles se toman en orden de `_CASOS_DIFICILES`, no al azar: cada
    uno prueba una frontera concreta y el orden importa para leer el reporte.
    """
    r = random.Random(semilla)
    clientes = [_cliente_realista(r, i + 1) for i in range(n_realistas)]

    for i, (etiqueta, cambios) in enumerate(_CASOS_DIFICILES[:n_dificiles], start=1):
        campos = _base_limpia(i, etiqueta)
        campos.update(cambios)
        clientes.append(PerfilCliente(**campos))

    return clientes


def guardar(clientes: list[PerfilCliente], ruta: str | Path) -> Path:
    """Guarda en JSON.

    JSON y no SQLite a propósito: todavía no se sabe qué consultas hacen
    falta. Meter una base de datos ahora sería resolver un problema que aún
    no existe. Migrar después es directo.
    """
    ruta = Path(ruta)
    datos = []
    for c in clientes:
        d = asdict(c)
        # Los Enum no son serializables directamente.
        for k, v in d.items():
            if hasattr(v, "value"):
                d[k] = v.value
        datos.append(d)
    ruta.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")
    return ruta


def cargar(ruta: str | Path) -> list[PerfilCliente]:
    datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
    clientes = []
    for d in datos:
        if d.get("tipo_licencia"):
            d["tipo_licencia"] = TipoLicencia(d["tipo_licencia"])
        if d.get("tipo_titulo"):
            d["tipo_titulo"] = TipoVehiculo(d["tipo_titulo"])
        clientes.append(PerfilCliente(**d))
    return clientes
