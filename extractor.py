"""
extractor.py — Lenguaje natural → PerfilCliente.

FASE 3, PASO 1.

QUÉ HACE
--------
Convierte una frase como:

    "Cliente de 8 años de experiencia MA, tiene 2 carros, no hacen uber
     y veo solo 1 claim de 5420"

en un `PerfilCliente` con los campos que se pudieron identificar. Los que no
aparecen quedan en `None`, y el motor los pide.

POR QUÉ PYTHON Y NO n8n
------------------------
El extractor está fuertemente acoplado al código: su única salida válida es
un `PerfilCliente`. No es un flujo entre sistemas, es una función que rellena
una estructura.

Además:
  - Se puede probar. Entra en `test_motor.py` y `verificar.sh` lo verifica.
    Un workflow visual solo se prueba abriendo el navegador y mirando.
  - Se despliega en cualquier parte, incluido Windows, que es lo único que
    GIS soporta.
  - Conserva las dos opciones: n8n puede llamar a este script más adelante.
    Al revés no funciona — portar un workflow a código es reescribirlo.

REGLA DE SEGURIDAD CENTRAL
--------------------------
Ante la duda, `None`.

Inventar un SDIP es mucho peor que preguntarlo. El motor ya sabe manejar
información faltante: devuelve INDETERMINADO y dice qué falta. Un extractor
que adivina rompe esa garantía y produce decisiones con datos falsos.

Por eso el prompt es explícito en esto, y por eso hay una capa de validación
que descarta valores fuera de rango en vez de aceptarlos.

CERO DEPENDENCIAS
-----------------
Habla con Ollama por `urllib`, de la librería estándar. El proyecto mantiene
superficie de ataque cero.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

from perfil_cliente import PerfilCliente, TipoLicencia, TipoVehiculo

# El modelo se puede cambiar sin tocar código. En una máquina con GPU,
# qwen3:8b va bien. En una sin GPU habría que bajar a 3b o menos, con la
# pérdida de precisión que eso implica — por eso es configurable.
MODELO_POR_DEFECTO = "qwen3:8b"
URL_OLLAMA = "http://localhost:11434/api/chat"
# 120s era demasiado: el usuario se queda mirando una pantalla muerta sin
# saber si funciona. A 45s falla rápido y sugiere un modelo más pequeño,
# que es la acción correcta cuando el modelo grande no da abasto.
# 45s alcanza cuando el modelo YA está cargado en memoria. La primera
# llamada tras arrancar Ollama tarda más porque tiene que cargar los 5 GB
# del modelo a la VRAM — por eso `precalentar()` existe.
TIMEOUT_SEGUNDOS = 90


# ---------------------------------------------------------------------------
# Esquema — obliga al modelo a devolver JSON con esta forma exacta
# ---------------------------------------------------------------------------
#
# Ollama acepta un esquema JSON y fuerza al modelo a respetarlo. Eso elimina
# de raíz el problema que apareció con el HTTP Request Tool en n8n: el agente
# mandaba parámetros incompletos y había que hardcodear lo fijo en la URL.
# Con esquema forzado, la salida no puede tener otra forma.
#
# Todos los campos admiten null. Es deliberado: null significa "no lo dijo",
# y es la respuesta correcta cuando el dato no está en la frase.

# DOS PASADAS, NO UNA.
#
# HALLAZGO tras cinco intentos: con 23 campos en un solo esquema, qwen3:8b
# llena entre 4 y 6 — siempre. CUÁLES llena depende de qué se enfatizó más
# recientemente en el prompt, no de qué dice la frase. Agregar guía para
# unos campos hacía que perdiera otros.
#
# No es un problema de prompt: es capacidad. La literatura lo confirma —
# la exactitud por campo cae a medida que crece el esquema.
#
# La solución no es quitar campos, es partir la extracción en dos llamadas
# con ~10 campos cada una, que es el rango donde el modelo sí acierta. Los
# resultados se fusionan.
#
# Cuesta dos llamadas en vez de una. Con think:false cada una es rápida.

# Grupo 1 — historial del conductor. Es lo que decide la elegibilidad.
CAMPOS_HISTORIAL = [
    "tipo_licencia",
    "anios_experiencia",
    "sdip_rating",
    "tiene_violacion_mayor",
    "siniestros_ultimos_6_anios",
    "valor_total_siniestros_anual",
    "usa_rideshare",
]

# CAMPOS QUE NO SE EXTRAEN, A PROPÓSITO:
#   num_vehiculos · num_conductores · conductores_excluidos
#
# Nadie dice "tengo 1 conductor" en una frase. Son huecos que el modelo
# rellena con lo más común, y así inventó "1 vehículo, 1 conductor, 0
# exclusiones" en una frase que no mencionaba ninguno de los tres.
#
# Se preguntan, no se infieren. Un campo vacío el motor lo pide; un campo
# inventado produce una decisión falsa que nadie detecta.

# Grupo 2 — historial de pago y tiempos. Se separó del grupo 1 porque los
# campos de cantidad+unidad lo empujaron a 14, y por encima de ~10 el
# modelo empieza a rellenar huecos.
CAMPOS_PAGO = [
    "npc_ultimos_24_meses",
    "npc_ultimos_12_meses",
    "npc_cantidad",
    "npc_unidad",
    "cobertura_cantidad",
    "cobertura_unidad",
    "lapso_cantidad",
    "lapso_unidad",
]

# Grupo 3 — vehículo. Detalles que afinan, pero rara vez descartan.
CAMPOS_VEHICULO = [
    "edad_conductor",
    "tipo_titulo",
    "quiere_cobertura_total",
    "marca_vehiculo",
    "modelo_vehiculo",
    "valor_vehiculo_nuevo",
    "millaje_anual",
    "anios_licencia_extranjera",
    "tiene_traduccion_oficial",
]

ESQUEMA: dict = {
    "type": "object",
    "properties": {
        "tipo_licencia": {
            "type": ["string", "null"],
            "enum": ["massachusetts", "fuera_de_estado", "extranjera", None],
        },
        "anios_experiencia": {"type": ["number", "null"]},
        "anios_licencia_extranjera": {"type": ["number", "null"]},
        "tiene_traduccion_oficial": {"type": ["boolean", "null"]},
        "sdip_rating": {"type": ["integer", "null"]},
        "tiene_violacion_mayor": {"type": ["boolean", "null"]},
        "siniestros_ultimos_6_anios": {"type": ["integer", "null"]},
        "valor_total_siniestros_anual": {"type": ["integer", "null"]},
        "npc_ultimos_24_meses": {"type": ["boolean", "null"]},
        "npc_ultimos_12_meses": {"type": ["integer", "null"]},
    # BUG REAL: estos dos nunca se agregaron al esquema JSON, solo a
    # GUIA/ANCLAS/RANGOS. Ollama nunca podía devolverlos, así que
    # _validar los tiraba siempre por "campo inexistente" — la ruta de
    # cantidad+unidad del NPC nunca funcionó hasta este fix.
    "npc_cantidad": {"type": ["number", "null"]},
    "npc_unidad": {
        "type": ["string", "null"],
        "enum": ["dias", "meses", "anios", None],
    },
    "meses_desde_ultimo_npc": {"type": ["integer", "null"]},
        # CANTIDAD + UNIDAD, no el valor ya convertido.
        #
        # Pedirle al modelo "3 años de cobertura -> 36 meses" es pedirle que
        # haga aritmética, que es lo que peor hace. Y falla de forma
        # inconsistente: a veces convierte, a veces devuelve el número tal
        # cual, y no hay manera de saber cuál de las dos hizo.
        #
        # Ahora reporta lo que LEE ("3", "años") y Python multiplica. Es el
        # principio de siempre: herramienta determinista para trabajo
        # determinista.
        "cobertura_cantidad": {"type": ["number", "null"]},
        "cobertura_unidad": {
            "type": ["string", "null"],
            "enum": ["dias", "meses", "anios", None],
        },
        "lapso_cantidad": {"type": ["number", "null"]},
        "lapso_unidad": {
            "type": ["string", "null"],
            "enum": ["dias", "meses", "anios", None],
        },
        "meses_cobertura_continua": {"type": ["integer", "null"]},
        "dias_lapso_actual": {"type": ["integer", "null"]},
        "tipo_titulo": {
            "type": ["string", "null"],
            "enum": ["clear", "salvage", "reconstructed", None],
        },
        "quiere_cobertura_total": {"type": ["boolean", "null"]},
        "marca_vehiculo": {"type": ["string", "null"]},
        "modelo_vehiculo": {"type": ["string", "null"]},
        "valor_vehiculo_nuevo": {"type": ["integer", "null"]},
        "usa_rideshare": {"type": ["boolean", "null"]},
        "millaje_anual": {"type": ["integer", "null"]},
        "edad_conductor": {"type": ["integer", "null"]},
        "num_vehiculos": {"type": ["integer", "null"]},
        "num_conductores": {"type": ["integer", "null"]},
        "conductores_excluidos": {"type": ["integer", "null"]},
    },
    "required": [],
}


# ---------------------------------------------------------------------------
# Guarda contra fabricación desde entrada vacía
# ---------------------------------------------------------------------------
#
# HALLAZGO REAL (10 ago 2026): con la entrada "tu frase" —dos palabras, cero
# datos— qwen3:14b devolvió SEIS campos completos: 10 años de experiencia,
# 2 vehículos, 3 claims, licencia de MA, sin rideshare, $2000 en claims.
# Los 3 claims descartaron a los cuatro carriers voluntarios.
#
# Una decisión de negocio completa, construida sobre nada.
#
# La validación de rangos NO lo detecta: todos esos valores son plausibles.
# Se detecta lo imposible, no lo inventado-pero-razonable.
#
# Nota incómoda: el modelo de 14B alucinó donde el de 8B (con una frase
# real) acertó los seis campos. Más parámetros no es más honestidad.
#
# Por eso la defensa va ANTES de llamar al modelo: si la entrada no tiene
# suficiente sustancia, no se pregunta. Un modelo al que no se le pregunta
# no puede inventar.

MINIMO_PALABRAS = 4
MINIMO_CARACTERES = 15

# Señales de que la frase habla de un cliente de seguros. No hace falta que
# aparezcan todas — con una basta para considerar que hay contenido real.
_SENALES = {
    "año", "años", "anio", "year", "years", "yr", "yrs",
    "licencia", "license", "ma", "massachusetts", "estado", "state",
    "extranjera", "foreign",
    "sdip", "punto", "puntos", "point", "points",
    "claim", "claims", "siniestro", "siniestros", "accidente", "accidentes",
    "carro", "carros", "auto", "autos", "vehiculo", "vehículo", "vehiculos",
    "vehículos", "car", "cars", "vehicle", "vehicles",
    "uber", "lyft", "rideshare", "delivery",
    "cobertura", "coverage", "seguro", "seguros", "insurance", "poliza",
    "póliza", "policy", "lapso", "lapse",
    "npc", "pago", "payment", "cancelacion", "cancelación",
    "salvage", "reconstruido", "reconstructed", "titulo", "título", "title",
    "millas", "miles", "millaje", "mileage", "odometro", "odómetro",
    "edad", "age", "conductor", "conductores", "driver", "drivers",
    "cliente", "customer", "dui", "violacion", "violación", "violation",
}


def _tiene_sustancia(texto: str) -> tuple[bool, str]:
    """¿Vale la pena preguntarle al modelo? Devuelve (sí/no, motivo)."""
    limpio = texto.strip()
    if len(limpio) < MINIMO_CARACTERES:
        return False, (
            f"La descripción es demasiado corta ({len(limpio)} caracteres). "
            f"Describe al cliente con más detalle."
        )

    palabras = re.findall(r"[\w']+", limpio.lower())
    if len(palabras) < MINIMO_PALABRAS:
        return False, (
            f"Solo {len(palabras)} palabras. Describe al cliente con más detalle."
        )

    # Un número suelto también es señal: "8 años", "1 claim de 5420".
    hay_numero = any(c.isdigit() for c in limpio)
    if not (_SENALES & set(palabras)) and not hay_numero:
        return False, (
            "La descripción no menciona ningún dato de seguros reconocible. "
            "Incluye cosas como años de experiencia, licencia, claims o SDIP."
        )

    # BUG REAL (escenario 20): "¿Qué carriers aceptan licencia extranjera?"
    # tiene palabras clave del dominio ("licencia", "extranjera") y por
    # eso pasaba el chequeo de arriba, pero es una PREGUNTA sobre las
    # reglas, no la descripción de un cliente. El modelo extrajo
    # tipo_licencia=extranjera solo porque la palabra aparecía ahí.
    #
    # Se bloquea solo cuando la pregunta además NO trae ningún dígito:
    # una pregunta con números ("¿un cliente de 5 años calificaría?")
    # puede sí traer datos reales, y ahí es mejor intentar extraerlos.
    es_pregunta = limpio.startswith("¿") or limpio.rstrip().endswith("?")
    if es_pregunta and not hay_numero:
        return False, (
            "Parece una pregunta sobre las reglas, no la descripción de "
            "un cliente. Describe al cliente para poder evaluarlo."
        )

    return True, ""


def _esquema_de(campos: list[str]) -> dict:
    """Esquema con solo esos campos. Menos huecos, menos invención."""
    return {
        "type": "object",
        "properties": {
            k: v for k, v in ESQUEMA["properties"].items() if k in campos
        },
        "required": [],
    }


# Guía por campo. Cada pasada recibe SOLO las líneas de sus campos: darle
# al modelo la guía de campos que no puede devolver es ruido que compite
# con lo que sí debe extraer.
GUIA: dict[str, str] = {
    "tipo_licencia": "MA/Massachusetts -> massachusetts. "
    "Otro estado -> fuera_de_estado. Extranjera/foreign -> extranjera. "
    "'licencia MA de 40 años' -> massachusetts (los años son de "
    "experiencia, no cambian el tipo de licencia).",
    "anios_experiencia": "años manejando o con licencia. '5 years' -> 5.",
    "sdip_rating": "puntos SDIP. 99 y 98 son códigos de crédito.",
    "tiene_violacion_mayor": "DUI, DWI, conducción temeraria, fuga.",
    "siniestros_ultimos_6_anios": "cantidad de claims. '5 claims' -> 5.",
    "valor_total_siniestros_anual": "monto en dólares de los claims.",
    "cobertura_cantidad": "cuánto tiempo CON seguro, solo el número "
    "PEGADO a la palabra cobertura/coverage. Si la frase tiene varios "
    "números (años de experiencia, de licencia, de cobertura), usa "
    "SOLO el que está junto a 'cobertura'/'coverage', ignora los demás. "
    "'6 years MA license... 3 years of coverage' -> 3, NO 6.",
    "cobertura_unidad": "la unidad: dias/days, meses/months, o "
    "anios/years. SIEMPRE repórtala si dices una cantidad de cobertura.",
    "lapso_cantidad": "cuánto tiempo SIN seguro, el número PEGADO a "
    "lapso/lapse. 'lapsed 8 months ago' -> 8. Ignora otros números de "
    "la frase que hablen de otra cosa.",
    "lapso_unidad": "la unidad: dias/days, meses/months, o anios/years.",
    "npc_ultimos_24_meses": "hubo cancelación por falta de pago (non-pay, "
    "NPC) DENTRO de los últimos 24 meses. Si fue hace más de 2 años, "
    "es false. 'un NPC hace 3 años' -> false.",
    "npc_ultimos_12_meses": "cuántos NPC hubo DENTRO de los últimos 12 "
    "meses. Si el NPC fue hace más de un año, es 0.",
    "npc_cantidad": "hace cuánto fue el NPC más reciente, el número "
    "PEGADO a 'hace' junto al NPC. 'cancelación hace 18 meses' -> 18, "
    "NO tomes otro número de la frase (años de experiencia, SDIP, etc).",
    "npc_unidad": "la unidad de lo anterior: dias, meses o anios.",
    "usa_rideshare": "Uber, Lyft, rideshare, delivery. "
    "'does not use the car for Uber' -> false.",
    "edad_conductor": "edad en años. '82-year-old' o '82 años' -> 82.",
    "tipo_titulo": "salvage, reconstruido/reconstructed, o clear.",
    "quiere_cobertura_total": "full coverage, cobertura total.",
    "marca_vehiculo": "Toyota, Honda, Tesla.",
    "modelo_vehiculo": "Corolla, Civic, Model 3.",
    "valor_vehiculo_nuevo": "precio del vehículo, en dólares. "
    "'worth $150,000' -> 150000. 'vale 45000' -> 45000.",
    "millaje_anual": "millas por año.",
    "num_vehiculos": "'2 carros' -> 2.",
    "num_conductores": "cuántas personas manejan.",
    "conductores_excluidos": "cuántos conductores se excluyen.",
    "anios_licencia_extranjera": "años con licencia de otro país.",
    "tiene_traduccion_oficial": "si la licencia extranjera está traducida.",
}


def _instrucciones_de(campos: list[str]) -> str:
    """Instrucciones con la guía de SOLO estos campos."""
    lineas = [
        "Extrae datos de seguros de auto de la frase. Puede venir en",
        "español, en inglés, o mezclando ambos.",
        "",
        "Si un dato NO está en la frase, devuelve null.",
        "NUNCA inventes. NUNCA asumas. Un null es correcto y esperado.",
        "",
        "Una negación SÍ es un dato: 'no hacen uber' es false, no null.",
        "'un cliente joven' NO es una edad, pero '82 años' SÍ lo es.",
        "'bastante experiencia' NO es un número. 'un par' NO es 2.",
        "",
        "Si la frase se corrige a sí misma, usa el ÚLTIMO valor:",
        "'5 años, perdón, son 15' -> 15.",
        "",
        "Si la frase no habla de un cliente de auto (una pregunta, un",
        "seguro de hogar), devuelve todo null.",
        "",
        "Campos:",
    ]
    lineas += [f"- {c}: {GUIA[c]}" for c in campos if c in GUIA]
    lineas += ["", "Responde únicamente con el JSON."]
    return "\n".join(lineas)


@dataclass
class ResultadoExtraccion:
    """Lo extraído, más la traza de qué pasó.

    `crudo` guarda lo que devolvió el modelo antes de validar. Sirve para
    diagnosticar cuando un campo no sale como se espera: permite ver si el
    modelo no lo extrajo, o lo extrajo mal y la validación lo descartó.
    """

    perfil: PerfilCliente
    campos_extraidos: list[str]
    campos_descartados: list[str]
    crudo: dict
    error: str | None = None

    @property
    def hubo_error(self) -> bool:
        return self.error is not None


# ---------------------------------------------------------------------------
# Validación — la red de seguridad contra alucinaciones
# ---------------------------------------------------------------------------
#
# El modelo puede devolver JSON con la forma correcta y valores absurdos:
# 200 años de experiencia, SDIP de 500, un millaje negativo. El esquema
# garantiza la FORMA, no el SENTIDO.
#
# Cada rango sale de la realidad del dominio, no de un número redondo.

RANGOS: dict[str, tuple[float, float]] = {
    # Licencia a los 16 y una vida manejando: 70 años es el techo plausible.
    "anios_experiencia": (0, 70),
    "anios_licencia_extranjera": (0, 70),
    # El MRB usa 00-45 para puntos, más 98 y 99 como códigos de crédito.
    "sdip_rating": (0, 99),
    "siniestros_ultimos_6_anios": (0, 20),
    "valor_total_siniestros_anual": (0, 1_000_000),
    "npc_cantidad": (0, 600),
    "npc_ultimos_12_meses": (0, 12),
    # 100 años de cobertura continua no existe.
    "cobertura_cantidad": (0, 1200),
    "lapso_cantidad": (0, 20_000),
    "meses_cobertura_continua": (0, 1200),
    "dias_lapso_actual": (0, 20_000),
    "valor_vehiculo_nuevo": (0, 5_000_000),
    # Un taxista extremo hace 100k millas al año. Más que eso es error.
    "millaje_anual": (0, 200_000),
    "edad_conductor": (15, 110),
    "num_vehiculos": (0, 50),
    "num_conductores": (0, 20),
    "conductores_excluidos": (0, 20),
}

_ENUMS = {
    "tipo_licencia": TipoLicencia,
    "tipo_titulo": TipoVehiculo,
}


# ---------------------------------------------------------------------------
# Anclaje al texto — la defensa contra números copiados de otro lado
# ---------------------------------------------------------------------------
#
# HALLAZGO (14 ago 2026, 15 escenarios de prueba): el modelo copia números
# de donde sea. Casos reales encontrados:
#
#   "38,000 miles a year"        -> edad_conductor = 38
#   "15 años de experiencia"     -> edad_conductor = 15
#   "MA license 20 years"        -> edad_conductor = 20
#   "12 años de experiencia"     -> anios_licencia_extranjera = 12
#
# El último es peligroso: otorgaría crédito por licencia extranjera a
# alguien que nunca tuvo una, y eso cambia la elegibilidad.
#
# CAUSA: el esquema le dice al modelo "este campo espera un número", y el
# modelo busca UN número en la frase. No verifica que el número sea de ese
# tema. Con los booleanos pasa igual: `false` es la respuesta segura, y por
# eso `tiene_violacion_mayor = False` apareció en 11 de 15 escenarios donde
# el DUI ni se mencionaba.
#
# SOLUCIÓN: un campo solo se acepta si la frase menciona su TEMA. Es una
# capa determinista sobre la salida del modelo, igual que la validación de
# rangos pero contra el texto original.
#
# Solo se anclan los campos que se inventaban. Los que el modelo acierta
# sin ayuda no se tocan: agregar fricción donde no hay problema solo haría
# perder datos buenos.

ANCLAS: dict[str, tuple[str, ...]] = {
    "edad_conductor": (
        "edad", "años de edad", "anos de edad", "year-old", "years old",
        "yr old", "age", "cumple", "tiene 8", "de edad",
    ),
    "anios_licencia_extranjera": (
        "extranjer", "foreign", "de otro pais", "de otro país", "abroad",
        "colombia", "mexico", "méxico", "brasil", "venezuela", "peru", "perú",
        "republica dominicana", "república dominicana", "haiti", "haití",
        "guatemala", "honduras", "salvador", "ecuador", "internacional",
    ),
    "tiene_traduccion_oficial": (
        "traduc", "translat", "certificad", "certified",
    ),
    "tiene_violacion_mayor": (
        "dui", "dwi", "violacion", "violación", "violation", "temerari",
        "reckless", "endanger", "fuga", "hit and run", "mayor", "major",
        "clean record", "récord limpio", "record limpio", "sin infracciones",
    ),
    # BUG REAL (escenario 6): sin ancla propia, "clean record" —que habla
    # de VIOLACIONES— también colaba un cero para CLAIMS, un tema
    # distinto. Se exige vocabulario propio de siniestros.
    "siniestros_ultimos_6_anios": (
        "claim", "siniestro", "accidente", "incidente",
    ),
    "usa_rideshare": (
        "uber", "lyft", "rideshare", "ride share", "tnc", "delivery",
        "domicilio", "aplicacion", "aplicación", "app", "doordash",
    ),
    # BUG REAL (escenario 6): "$"/"worth" genéricos colisionaban con el
    # precio del VEHÍCULO en la misma frase ("car worth $150,000" hacía
    # que valor_total_siniestros_anual también aceptara un $0 inventado).
    # Se exige vocabulario de claims explícito, no solo un símbolo de
    # dinero que puede pertenecer a cualquier cosa.
    "valor_total_siniestros_anual": (
        "claim", "siniestro", "accidente", "incidente",
    ),
    "npc_cantidad": (
        "npc", "non-pay", "non pay", "falta de pago", "cancelacion",
        "cancelación", "cancel",
    ),
    "meses_desde_ultimo_npc": (
        "npc", "non-pay", "non pay", "falta de pago", "cancelacion",
        "cancelación", "cancel",
    ),
    "npc_ultimos_12_meses": (
        "npc", "non-pay", "non pay", "falta de pago", "cancelacion",
        "cancelación", "cancel",
    ),
    "npc_ultimos_24_meses": (
        "npc", "non-pay", "non pay", "falta de pago", "cancelacion",
        "cancelación", "cancel",
    ),
    "tipo_titulo": (
        "salvage", "reconstru", "titulo", "título", "title", "clear", "limpio",
    ),
    "quiere_cobertura_total": (
        "cobertura total", "cobertura completa", "full coverage", "full cov",
        "comprehensive", "todo riesgo", "basica", "básica", "liability",
    ),
    "millaje_anual": (
        "milla", "mile", "millaje", "mileage", "odometro", "odómetro",
        "km", "recorre",
    ),
    "marca_vehiculo": (
        "maneja", "drives", "carro", "car", "vehic", "auto", "conduce",
        "tiene un", "has a",
    ),
    "modelo_vehiculo": (
        "maneja", "drives", "carro", "car", "vehic", "auto", "conduce",
        "tiene un", "has a", "model",
    ),
    "valor_vehiculo_nuevo": (
        "$", "dolar", "dólar", "dollar", "usd", "worth", "vale", "cuesta",
        "precio", "value",
    ),
    # "hace" se sacó a propósito: es tan genérico en español que
    # activaba el ancla en CUALQUIER frase con tiempo, sin relación con
    # lapsos. Caso real: "NPC hace 18 meses" dejó pasar lapso=18 meses
    # cuando la frase no hablaba de lapso en absoluto.
    "lapso_cantidad": (
        "lapso", "lapse", "sin seguro", "sin cobertura", "gap", "without",
        "expir", "vencio", "venció", "corte",
    ),
    "cobertura_cantidad": (
        "cobertura", "coverage", "seguro", "insurance", "asegurad", "poliza",
        "póliza", "policy", "continua", "continuous", "cov",
    ),
    "dias_lapso_actual": (
        "lapso", "lapse", "sin seguro", "sin cobertura", "gap", "without",
        "expir", "vencio", "venció", "corte",
    ),
    "meses_cobertura_continua": (
        "cobertura", "coverage", "seguro", "insurance", "asegurad", "poliza",
        "póliza", "policy", "continua", "continuous",
    ),
}


def _tiene_ancla(campo: str, texto: str) -> bool:
    """¿La frase menciona el tema de este campo?

    Si el campo no está en ANCLAS, se acepta sin comprobar: son los que el
    modelo extrae bien por su cuenta.

    BUG REAL (14 ago 2026): un ancla de una sola palabra corta puede ser
    subcadena de otra palabra sin relación. "age" (de edad_conductor) es
    subcadena de "coverage", "average", "damage", "garage" — cualquier
    frase con esas palabras activaba falsamente el ancla de edad.
    Resultado: "had coverage for 3 years" dejó pasar edad_conductor=25,
    un número que el modelo inventó de la nada.

    Fix: anclas de una sola palabra usan límites de palabra completa
    (\b...\b). Anclas de varias palabras ("year-old", "de edad") se
    buscan como subcadena porque ahí no hay ambigüedad — nadie escribe
    "year-old" dentro de otra palabra.
    """
    if campo not in ANCLAS:
        return True
    bajo = texto.lower()
    for ancla in ANCLAS[campo]:
        if not ancla.isalnum():
            # Símbolos como "$": no tienen límite de palabra que valga,
            # se buscan como subcadena directa.
            if ancla in bajo:
                return True
        elif " " in ancla or "-" in ancla:
            if ancla in bajo:
                return True
        # Límite SOLO al inicio de la palabra, no al final. Con límite en
        # los dos lados, "mile" dejaba de encontrar "miles" o "mileage"
        # porque la "s" que sigue rompe el límite de cierre. Exigir solo
        # que la palabra EMPIECE ahí resuelve ambos casos: "age" ya no
        # coincide en medio de "coverage" (no hay inicio de palabra ahí),
        # y "mile" sigue encontrando "miles".
        elif re.search(rf"\b{re.escape(ancla)}", bajo):
            return True
    return False


_TIPOS_NUMERICOS = frozenset(
    campo
    for campo, spec in ESQUEMA["properties"].items()
    if "integer" in spec.get("type", []) or "number" in spec.get("type", [])
)


def _tiene_digito(texto: str) -> bool:
    return any(c.isdigit() for c in texto)


def _validar(datos: dict, texto: str = "") -> tuple[dict, list[str], list[str]]:
    """Descarta lo que no tiene sentido. Devuelve (limpio, aceptados, descartados).

    Descartar es preferible a corregir: si el modelo dijo 200 años de
    experiencia, no sabemos si quiso decir 20 o 2. Ponerlo en None hace que
    el motor lo pregunte, que es la respuesta honesta.
    """
    limpio: dict = {}
    aceptados: list[str] = []
    descartados: list[str] = []

    for campo, valor in datos.items():
        if valor is None:
            continue
        if campo not in ESQUEMA["properties"]:
            descartados.append(f"{campo} (campo inexistente)")
            continue

        # La frase tiene que mencionar el tema. Sin esto, el modelo copia
        # cualquier número cercano: "38,000 miles" se volvía edad 38.
        if texto and not _tiene_ancla(campo, texto):
            descartados.append(f"{campo}={valor!r} (la frase no menciona el tema)")
            continue

        # BUG REAL (escenario 22): "un par de incidentes" -> el modelo
        # devolvió 2, pese a que el prompt dice explícitamente "un par NO
        # es 2". El modelo no siempre obedece instrucciones de texto.
        #
        # No se puede exigir dígito para TODO número: "sin claims" debe
        # dar 0 sin tener ningún dígito en la frase, y eso es legítimo.
        # La regla se afina: un número DISTINTO DE CERO sin ningún dígito
        # en toda la frase es sospechoso — probablemente viene de un
        # cuantificador vago ("un par", "varios", "algunos"). El cero vía
        # negación queda protegido.
        if (
            texto
            and campo in _TIPOS_NUMERICOS
            and campo not in ("edad_conductor",)  # ya cubierto por ancla
            and valor not in (0, 0.0)
            and not _tiene_digito(texto)
        ):
            descartados.append(
                f"{campo}={valor!r} (no hay ningún número en la frase; "
                f"probablemente un cuantificador vago como 'un par')"
            )
            continue

        if campo in _ENUMS:
            try:
                limpio[campo] = _ENUMS[campo](valor)
                aceptados.append(campo)
            except ValueError:
                descartados.append(f"{campo}={valor!r} (valor no reconocido)")
            continue

        if campo in RANGOS:
            minimo, maximo = RANGOS[campo]
            try:
                num = float(valor)
            except (TypeError, ValueError):
                descartados.append(f"{campo}={valor!r} (no es número)")
                continue
            if not (minimo <= num <= maximo):
                descartados.append(
                    f"{campo}={valor} (fuera de rango {minimo:g}-{maximo:g})"
                )
                continue
            limpio[campo] = num if campo.startswith("anios") else int(num)
            aceptados.append(campo)
            continue

        limpio[campo] = valor
        aceptados.append(campo)

    return limpio, aceptados, descartados


# ---------------------------------------------------------------------------
# Llamada a Ollama
# ---------------------------------------------------------------------------


def _pedir_a_ollama(
    texto: str, modelo: str, esquema: dict, instrucciones: str
) -> dict:
    # Bandit (B310) advierte que urlopen podría abrir file:// o esquemas
    # raros si la URL viniera de fuera. Acá no puede: URL_OLLAMA es una
    # constante del módulo. La comprobación explícita convierte esa garantía
    # en algo que el código afirma, no algo que hay que deducir leyendo.
    if not URL_OLLAMA.startswith(("http://", "https://")):
        msg = f"URL de Ollama inválida: {URL_OLLAMA}"
        raise ValueError(msg)

    cuerpo = json.dumps(
        {
            "model": modelo,
            "messages": [
                {"role": "system", "content": instrucciones},
                {"role": "user", "content": texto},
            ],
            "format": esquema,
            "stream": False,
            # Qwen3 genera un bloque largo de razonamiento antes de
            # responder. Para EXTRAER CAMPOS de una frase eso es puro
            # desperdicio: no hay nada que razonar, solo identificar datos.
            #
            # En la prueba real ese razonamiento hacía que una frase de una
            # línea tardara más de 45 segundos. Desactivarlo es la
            # diferencia entre usable y no usable.
            "think": False,
            # Temperatura 0: extraer datos no es una tarea creativa. La misma
            # frase debe producir siempre el mismo resultado.
            "options": {"temperature": 0},
        }
    ).encode()

    peticion = urllib.request.Request(
        URL_OLLAMA,
        data=cuerpo,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(peticion, timeout=TIMEOUT_SEGUNDOS) as r:
        respuesta = json.loads(r.read())

    contenido = respuesta.get("message", {}).get("content", "")
    # Algunos modelos envuelven el JSON en ```json ... ``` pese al esquema.
    contenido = re.sub(r"^```(?:json)?|```$", "", contenido.strip()).strip()
    return json.loads(contenido)


def precalentar(modelo: str = MODELO_POR_DEFECTO) -> bool:
    """Carga el modelo en memoria antes del primer mensaje real.

    POR QUÉ: Ollama descarga el modelo de la VRAM tras unos minutos sin uso.
    La siguiente llamada tiene que volver a cargar 5 GB, y eso solo puede
    hacer que el primer mensaje del usuario supere el timeout — que fue
    exactamente lo que pasó en la prueba real.

    Precalentar mueve esa espera al arranque, donde se puede anunciar, en
    vez de dejarla caer sobre el primer mensaje como si fuera un fallo.
    """
    try:
        _pedir_a_ollama(
            "test",
            modelo,
            _esquema_de(CAMPOS_HISTORIAL),
            _instrucciones_de(CAMPOS_HISTORIAL),
        )
    except (TimeoutError, urllib.error.URLError, OSError, json.JSONDecodeError):
        return False
    return True


# Números escritos con palabras. El modelo los interpreta de forma
# inconsistente ("quince años" a veces sale como 15, a veces como null),
# así que se convierten antes de que los vea: la frase llega con el dígito.
#
# Es transformación determinista — el mismo criterio de las unidades.
_PALABRAS_NUM: dict[str, str] = {
    "cero": "0", "uno": "1", "una": "1", "dos": "2", "tres": "3",
    "cuatro": "4", "cinco": "5", "seis": "6", "siete": "7", "ocho": "8",
    "nueve": "9", "diez": "10", "doce": "12", "trece": "13",
    "catorce": "14", "quince": "15", "dieciseis": "16", "dieciséis": "16",
    "diecisiete": "17", "dieciocho": "18", "diecinueve": "19",
    "veinte": "20", "veintiuno": "21", "veinticinco": "25",
    "treinta": "30", "cuarenta": "40", "cincuenta": "50", "sesenta": "60",
    "setenta": "70", "ochenta": "80", "noventa": "90", "cien": "100",
    "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
    "eleven": "11", "twelve": "12", "thirteen": "13", "fourteen": "14",
    "fifteen": "15", "sixteen": "16", "seventeen": "17", "eighteen": "18",
    "nineteen": "19", "twenty": "20", "thirty": "30", "forty": "40",
    "fifty": "50", "sixty": "60", "seventy": "70", "eighty": "80",
    "ninety": "90",
}


def _digitalizar(texto: str) -> str:
    """Reemplaza números escritos con palabras por sus dígitos.

    Solo palabras completas, para que "seiscientos" no se rompa.

    "once" queda FUERA del mapa a propósito: en español es 11, pero en
    inglés significa "una vez". Convertirlo rompería frases como "he was
    cancelled once", que pasaría a leerse como el número 11. Perder el 11
    en español es mucho menos grave que corromper una frase en inglés.
    """

    def cambio(m: re.Match[str]) -> str:
        return _PALABRAS_NUM.get(m.group(0).lower(), m.group(0))

    patron = r"\b(" + "|".join(sorted(_PALABRAS_NUM, key=len, reverse=True)) + r")\b"
    return re.sub(patron, cambio, texto, flags=re.IGNORECASE)


_A_DIAS = {"dias": 1, "meses": 30, "anios": 365}
_A_MESES = {"dias": 1 / 30, "meses": 1, "anios": 12}


# Las seis claves "de trabajo" que nunca deben llegar al perfil final.
# Existen solo para que el modelo reporte cantidad+unidad; una vez
# convertidas (o descartadas por venir incompletas) desaparecen siempre.
_CLAVES_DERIVADAS = frozenset({
    "cobertura_cantidad", "cobertura_unidad",
    "lapso_cantidad", "lapso_unidad",
    "npc_cantidad", "npc_unidad",
})


def _convertir_unidades(
    limpio: dict, aceptados: list[str]
) -> tuple[dict, list[str]]:
    """Convierte cantidad+unidad a los campos que usa el motor.

    La multiplicación la hace Python, no el modelo. Si falta la unidad se
    asume la más común para ese campo: meses para cobertura, días para
    lapso — que es como la gente los dice cuando no la especifica.

    BUG REAL (14 ago 2026): si el modelo mandaba solo la UNIDAD sin la
    CANTIDAD (o viceversa), la clave derivada se borraba de `limpio` pero
    sobrevivía en `aceptados` — el filtro solo corría dentro del `if
    cantidad is not None`. `PerfilCliente` no tiene esos atributos, y
    `escenarios.py` reventaba con AttributeError al leerlos.
    """
    if limpio.get("cobertura_cantidad") is not None:
        unidad = limpio.pop("cobertura_unidad", None) or "meses"
        cantidad = limpio.pop("cobertura_cantidad")
        limpio["meses_cobertura_continua"] = round(
            cantidad * _A_MESES.get(unidad, 1)
        )
        aceptados = [
            a for a in aceptados if not a.startswith("cobertura_")
        ] + ["meses_cobertura_continua"]

    if limpio.get("lapso_cantidad") is not None:
        unidad = limpio.pop("lapso_unidad", None) or "dias"
        cantidad = limpio.pop("lapso_cantidad")
        limpio["dias_lapso_actual"] = round(cantidad * _A_DIAS.get(unidad, 1))
        aceptados = [
            a for a in aceptados if not a.startswith("lapso_")
        ] + ["dias_lapso_actual"]

    if limpio.get("npc_cantidad") is not None:
        # BUG REAL (14 ago 2026, escenario 12): "cancelación hace 18
        # meses" — el modelo devolvió AMBOS npc_cantidad=18 (correcto) Y
        # npc_ultimos_12_meses=1 (FALSO: 18 meses está fuera de la
        # ventana de 12). Dos caminos para el mismo dato, y el modelo se
        # contradijo a sí mismo.
        #
        # Cuando llega la cantidad, los campos directos de ese MISMO
        # resultado se descartan sin condición. La aritmética temporal la
        # hace Python vía npc_12_deducido/npc_24_deducido, nunca el
        # modelo — es el mismo principio que ya se aplicó a las unidades.
        unidad = limpio.pop("npc_unidad", None) or "meses"
        cantidad = limpio.pop("npc_cantidad")
        limpio["meses_desde_ultimo_npc"] = round(
            cantidad * _A_MESES.get(unidad, 1)
        )
        limpio.pop("npc_ultimos_12_meses", None)
        limpio.pop("npc_ultimos_24_meses", None)
        aceptados = [
            a for a in aceptados
            if a not in (
                "npc_cantidad", "npc_unidad",
                "npc_ultimos_12_meses", "npc_ultimos_24_meses",
            )
        ] + ["meses_desde_ultimo_npc"]

    # Se limpian SIEMPRE, no solo en la rama donde la conversión se
    # completó. Es la corrección del bug: antes esto solo pasaba dentro de
    # cada `if ... is not None`.
    for clave in ("cobertura_unidad", "lapso_unidad", "npc_unidad"):
        limpio.pop(clave, None)
    aceptados = [a for a in aceptados if a not in _CLAVES_DERIVADAS]
    return limpio, aceptados


def extraer(
    texto: str,
    modelo: str = MODELO_POR_DEFECTO,
    id_caso: str = "EXTRAIDO",
) -> ResultadoExtraccion:
    """Extrae un PerfilCliente de una frase en lenguaje natural.

    Nunca lanza excepción: si Ollama no responde, devuelve un perfil vacío
    con el error anotado. Un extractor que revienta deja al usuario sin nada;
    uno que devuelve vacío deja que el motor pida los datos a mano.
    """
    # Se comprueba ANTES de llamar al modelo. Un modelo al que no se le
    # pregunta no puede inventar.
    suficiente, motivo = _tiene_sustancia(texto)
    if not suficiente:
        return ResultadoExtraccion(
            perfil=PerfilCliente(id_caso=id_caso),
            campos_extraidos=[],
            campos_descartados=[],
            crudo={},
            error=motivo,
        )

    def _fallo(mensaje: str) -> ResultadoExtraccion:
        return ResultadoExtraccion(
            perfil=PerfilCliente(id_caso=id_caso),
            campos_extraidos=[],
            campos_descartados=[],
            crudo={},
            error=mensaje,
        )

    # DOS PASADAS. Cada una con ~10 campos, que es el rango donde el modelo
    # acierta. Una sola llamada con los 23 hace que llene unos pocos al azar.
    crudo: dict = {}
    # Los números en palabras se convierten ANTES: "quince años" llega al
    # modelo como "15 años", que es lo que sí sabe leer.
    texto_modelo = _digitalizar(texto)
    try:
        for campos in (CAMPOS_HISTORIAL, CAMPOS_PAGO, CAMPOS_VEHICULO):
            parcial = _pedir_a_ollama(
                texto_modelo,
                modelo,
                _esquema_de(campos),
                _instrucciones_de(campos),
            )
            crudo.update({k: v for k, v in parcial.items() if v is not None})
    except TimeoutError:
        # BUG REAL (12 ago 2026): TimeoutError NO es subclase de URLError.
        # Con el modelo tardando más del límite, la excepción escapaba y
        # MATABA la sesión entera, llevándose los datos de todos los turnos
        # anteriores. En una llamada real eso significa perder el caso.
        return _fallo(
            f"El modelo tardó más de {TIMEOUT_SEGUNDOS}s. "
            f"Prueba con un modelo más pequeño: --modelo=qwen3:1.7b"
        )
    except urllib.error.URLError as exc:
        return _fallo(f"No se pudo contactar Ollama en {URL_OLLAMA}: {exc}")
    except (json.JSONDecodeError, KeyError) as exc:
        return _fallo(f"El modelo no devolvió JSON válido: {exc}")
    except OSError as exc:
        # Red a medio camino: conexión cortada, DNS, socket cerrado.
        # Cualquier fallo de E/S degrada a "no extraje nada", nunca a crash.
        return _fallo(f"Error de conexión con Ollama: {exc}")

    limpio, aceptados, descartados = _validar(crudo, texto_modelo)
    limpio, aceptados = _convertir_unidades(limpio, aceptados)
    return ResultadoExtraccion(
        perfil=PerfilCliente(id_caso=id_caso, **limpio),
        campos_extraidos=sorted(aceptados),
        campos_descartados=descartados,
        crudo=crudo,
    )


# ---------------------------------------------------------------------------
# Uso directo: python3 extractor.py "frase"
# ---------------------------------------------------------------------------


def main() -> int:
    import sys

    from idioma import elegir_idioma
    from motor import evaluar
    from traducciones import RESUMEN, _t, redactar, resumen

    if len(sys.argv) < 2:
        print('Uso / Usage: python3 extractor.py "customer description"')
        print("\nEjemplo / Example:")
        print(
            '  python3 extractor.py "Cliente con 8 años de experiencia MA, '
            '2 carros, no hacen uber, 1 claim de 5420"'
        )
        print("\nOpciones / Options:")
        print("  --en --es          idioma de la respuesta / output language")
        print("  --detalle          desglose por carrier / per-carrier breakdown")
        print("  --modelo=NOMBRE    modelo de Ollama / Ollama model")
        return 1

    # Los flags (--en, --detalle, --modelo=) se excluyen del texto: si
    # entraran, el modelo intentaría extraer datos de ellos.
    texto = " ".join(a for a in sys.argv[1:] if not a.startswith("--"))
    modelo = MODELO_POR_DEFECTO
    for a in sys.argv[1:]:
        if a.startswith("--modelo="):
            modelo = a.split("=", 1)[1]

    idioma = elegir_idioma(sys.argv)
    es = idioma == "es"

    etiqueta = "Frase" if es else "Input"
    print(f'\n  {etiqueta}:  "{texto}"')
    print(f"  {'Modelo' if es else 'Model'}: {modelo}\n")

    res = extraer(texto, modelo)
    if res.hubo_error:
        print(f"  {res.error}")
        if "Ollama" in (res.error or ""):
            print("\n  ¿Está corriendo?   ollama serve")
        return 1

    encabezado = (
        f"  Extrajo {len(res.campos_extraidos)} campos:"
        if es
        else f"  Extracted {len(res.campos_extraidos)} fields:"
    )
    print(encabezado)
    for campo in res.campos_extraidos:
        valor = getattr(res.perfil, campo)
        valor = valor.value if hasattr(valor, "value") else valor
        print(f"    · {campo} = {valor}")

    if res.campos_descartados:
        print(
            "\n  Descartados por validación:"
            if es
            else "\n  Discarded by validation:"
        )
        for d in res.campos_descartados:
            print(f"    · {d}")

    faltan = res.perfil.campos_faltantes()
    print(
        f"\n  Sin identificar: {len(faltan)} campos"
        if es
        else f"\n  Not identified: {len(faltan)} fields"
    )

    evaluacion = evaluar(res.perfil)
    print("\n" + "═" * 70)
    if "--detalle" in sys.argv:
        print(redactar(evaluacion, idioma))
    else:
        print(resumen(evaluacion, idioma))
        print("\n  " + _t(RESUMEN, "detalle", idioma))
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
