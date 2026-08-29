"""
preguntas.py — Slot filling determinista, compartido por CLI y web.

FASE 6.

QUÉ RESUELVE
------------
`sesion.py` manda TODA la conversación al modelo, turno tras turno. Eso
significa que un dato que se le escapó al modelo en el primer mensaje se le
sigue preguntando al modelo en el segundo, tercero, cuarto — con el mismo
riesgo de confundir un número con otro cada vez.

Este patrón tiene nombre en la industria: en sistemas de diálogo orientados
a tareas se llama "slot filling". La práctica establecida (Rasa, entre
otros frameworks) es que cuando un slot se puede llenar con una asignación
fija predefinida, el generador basado en LLM queda BLOQUEADO para ese slot
— el LLM solo trabaja donde no hay una regla determinista disponible.

Eso es exactamente lo que hace este módulo: separa el catálogo de preguntas
(qué se pregunta, en qué formato, con qué opciones) del *cómo* se pregunta,
para que tanto la terminal como la web puedan usarlo sin duplicar nada.

EL DISEÑO RESULTANTE
---------------------
    Primer mensaje       -> LLM (extractor.py). Rápido, cómodo, capta lo
                             obvio. Acepta el riesgo de una mala lectura.
    Todo lo que falte     -> determinista. Opciones exactas, números en
    después de esa        rango, sí/no. CERO texto libre, CERO modelo.
    primera pasada

El modelo nunca vuelve a tocar un campo después del primer intento. Si no
lo sacó bien la primera vez, se pregunta con una opción cerrada — no se le
da una segunda oportunidad de confundirlo con otro campo.
"""

from __future__ import annotations

from perfil_cliente import PerfilCliente, TipoLicencia, TipoVehiculo

# Cada campo: (tipo, texto es, texto en, opciones).
# "opciones" solo aplica a tipo == "opcion": lista de (clave, es, en, valor).
PREGUNTAS: dict[str, tuple] = {
    "tipo_licencia": (
        "opcion",
        "Tipo de licencia",
        "License type",
        [
            ("1", "Massachusetts", "Massachusetts", TipoLicencia.MA),
            ("2", "Otro estado", "Out of state", TipoLicencia.OUT_OF_STATE),
            ("3", "Extranjera", "Foreign", TipoLicencia.FOREIGN),
        ],
    ),
    "anios_experiencia": (
        "numero", "Años de experiencia (desde primera Class D)",
        "Years of experience (from first Class D)", None,
    ),
    "anios_licencia_extranjera": (
        "numero", "Años con licencia extranjera (0 si no aplica)",
        "Years with foreign license (0 if N/A)", None,
    ),
    "tiene_traduccion_oficial": (
        "sino", "¿Tiene traducción oficial de la licencia extranjera?",
        "Official translation of the foreign license?", None,
    ),
    "sdip_rating": (
        "entero", "SDIP rating del RMV (99 o 98 = crédito, 0-45 = puntos)",
        "SDIP rating from RMV (99 or 98 = credit, 0-45 = points)", None,
    ),
    "tiene_violacion_mayor": (
        "sino", "¿Tiene violación mayor (DUI, temeraria, fuga)?",
        "Major violation on record (DUI, reckless, hit and run)?", None,
    ),
    "siniestros_ultimos_6_anios": (
        "entero", "Claims en los últimos 6 años",
        "Claims in the past 6 years", None,
    ),
    "valor_total_siniestros_anual": (
        "entero", "Valor total de siniestros en el año, USD (0 si ninguno)",
        "Total claims amount for the year, USD (0 if none)", None,
    ),
    "meses_cobertura_continua": (
        "duracion_meses",
        "Cobertura continua — acepta '24', '2 años', '18 meses' (0 si nunca tuvo)",
        "Continuous coverage — accepts '24', '2 years', '18 months' (0 if never)",
        None,
    ),
    "dias_lapso_actual": (
        "duracion_dias",
        "Lapso desde la última cobertura — acepta '15', '2 meses', '1 año'",
        "Lapse since last coverage — accepts '15', '2 months', '1 year'",
        None,
    ),
    "npc_ultimos_24_meses": (
        "sino", "¿Cancelación por falta de pago en 24 meses?",
        "Cancelled for non-payment in the past 24 months?", None,
    ),
    "meses_desde_ultimo_npc": (
        "duracion_meses",
        "¿Hace cuánto fue el último NPC? (Enter si nunca)",
        "How long since the last NPC? (Enter if never)", None,
    ),
    "usa_rideshare": (
        "sino",
        "¿Realiza Uber o actividades similares? (rideshare, delivery, apps)",
        "Does Uber or similar activities? (rideshare, delivery, apps)",
        None,
    ),
    "millaje_anual": (
        "entero", "Millaje anual (calculado del odómetro)",
        "Annual mileage (from odometer)", None,
    ),
    "tipo_titulo": (
        "opcion", "Tipo de título del vehículo", "Vehicle title type",
        [
            ("1", "Limpio", "Clear", TipoVehiculo.CLEAR),
            ("2", "Salvage", "Salvage", TipoVehiculo.SALVAGE),
            ("3", "Reconstruido", "Reconstructed", TipoVehiculo.RECONSTRUIDO),
        ],
    ),
    "quiere_cobertura_total": (
        "sino", "¿Quiere cobertura total?", "Wants full coverage?", None,
    ),
    # Marca y modelo van separados: MAPFRE acepta Tesla salvo el
    # Cybertruck. Tratarlo como marca bloquearía todos los Tesla.
    "marca_vehiculo": (
        "texto", "Marca del vehículo (MAPFRE tiene marcas inelegibles)",
        "Vehicle make (MAPFRE has ineligible makes)", None,
    ),
    "modelo_vehiculo": (
        "texto", "Modelo del vehículo", "Vehicle model", None,
    ),
    "valor_vehiculo_nuevo": (
        "entero", "Valor del vehículo nuevo, USD (Cost New)",
        "Vehicle cost new, USD", None,
    ),
    # Solo importa para National General, tope 80. Si ya quedó descartado
    # por otra razón, esta pregunta no aparece.
    "edad_conductor": (
        "entero", "Edad del conductor (solo aplica a National General, tope 80)",
        "Driver age (National General only, cap is 80)", None,
    ),
    "conductores_excluidos": (
        "entero", "Conductores excluidos", "Excluded drivers", None,
    ),
}


# Unidades reconocidas al escribir una duración. La conversión la hace
# Python, no el usuario: pedirle a un CSR que convierta años a meses
# mentalmente es una fuente de error gratuita — el mismo principio que ya
# se aplicó para que el extractor no hiciera esa aritmética tampoco.
_UNIDADES_MESES = {
    "a": 12, "ano": 12, "anos": 12, "año": 12, "años": 12, "anio": 12,
    "y": 12, "yr": 12, "yrs": 12, "year": 12, "years": 12,
    "m": 1, "mes": 1, "meses": 1, "mo": 1, "month": 1, "months": 1,
}
_UNIDADES_DIAS = {
    "d": 1, "dia": 1, "dias": 1, "día": 1, "días": 1, "day": 1, "days": 1,
    "m": 30, "mes": 30, "meses": 30, "mo": 30, "month": 30, "months": 30,
    "a": 365, "ano": 365, "anos": 365, "año": 365, "años": 365,
    "y": 365, "yr": 365, "yrs": 365, "year": 365, "years": 365,
}

_AFIRMATIVO = {
    "s", "si", "sí", "sip", "y", "ye", "yes", "yep", "1", "true", "v",
    "correcto", "afirmativo", "claro", "ok", "x",
}
_NEGATIVO = {
    "n", "no", "nop", "nope", "0", "false", "f", "ninguno", "ninguna",
    "nada", "negativo", "nunca",
}


def parsear_duracion(
    texto: str, unidades: dict[str, int], por_defecto: int
) -> int | None:
    """Convierte '24', '2 años', '18 meses' o '1.5y' a un entero."""
    t = texto.strip().lower().replace(",", ".")
    if not t:
        return None
    numero = ""
    for ch in t:
        if ch.isdigit() or ch == ".":
            numero += ch
        elif numero:
            break
    if not numero:
        return None
    unidad = t[len(numero):].strip()
    factor = unidades.get(unidad, por_defecto) if unidad else por_defecto
    try:
        return round(float(numero) * factor)
    except ValueError:
        return None


def parsear_valor(campo: str, texto: str) -> object:
    """Convierte texto libre al tipo que espera el campo. None si no entiende.

    Usada por la web, donde no hay un bucle de "repregunta hasta que
    entienda" como en terminal — hay que decidir en un solo intento.
    """
    tipo = PREGUNTAS[campo][0]
    opciones = PREGUNTAS[campo][3]
    t = texto.strip()

    if tipo == "opcion":
        bajo = t.lower()
        for clave, es, en, valor in opciones:
            if t == clave or bajo in (es.lower(), en.lower()):
                return valor
        return None

    if tipo == "sino":
        bajo = t.lower()
        if bajo in _AFIRMATIVO:
            return True
        if bajo in _NEGATIVO:
            return False
        return None

    if tipo == "duracion_meses":
        return parsear_duracion(t, _UNIDADES_MESES, 1)
    if tipo == "duracion_dias":
        return parsear_duracion(t, _UNIDADES_DIAS, 1)

    if tipo in ("entero", "numero"):
        limpio = t.replace("$", "").replace(",", "").replace(" ", "")
        if not limpio:
            return None
        try:
            return int(float(limpio)) if tipo == "entero" else float(limpio)
        except ValueError:
            return None

    return t or None


def siguiente_campo_pendiente(perfil: PerfilCliente, orden: tuple) -> str | None:
    """El primer campo de `orden` que sigue en None y tiene pregunta."""
    for campo in orden:
        if campo in PREGUNTAS and getattr(perfil, campo, None) is None:
            return campo
    return None
