"""
reglas_carriers.py — Tabla de decisión de los 8 carriers.

FASE 1, PASO 3.

Este módulo es DATOS, no lógica. Define QUÉ exige cada carrier; `motor.py`
decide CÓMO evaluarlo. La separación importa por tres razones:

  1. Cuando el SME de carriers responda las preguntas abiertas, se cambia un valor acá

     y no se toca una sola línea del motor.
  2. La tabla se puede imprimir, exportar o revisar sin ejecutar nada — un
     CSR puede auditarla contra el documento sin saber Python.
  3. Agregar un carrier nuevo (National General lo fue hace poco) es agregar
     una entrada, no escribir código.

TRES NIVELES DE CONFIANZA POR REGLA
-----------------------------------
El documento de binding es la fuente autoritativa, pero no está completo ni
perfectamente al día. Caso probado: dice "National General SDIP: Any at this
time" y hay evidencia de que sí hay tope (póliza emitida con 9, mensaje del
sistema por exceso de puntos).

Por eso cada regla lleva su procedencia. Un motor que trata igual una regla
documentada y una contradicha por la práctica miente con confianza.

EL MOTOR NO DEVUELVE TEXTO
--------------------------
Todos los motivos son códigos de `MotivoDescarte`. La traducción a español o
inglés vive en una tabla aparte (paso 1.5). Así agregar un idioma es agregar
una columna, y los códigos se pueden contar para estadísticas.
"""

from dataclasses import dataclass, field
from enum import Enum

from perfil_cliente import TipoLicencia

# ---------------------------------------------------------------------------
# Códigos
# ---------------------------------------------------------------------------


class Confianza(str, Enum):
    """De dónde sale la regla y cuánto se le puede creer."""

    DOCUMENTADA = "documentada"      # está escrita en el binding guide
    VERIFICADA = "verificada"        # documentada Y confirmada en la práctica
    CONTRADICHA = "contradicha"      # el documento dice A, la práctica dice B
    NO_DOCUMENTADA = "no_documentada"  # se conoce por experiencia, no está escrita
    PENDIENTE = "pendiente"          # esperando respuesta de el SME de carriers


class TipoMercado(str, Enum):
    VOLUNTARIO = "voluntario"
    ULTIMO_RECURSO = "ultimo_recurso"


class MotivoDescarte(str, Enum):
    """Códigos, nunca frases. Ver docstring del módulo."""

    LICENCIA_NO_PERMITIDA = "licencia_no_permitida"
    EXPERIENCIA_INSUFICIENTE = "experiencia_insuficiente"
    SDIP_EXCEDIDO = "sdip_excedido"
    VIOLACION_MAYOR = "violacion_mayor"
    DEMASIADOS_SINIESTROS = "demasiados_siniestros"
    SIN_COBERTURA_PREVIA = "sin_cobertura_previa"
    COBERTURA_INSUFICIENTE = "cobertura_previa_insuficiente"
    LAPSO_EXCEDIDO = "lapso_excedido"
    TNC_NO_PERMITIDO = "tnc_no_permitido"
    MILLAJE_TNC_EXCEDIDO = "millaje_tnc_excedido"
    EDAD_EXCEDIDA = "edad_excedida"
    VEHICULO_DEMASIADO_CARO = "vehiculo_demasiado_caro"
    MARCA_INELEGIBLE = "marca_inelegible"
    MODELO_INELEGIBLE = "modelo_inelegible"
    # Salvage: no es street legal, no se asegura en ninguna parte
    VEHICULO_SALVAGE = "vehiculo_salvage"
    EXCLUSIONES_EXCEDIDAS = "exclusiones_excedidas"


class Condicion(str, Enum):
    """Lo que convierte un NO_ELEGIBLE en ELEGIBLE_CON_CONDICIONES.

    Casi ninguna regla del documento es sí/no. El patrón dominante es
    "not allowed, exceptions may be made with 100% down". Sin estos
    códigos el motor diría que no a negocio perfectamente colocable.
    """

    # PIF exigido por historial de NPC
    REQUIERE_PAGO_TOTAL = "requiere_pago_total"
    # Paga todo pero no recibe el descuento por pago anticipado
    SIN_DESCUENTO_PIF = "sin_descuento_pif"
    # Progressive y Bristol West: el NPC anula los installments
    SOLO_PIF_SIN_INSTALLMENTS = "solo_pif_sin_installments"
    # Vehículo reconstruido: confirmar con el carrier antes de ofrecer
    LLAMAR_AL_CARRIER = "llamar_al_carrier"
    # Salvage: se coloca la póliza, pero sin cobertura total
    SIN_COBERTURA_TOTAL = "sin_cobertura_total"
    # Reconstruido: liability sí, cobertura total requiere underwriting
    REQUIERE_REVISION_UNDERWRITING = "requiere_revision_underwriting"
    REQUIERE_TRADUCCION_OFICIAL = "requiere_traduccion_oficial"
    REQUIERE_ENDOSO_TNC = "requiere_endoso_tnc"
    # ELIMINADA (10 ago 2026): PUEDE_PEDIR_DOCS_PRE_BINDING.
    #
    # Progressive a veces pide comprobante de seguro, de dirección o foto
    # del vehículo antes de emitir. Pero NADIE sabe qué lo dispara — el SME de carriers
    # tampoco. Y pasa en otros carriers: hubo un caso con Travelers.
    #
    # Una advertencia que aparece en todas las cotizaciones y que nadie
    # puede accionar no es información, es ruido. Se elimina hasta que se
    # sepa qué la activa.

    # VERIFICACIONES — el carrier SÍ sirve, solo falta confirmar un dato.
    #
    # Antes, un campo sin responder mandaba el carrier entero a
    # INDETERMINADO. Eso es peor de lo necesario: si el único dato que falta
    # es la edad, el CSR ya sabe que National General sirve y solo tiene que
    # mirar que no pase de 80. Bloquear el carrier lo obliga a volver a
    # empezar; avisarlo le dice exactamente qué comprobar.
    #
    # Se usan SOLO para restricciones puntuales de un carrier, nunca para
    # reglas que definen elegibilidad (licencia, experiencia, SDIP).
    VERIFICAR_EDAD_MAXIMA = "verificar_edad_maxima"
    VERIFICAR_MODELO_VEHICULO = "verificar_modelo_vehiculo"
    VERIFICAR_VALOR_VEHICULO = "verificar_valor_vehiculo"


class Bandera(str, Enum):
    """Señales para revisión humana. El motor NO decide sobre estas."""

    POSIBLE_FRAUDE_RATIO_VEHICULOS = "posible_fraude_ratio_vehiculos"
    SINIESTRO_ALTO_VALOR = "siniestro_alto_valor"
    CLAIMS_SOBRE_MONTO_ANUAL = "claims_sobre_monto_anual"
    MILLAJE_ALTO = "millaje_alto"
    REGLA_NO_DOCUMENTADA = "regla_no_documentada"
    CARRIER_EN_APRENDIZAJE = "carrier_en_aprendizaje"


# ---------------------------------------------------------------------------
# Constantes pendientes de confirmar — cambiar acá y listo
# ---------------------------------------------------------------------------

# ✅ CONFIRMADO por el SME de carriers (10 ago 2026) — el 4 SÍ entra.
#
# Estuvo a punto de cambiarse a 3 "por corrección" desde la memoria de la
# práctica. La lectura literal del documento era la correcta: "up to 4"
# incluye el 4. Un off-by-one acá manda al mercado residual negocio
# perfectamente colocable, y es un error silencioso.
#
# ADVERTENCIA de el SME de carriers que NO se codifica como umbral: "4 is sometimes
# considered a major accident, so generally we have to also look at the SDIP
# to see what the points were for". Cuatro puntos pueden ser un accidente
# con culpa de más de $5.000 (un incidente grave) o dos violaciones menores.
# Mismo número, riesgos distintos. Por eso el motor evalúa además el TIPO
# de incidente — ver VIOLACION_MAYOR_BLOQUEA abajo.
SDIP_MAXIMO_VOLUNTARIO = 4

# PENDIENTE_CONFIRMAR #2 — National General.
# El documento dice "SDIP: Any at this time". La práctica lo contradice:
# póliza emitida con 9, el supervisor de underwriting menciona 14 como límite, y el sistema arroja
# mensaje por exceso de SDIP. None = sin tope conocido, pero se levanta
# bandera para que nadie asuma que no lo hay.
NATGEN_SDIP_MAXIMO = None

# ✅ CONFIRMADO (10 ago 2026) — un DUI descalifica de voluntarias sin
# importar los puntos que arroje.
#
# Esto NO era redundante con el umbral de 4. El caso borde: "Clean in 3"
# reduce cada incidente en 1 punto si hay ≤3 incidentes en 5 años y el más
# reciente es de hace 3+ años. Un DUI de hace tres años baja de 5 a 4
# puntos y pasaría un chequeo ingenuo de `sdip <= 4`.
#
# Por eso el documento escribe las dos reglas por separado.
VIOLACION_MAYOR_BLOQUEA_AUNQUE_PUNTOS_ALCANCEN = True

# ✅ RESUELTO (10 ago 2026) — SALVAGE NO SE ASEGURA EN NINGUNA PARTE.
#
# El silencio del documento no significaba "permitido". el SME de carriers:
#   "salvage title vehicles are generally not something you can insure
#    anywhere, unless they now hold a reconstructed title... salvage title
#    vehicles are not street legal and can not be driven on public roads"
#
# La razón de fondo NO es de seguros: un salvage no puede circular
# legalmente. Por eso el descarte es total y no una condición de cobertura.

#
# El modelo anterior lo trataba como ELEGIBLE_CON_CONDICIONES (se coloca
# sin cobertura total). Estaba mal desde la raíz. Se corrigió al preguntar
# POR QUÉ existía la regla, no solo qué decía.
#
# Título RECONSTRUIDO es otra cosa: el vehículo ya es street legal.
#   - Cobertura básica (liability): OK
#   - Cobertura total: requiere revisión de underwriting, puede negarse
SALVAGE_ES_ASEGURABLE = False

# Reglas generales, iguales para todas las compañías
NPC_MESES_VENTANA = 24
# ✅ CONFIRMADO (10 ago 2026) — máximo 2 claims en 6 años.
#
# El documento dice "generally no more than 3 incidents in the past 3
# years". La práctica es más estricta en cantidad y más amplia en ventana:
# con 3 claims el riesgo ya se rechaza en voluntarias, aunque todos sean
# de bajo monto. Máximo real: 2 en los últimos 6 años.
#
# La ventana coincide con el reloj del SDIP, que también es de 6 años.
SINIESTROS_MAXIMOS = 2
VENTANA_SINIESTROS_ANIOS = 6

# Monto: $15.000 USD es el máximo POR AÑO. Repartido a lo largo del año no
# genera problema. el supervisor de underwriting advirtió que el monto es solo UNA PARTE de la
# evaluación — hay factores adicionales que revisa el underwriter. Por eso
# esto levanta bandera de revisión, no descarta automáticamente.
VALOR_MAXIMO_CLAIMS_ANUAL = 15_000
MILLAJE_MAXIMO_TNC = 25_000
MESES_COBERTURA_MINIMOS = 12
DIAS_LAPSO_MAXIMOS = 30


# ---------------------------------------------------------------------------
# Estructura de un carrier
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CriteriosCarrier:
    """Criterios de un carrier. `None` significa "no aplica o no documentado".

    La diferencia entre None y un valor es deliberada y la usa el motor:
    None en un criterio que el cliente activa produce INDETERMINADO, no
    ELEGIBLE. Es la traducción a código de "cuando el documento calla,
    se pregunta".
    """

    nombre: str
    tipo_mercado: TipoMercado

    # Licencia y experiencia
    licencias_permitidas: frozenset[TipoLicencia]
    anios_experiencia_minimos: int | None
    acepta_credito_licencia_extranjera: bool | None  # None = desconocido

    # Historial de manejo
    sdip_maximo: int | None  # None = sin tope documentado

    # Máximo de claims. None = sin tope.
    #
    # CORRECCIÓN (10 ago 2026): esto era una constante global y estaba MAL.
    # Es criterio de suscripción VOLUNTARIA. Con 3 claims el cliente no entra
    # a las voluntarias — pero eso lo manda A los mercados residuales, no lo
    # deja sin seguro. MAIP es el mercado residual del estado y existe
    # precisamente para quien no califica en el voluntario.
    #
    # Tercera vez que aparece el mismo patrón de error: una regla redactada
    # dentro de la sección de los carriers voluntarios se aplicó a los ocho.
    # Los otros dos casos fueron el millaje TNC y el salvage.
    siniestros_maximos: int | None

    # Historial de seguro
    exige_cobertura_previa: bool

    # Vehículo
    valor_vehiculo_maximo: int | None
    marcas_inelegibles: frozenset[str]
    # Separado de las marcas porque la exclusión puede ser POR MODELO:
    # MAPFRE acepta Tesla en general y rechaza solo el Cybertruck. Tratarlo
    # como marca habría bloqueado todos los Tesla.
    modelos_inelegibles: frozenset[str]
    cobertura_total_en_salvage: bool | None      # None = no documentado
    cobertura_total_en_reconstruido: bool | None  # None = hay que llamar

    # Uso y conductores
    permite_tnc: bool
    # Tope de millaje anual para el endoso TNC. None = sin tope.
    # Mismo caso que los claims: es criterio voluntario. Un conductor de
    # rideshare a tiempo completo hace 30-40 mil millas al año y consigue
    # seguro — en los mercados residuales.
    millaje_maximo_tnc: int | None
    edad_maxima: int | None
    max_conductores_excluidos: int | None  # None = sin límite, sujeto a ratio

    # Pago
    npc_solo_afecta_installments: bool = False

    # Trazabilidad
    procedencia: dict[str, Confianza] = field(default_factory=dict)
    condiciones_siempre: frozenset[Condicion] = frozenset()
    banderas_siempre: frozenset[Bandera] = frozenset()


# ---------------------------------------------------------------------------
# LOS 8 CARRIERS
# ---------------------------------------------------------------------------
#
# Los cuatro primeros comparten criterios casi idénticos. Se escriben
# completos igual, sin herencia ni valores por defecto compartidos, porque
# una tabla que se lee de corrido se puede auditar contra el documento línea
# por línea. Ahorrar repetición acá costaría legibilidad donde más importa.

# ---------------------------------------------------------------------------
# Carriers de ejemplo (ficticios) — misma estructura que el sistema real,
# valores inventados solo para fines de demostración.
# ---------------------------------------------------------------------------

MERIDIAN_AUTO = CriteriosCarrier(
    nombre="Meridian Auto",
    tipo_mercado=TipoMercado.VOLUNTARIO,
    licencias_permitidas=frozenset({TipoLicencia.MA, TipoLicencia.OUT_OF_STATE}),
    anios_experiencia_minimos=3,
    acepta_credito_licencia_extranjera=False,
    sdip_maximo=5,
    siniestros_maximos=2,
    exige_cobertura_previa=True,
    valor_vehiculo_maximo=120_000,
    marcas_inelegibles=frozenset({"ferrari", "lamborghini"}),
    modelos_inelegibles=frozenset(),
    cobertura_total_en_salvage=False,
    cobertura_total_en_reconstruido=None,
    permite_tnc=True,
    millaje_maximo_tnc=20_000,
    edad_maxima=75,
    max_conductores_excluidos=1,
    procedencia={"sdip_maximo": Confianza.DOCUMENTADA},
    condiciones_siempre=frozenset(),
    banderas_siempre=frozenset(),
)

COASTAL_MUTUAL = CriteriosCarrier(
    nombre="Coastal Mutual",
    tipo_mercado=TipoMercado.VOLUNTARIO,
    licencias_permitidas=frozenset({TipoLicencia.MA, TipoLicencia.OUT_OF_STATE, TipoLicencia.FOREIGN}),
    anios_experiencia_minimos=2,
    acepta_credito_licencia_extranjera=True,
    sdip_maximo=None,
    siniestros_maximos=2,
    exige_cobertura_previa=False,
    valor_vehiculo_maximo=None,
    marcas_inelegibles=frozenset(),
    modelos_inelegibles=frozenset(),
    cobertura_total_en_salvage=False,
    cobertura_total_en_reconstruido=True,
    permite_tnc=True,
    millaje_maximo_tnc=None,
    edad_maxima=None,
    max_conductores_excluidos=None,
    procedencia={"acepta_credito_licencia_extranjera": Confianza.VERIFICADA},
    condiciones_siempre=frozenset({Condicion.REQUIERE_TRADUCCION_OFICIAL}),
    banderas_siempre=frozenset(),
)


UNION_ASSURANCE = CriteriosCarrier(
    nombre="Union Assurance",
    tipo_mercado=TipoMercado.ULTIMO_RECURSO,
    licencias_permitidas=frozenset({TipoLicencia.MA, TipoLicencia.OUT_OF_STATE, TipoLicencia.FOREIGN}),
    anios_experiencia_minimos=None,
    acepta_credito_licencia_extranjera=None,
    sdip_maximo=None,
    siniestros_maximos=None,
    exige_cobertura_previa=False,
    valor_vehiculo_maximo=None,
    marcas_inelegibles=frozenset(),
    modelos_inelegibles=frozenset(),
    cobertura_total_en_salvage=False,
    cobertura_total_en_reconstruido=None,
    permite_tnc=False,
    millaje_maximo_tnc=None,
    edad_maxima=None,
    max_conductores_excluidos=None,
    npc_solo_afecta_installments=True,
    procedencia={"permite_tnc": Confianza.DOCUMENTADA},
    condiciones_siempre=frozenset({Condicion.REQUIERE_PAGO_TOTAL, Condicion.SIN_DESCUENTO_PIF}),
    banderas_siempre=frozenset(),
)

CARRIERS = (MERIDIAN_AUTO, COASTAL_MUTUAL, UNION_ASSURANCE)

def campos_relevantes_para(carriers: tuple[CriteriosCarrier, ...]) -> set[str]:
    """Qué campos importan todavía, dados los carriers que siguen vivos.

    Es lo que evita el interrogatorio de 25 preguntas: si ya solo queda MAIP,
    no tiene sentido preguntar la edad (no tiene tope) ni el SDIP (acepta
    cualquiera).
    """
    relevantes: set[str] = {"tipo_licencia"}
    for c in carriers:
        if c.anios_experiencia_minimos is not None:
            relevantes.add("anios_experiencia")
        if c.sdip_maximo is not None:
            relevantes.add("sdip_rating")
        if c.exige_cobertura_previa:
            relevantes.update({"meses_cobertura_continua", "dias_lapso_actual"})
        if c.edad_maxima is not None:
            relevantes.add("edad_conductor")
        if c.valor_vehiculo_maximo is not None:
            relevantes.add("valor_vehiculo_nuevo")
        if not c.permite_tnc:
            relevantes.add("usa_rideshare")
    return relevantes


def reglas_pendientes() -> list[tuple[str, str, Confianza]]:
    """Inventario de todo lo que no está confirmado.

    Existe para que el estado del proyecto sea consultable desde el código y
    no dependa de acordarse. Cuando esta lista quede vacía, la tabla está
    cerrada.
    """
    dudosas = {Confianza.PENDIENTE, Confianza.CONTRADICHA, Confianza.NO_DOCUMENTADA}
    return [
        (c.nombre, campo, nivel)
        for c in CARRIERS
        for campo, nivel in c.procedencia.items()
        if nivel in dudosas
    ]
