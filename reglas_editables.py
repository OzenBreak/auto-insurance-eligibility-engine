"""
reglas_editables.py — Consultar y modificar las reglas desde el chat.

FASE 4.

POR QUÉ EXISTE
--------------
Hasta acá, cambiar un umbral exigía editar un archivo `.py`. Eso significa
que solo quien programa puede mantener las reglas — y las reglas de
underwriting cambian, mientras que el motor no.

Esto invierte la dependencia: quien conoce el negocio actualiza las reglas
sin tocar código, desde el mismo chat donde cotiza.

CERO DEPENDENCIAS, IGUAL
------------------------
Se usa JSON de la librería estándar, no YAML. YAML se lee mejor a mano,
pero exigiría instalar PyYAML y romper el "superficie de ataque cero" que
el proyecto mantiene desde el día uno.

Y el formato es irrelevante para el usuario: **nadie edita el archivo a
mano**. Se edita por el chat, y el archivo es solo dónde queda guardado.

TRES GARANTÍAS
--------------
1. CONTRASEÑA. Cambiar una regla de elegibilidad no es algo que deba poder
   hacer cualquiera que abra el programa.

2. REGISTRO. Cada cambio queda anotado con qué regla, valor anterior, valor
   nuevo y cuándo. Sin eso, una regla mal cambiada es imposible de rastrear
   —y ya vimos en este proyecto que un umbral movido por error manda al
   mercado residual negocio perfectamente colocable.

3. VALIDACIÓN. Un SDIP de 500 o una experiencia negativa se rechazan antes
   de guardarse. El archivo nunca queda en un estado que rompa el motor.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from reglas_carriers import CARRIERS, TipoMercado
from rmv import ZONA_MA

ARCHIVO_REGLAS = Path("reglas.json")
ARCHIVO_HISTORIAL = Path("reglas_historial.json")

# La contraseña sale de una variable de entorno. NUNCA se escribe en el
# código: un valor por defecto en el repositorio es lo mismo que no tener
# contraseña. Si no está definida, la edición queda deshabilitada y se
# explica cómo activarla.
VARIABLE_PASS = "UNDERWRITING_PASS"


# Qué campos se pueden editar y en qué rango. Fuera de esta lista, nada se
# puede cambiar desde el chat — el resto de la tabla (nombres de carrier,
# tipo de mercado, listas de marcas) requiere criterio y va en código.
EDITABLES: dict[str, dict[str, Any]] = {
    "anios_experiencia_minimos": {
        "es": "Años de experiencia mínimos",
        "en": "Minimum years of experience",
        "tipo": "entero_o_nada",
        "min": 0,
        "max": 25,
    },
    "sdip_maximo": {
        "es": "Puntos SDIP máximos",
        "en": "Maximum SDIP points",
        "tipo": "entero_o_nada",
        "min": 0,
        "max": 45,
    },
    "siniestros_maximos": {
        "es": "Claims máximos",
        "en": "Maximum claims",
        "tipo": "entero_o_nada",
        "min": 0,
        "max": 20,
    },
    "millaje_maximo_tnc": {
        "es": "Millaje máximo con TNC",
        "en": "Maximum mileage with TNC",
        "tipo": "entero_o_nada",
        "min": 1_000,
        "max": 200_000,
    },
    "edad_maxima": {
        "es": "Edad máxima del conductor",
        "en": "Maximum driver age",
        "tipo": "entero_o_nada",
        "min": 50,
        "max": 110,
    },
    "valor_vehiculo_maximo": {
        "es": "Valor máximo del vehículo (USD)",
        "en": "Maximum vehicle value (USD)",
        "tipo": "entero_o_nada",
        "min": 10_000,
        "max": 5_000_000,
    },
    "max_conductores_excluidos": {
        "es": "Conductores excluidos permitidos",
        "en": "Excluded drivers allowed",
        "tipo": "entero_o_nada",
        "min": 0,
        "max": 5,
    },
    "exige_cobertura_previa": {
        "es": "Exige cobertura previa",
        "en": "Requires prior coverage",
        "tipo": "si_no",
    },
    "permite_tnc": {
        "es": "Permite TNC / rideshare",
        "en": "Allows TNC / rideshare",
        "tipo": "si_no",
    },
    "acepta_credito_licencia_extranjera": {
        "es": "Acepta crédito por licencia extranjera",
        "en": "Accepts foreign license credit",
        "tipo": "si_no_o_nada",
    },
}


@dataclass
class ResultadoCambio:
    ok: bool
    mensaje: str
    anterior: Any = None
    nuevo: Any = None


def _ahora() -> str:
    return datetime.now(tz=ZONA_MA).isoformat(timespec="seconds")


def _valores_actuales() -> dict[str, dict[str, Any]]:
    """Lee la tabla en código y le aplica encima lo guardado en disco.

    El código es la base; el archivo son las modificaciones. Así, si el
    archivo se borra o se corrompe, el sistema vuelve a un estado válido
    conocido en vez de quedar sin reglas.
    """
    base = {
        c.nombre: {campo: getattr(c, campo) for campo in EDITABLES}
        for c in CARRIERS
    }
    if ARCHIVO_REGLAS.exists():
        try:
            guardado = json.loads(ARCHIVO_REGLAS.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return base
        for carrier, campos in guardado.items():
            if carrier in base:
                for campo, valor in campos.items():
                    if campo in EDITABLES:
                        base[carrier][campo] = valor
    return base


def _guardar(valores: dict[str, dict[str, Any]]) -> None:
    ARCHIVO_REGLAS.write_text(
        json.dumps(valores, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def _registrar(carrier: str, campo: str, anterior: Any, nuevo: Any) -> None:
    """Anota el cambio. Sin registro, una regla mal cambiada no se rastrea."""
    historial: list[dict[str, Any]] = []
    if ARCHIVO_HISTORIAL.exists():
        try:
            historial = json.loads(ARCHIVO_HISTORIAL.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            historial = []
    historial.append(
        {
            "fecha": _ahora(),
            "carrier": carrier,
            "campo": campo,
            "anterior": anterior,
            "nuevo": nuevo,
        }
    )
    ARCHIVO_HISTORIAL.write_text(
        json.dumps(historial, indent=2, ensure_ascii=False), encoding="utf-8"
    )


# ---------------------------------------------------------------------------
# Consulta
# ---------------------------------------------------------------------------

TEXTOS: dict[str, dict[str, str]] = {
    "titulo": {"es": "REGLAS POR CARRIER", "en": "RULES BY CARRIER"},
    "voluntario": {"es": "voluntario", "en": "voluntary"},
    "residual": {"es": "residual", "en": "residual"},
    "sin_tope": {"es": "sin tope", "en": "no limit"},
    "si": {"es": "sí", "en": "yes"},
    "no": {"es": "no", "en": "no"},
    "desconocido": {"es": "por confirmar", "en": "to be confirmed"},
    "no_existe": {"es": "No existe ese carrier", "en": "No such carrier"},
    "campos": {"es": "Campos editables", "en": "Editable fields"},
    "sin_pass": {
        "es": "Edición deshabilitada. Para activarla, define la contraseña:\n"
        "    set -x UNDERWRITING_PASS tu_clave",
        "en": "Editing disabled. To enable it, set the password:\n"
        "    set -x UNDERWRITING_PASS your_key",
    },
    "pass_mal": {"es": "Contraseña incorrecta", "en": "Wrong password"},
    "cambiado": {"es": "Cambiado", "en": "Changed"},
    "fuera_rango": {
        "es": "Valor fuera de rango. Debe estar entre {min} y {max}",
        "en": "Value out of range. It must be between {min} and {max}",
    },
    "no_editable": {
        "es": "Ese campo no se puede editar desde el chat",
        "en": "That field cannot be edited from the chat",
    },
    "sin_cambios": {
        "es": "Todavía no se ha modificado ninguna regla",
        "en": "No rules have been modified yet",
    },
    "historial": {"es": "Cambios registrados", "en": "Logged changes"},
}


def _t(clave: str, idioma: str, **kw: object) -> str:
    return TEXTOS[clave][idioma].format(**kw)


def _mostrar_valor(campo: str, valor: Any, idioma: str) -> str:
    tipo = EDITABLES[campo]["tipo"]
    if valor is None:
        return _t("sin_tope" if tipo == "entero_o_nada" else "desconocido", idioma)
    if isinstance(valor, bool):
        return _t("si" if valor else "no", idioma)
    return f"{valor:,}" if isinstance(valor, int) and valor >= 1000 else str(valor)


def listar_reglas(carrier: str | None = None, idioma: str = "es") -> str:
    """Muestra las reglas. Sin argumento, todas; con uno, solo ese carrier."""
    valores = _valores_actuales()
    o: list[str] = []

    if carrier:
        coincide = [n for n in valores if carrier.lower() in n.lower()]
        if not coincide:
            return f"  {_t('no_existe', idioma)}: {carrier}"
        nombres = coincide
    else:
        nombres = list(valores)
        o.append(f"  {_t('titulo', idioma)}")
        o.append("")

    for nombre in nombres:
        c = next(x for x in CARRIERS if x.nombre == nombre)
        mercado = _t(
            "voluntario" if c.tipo_mercado is TipoMercado.VOLUNTARIO else "residual",
            idioma,
        )
        o.append(f"  {nombre}  [{mercado}]")
        for campo, meta in EDITABLES.items():
            etiqueta = meta[idioma]
            valor = _mostrar_valor(campo, valores[nombre][campo], idioma)
            o.append(f"      {etiqueta:<38} {valor}")
        o.append("")

    return "\n".join(o).rstrip()


# ---------------------------------------------------------------------------
# Edición
# ---------------------------------------------------------------------------


def edicion_habilitada() -> bool:
    return bool(os.environ.get(VARIABLE_PASS))


def verificar_pass(intento: str) -> bool:
    esperado = os.environ.get(VARIABLE_PASS, "")
    return bool(esperado) and intento == esperado


def _convertir(campo: str, texto: str, idioma: str) -> tuple[bool, Any, str]:
    """Convierte y valida. Devuelve (ok, valor, mensaje de error)."""
    meta = EDITABLES[campo]
    limpio = texto.strip().lower()

    if limpio in ("nada", "none", "null", "-", "sin tope", "sin limite"):
        if meta["tipo"] == "si_no":
            return False, None, _t("fuera_rango", idioma, min="sí", max="no")
        return True, None, ""

    if meta["tipo"] in ("si_no", "si_no_o_nada"):
        if limpio in ("si", "sí", "yes", "y", "1", "true"):
            return True, True, ""
        if limpio in ("no", "n", "0", "false"):
            return True, False, ""
        return False, None, _t("fuera_rango", idioma, min="sí", max="no")

    try:
        valor = int(float(limpio.replace(",", "").replace("$", "")))
    except ValueError:
        return False, None, _t("fuera_rango", idioma, min=meta["min"], max=meta["max"])

    if not (meta["min"] <= valor <= meta["max"]):
        return False, None, _t("fuera_rango", idioma, min=meta["min"], max=meta["max"])
    return True, valor, ""


def cambiar_regla(
    carrier: str, campo: str, texto_valor: str, idioma: str = "es"
) -> ResultadoCambio:
    """Cambia una regla y lo registra. La contraseña se verifica antes."""
    valores = _valores_actuales()

    coincide = [n for n in valores if carrier.lower() in n.lower()]
    if not coincide:
        return ResultadoCambio(
            ok=False, mensaje=f"{_t('no_existe', idioma)}: {carrier}"
        )
    nombre = coincide[0]

    if campo not in EDITABLES:
        disponibles = ", ".join(EDITABLES)
        return ResultadoCambio(
            ok=False,
            mensaje=f"{_t('no_editable', idioma)}.\n"
            f"  {_t('campos', idioma)}: {disponibles}",
        )

    ok, valor, error = _convertir(campo, texto_valor, idioma)
    if not ok:
        return ResultadoCambio(ok=False, mensaje=error)

    anterior = valores[nombre][campo]
    valores[nombre][campo] = valor
    _guardar(valores)
    _registrar(nombre, campo, anterior, valor)

    return ResultadoCambio(
        ok=True,
        mensaje=f"{_t('cambiado', idioma)}: {nombre} · {EDITABLES[campo][idioma]}: "
        f"{_mostrar_valor(campo, anterior, idioma)} → "
        f"{_mostrar_valor(campo, valor, idioma)}",
        anterior=anterior,
        nuevo=valor,
    )


def ver_historial(idioma: str = "es") -> str:
    if not ARCHIVO_HISTORIAL.exists():
        return f"  {_t('sin_cambios', idioma)}"
    try:
        historial = json.loads(ARCHIVO_HISTORIAL.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return f"  {_t('sin_cambios', idioma)}"
    if not historial:
        return f"  {_t('sin_cambios', idioma)}"

    o = [f"  {_t('historial', idioma)}:", ""]
    for h in historial[-20:]:
        etiqueta = EDITABLES.get(h["campo"], {}).get(idioma, h["campo"])
        o.append(
            f"  {h['fecha'][:16]}  {h['carrier']} · {etiqueta}: "
            f"{h['anterior']} → {h['nuevo']}"
        )
    return "\n".join(o)
