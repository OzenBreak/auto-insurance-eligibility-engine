"""
motor.py — Evalúa un PerfilCliente contra la tabla de 8 carriers.

FASE 1, PASO 4.

QUÉ DEVUELVE Y POR QUÉ
----------------------
Cuatro estados, no dos. Casi ninguna regla del binding guide es sí/no: el
patrón dominante es "not allowed, exceptions may be made with 100% down".
Un motor binario diría que no a negocio perfectamente colocable, y ese es
un error caro y silencioso — nadie lo nota, solo se pierde la venta.

    ELEGIBLE                 cumple todo
    ELEGIBLE_CON_CONDICIONES se coloca cumpliendo algo (PIF, llamar, etc.)
    NO_ELEGIBLE              regla dura violada, con el código exacto
    INDETERMINADO            falta información — y de dos clases distintas

DOS CLASES DE INDETERMINADO
---------------------------
Se separan porque la acción del usuario es distinta:

    DATO_DEL_CLIENTE        se resuelve preguntando en la llamada
    REGLA_NO_DOCUMENTADA    hay que escalar a el SME de carriers o al carrier

Un bot que los mezcla dice "falta información" cuando debería decir "esto
no está documentado, no cotices hasta confirmar".

CERO TEXTO LEGIBLE
------------------
Todo motivo, condición y bandera es un código de enum. La traducción a
español o inglés vive en `traducciones.py` (paso 1.5). Por eso el motor es
agnóstico al idioma: agregar uno es agregar una columna, no duplicar lógica.
Bonus: los códigos se pueden contar para estadísticas de negocio.
"""

from dataclasses import dataclass, field
from enum import Enum

from perfil_cliente import PerfilCliente, TipoVehiculo
from reglas_carriers import (
    CAMPOS_BASICOS,
    CARRIERS,
    DIAS_LAPSO_MAXIMOS,
    MESES_COBERTURA_MINIMOS,
    MILLAJE_MAXIMO_TNC,
    ORDEN_DE_PREGUNTAS,
    VALOR_MAXIMO_CLAIMS_ANUAL,
    VENTANA_SINIESTROS_ANIOS,
    VIOLACION_MAYOR_BLOQUEA_AUNQUE_PUNTOS_ALCANCEN,
    Bandera,
    Condicion,
    CriteriosCarrier,
    MotivoDescarte,
)


class Estado(str, Enum):
    ELEGIBLE = "elegible"
    ELEGIBLE_CON_CONDICIONES = "elegible_con_condiciones"
    NO_ELEGIBLE = "no_elegible"
    INDETERMINADO = "indeterminado"


class TipoFaltante(str, Enum):
    DATO_DEL_CLIENTE = "dato_del_cliente"
    REGLA_NO_DOCUMENTADA = "regla_no_documentada"
    # No impide decidir la elegibilidad, pero hace falta antes de cotizar.
    # Caso típico: el historial de NPC no descarta a nadie, pero determina
    # si el cliente puede pagar en cuotas o tiene que pagar todo de una.
    # Sin ese dato se puede armar una cotización que el carrier rechace.
    AFECTA_FORMA_DE_PAGO = "afecta_forma_de_pago"


@dataclass
class Faltante:
    campo: str
    tipo: TipoFaltante


@dataclass
class ResultadoCarrier:
    carrier: str
    estado: Estado
    motivos: list[MotivoDescarte] = field(default_factory=list)
    condiciones: list[Condicion] = field(default_factory=list)
    banderas: list[Bandera] = field(default_factory=list)
    faltantes: list[Faltante] = field(default_factory=list)
    # Detalle numérico para poder explicar el descarte sin adivinar:
    # {"anios_experiencia": {"valor": 3, "requerido": 6}}
    detalle: dict[str, dict[str, object]] = field(default_factory=dict)


@dataclass
class ResultadoEvaluacion:
    # Datos básicos que faltan, con independencia de qué carriers sigan
    # vivos. Un CSR los necesita para armar la cotización aunque ningún
    # carrier los use para decidir la elegibilidad.
    basicos_faltantes: list[str] = field(default_factory=list)
    elegibles: list[ResultadoCarrier] = field(default_factory=list)
    con_condiciones: list[ResultadoCarrier] = field(default_factory=list)
    indeterminados: list[ResultadoCarrier] = field(default_factory=list)
    descartados: list[ResultadoCarrier] = field(default_factory=list)
    banderas_globales: list[Bandera] = field(default_factory=list)
    siguiente_pregunta: str | None = None

    @property
    def hay_opciones(self) -> bool:
        return bool(self.elegibles or self.con_condiciones or self.indeterminados)


# ---------------------------------------------------------------------------
# Evaluación de un carrier
# ---------------------------------------------------------------------------


def _evaluar_carrier(p: PerfilCliente, c: CriteriosCarrier) -> ResultadoCarrier:
    """Evalúa un perfil contra un carrier.

    ORDEN DELIBERADO: primero todas las reglas duras con los datos que HAY.
    Si alguna falla, el resultado es NO_ELEGIBLE aunque falten otros datos.

    Por qué importa: si el cliente ya quedó fuera por licencia extranjera, no
    tiene sentido pedirle el millaje anual. Preguntar de más es exactamente
    el defecto que hace inútil a un asistente de underwriting.
    """
    r = ResultadoCarrier(carrier=c.nombre, estado=Estado.ELEGIBLE)
    r.banderas.extend(c.banderas_siempre)
    r.condiciones.extend(c.condiciones_siempre)

    def falta(
        campo: str, tipo: TipoFaltante = TipoFaltante.DATO_DEL_CLIENTE
    ) -> None:
        r.faltantes.append(Faltante(campo, tipo))

    # --- Licencia ----------------------------------------------------------
    if p.tipo_licencia is None:
        falta("tipo_licencia")
    elif p.tipo_licencia not in c.licencias_permitidas:
        r.motivos.append(MotivoDescarte.LICENCIA_NO_PERMITIDA)
        r.detalle["tipo_licencia"] = {"valor": p.tipo_licencia.value}

    # --- Experiencia -------------------------------------------------------
    if c.anios_experiencia_minimos is not None:
        # El crédito por licencia extranjera SUMA a los años de MA, no los
        # reemplaza. Ejemplo confirmado: 1 año de MA + 5 años de licencia
        # extranjera traducida = 6 años, que alcanza el mínimo voluntario.
        #
        # Travelers es la excepción: no acepta el crédito ni con traducción,
        # así que evalúa solo los años de MA.
        anios = (
            p.anios_experiencia
            if c.acepta_credito_licencia_extranjera is False
            else p.anios_experiencia_totales
        )
        if anios is None:
            falta("anios_experiencia")
        elif anios < c.anios_experiencia_minimos:
            r.motivos.append(MotivoDescarte.EXPERIENCIA_INSUFICIENTE)
            r.detalle["anios_experiencia"] = {
                "valor": anios,
                "requerido": c.anios_experiencia_minimos,
                "incluye_credito_extranjero": anios != p.anios_experiencia,
            }

    # --- SDIP --------------------------------------------------------------
    # Se compara contra `sdip_puntos_efectivos`, NUNCA contra `sdip_rating`.
    # 99 y 98 son códigos de crédito (récord impecable), no puntajes. Ver
    # el comentario largo en perfil_cliente.py.
    if c.sdip_maximo is not None:
        if p.sdip_rating is None:
            falta("sdip_rating")
        elif (puntos := p.sdip_puntos_efectivos) is not None and puntos > c.sdip_maximo:
            r.motivos.append(MotivoDescarte.SDIP_EXCEDIDO)
            r.detalle["sdip"] = {
                "rating_rmv": p.sdip_rating,
                "puntos_efectivos": puntos,
                "maximo": c.sdip_maximo,
            }

    # --- Violación mayor ---------------------------------------------------
    # Regla independiente del número, y NO redundante con la anterior: un DUI
    # vale 5 puntos, pero "Clean in 3" lo reduce a 4 y pasaría el umbral.
    # Ese caso borde es la razón de que el documento escriba las dos reglas.
    # Hoy la constante está en False porque Carlos indica que para cotizar
    # manda el número. Pendiente de confirmar con el SME de carriers.
    if VIOLACION_MAYOR_BLOQUEA_AUNQUE_PUNTOS_ALCANCEN and c.sdip_maximo is not None:
        if p.tiene_violacion_mayor is None:
            falta("tiene_violacion_mayor")
        elif p.tiene_violacion_mayor:
            r.motivos.append(MotivoDescarte.VIOLACION_MAYOR)

    # --- Historial de seguro ------------------------------------------------
    if c.exige_cobertura_previa:
        if p.meses_cobertura_continua is None:
            falta("meses_cobertura_continua")
        elif p.meses_cobertura_continua == 0:
            r.motivos.append(MotivoDescarte.SIN_COBERTURA_PREVIA)
        elif p.meses_cobertura_continua < MESES_COBERTURA_MINIMOS:
            r.motivos.append(MotivoDescarte.COBERTURA_INSUFICIENTE)
            r.detalle["cobertura"] = {
                "valor": p.meses_cobertura_continua,
                "requerido": MESES_COBERTURA_MINIMOS,
            }

        if p.dias_lapso_actual is None:
            falta("dias_lapso_actual")
        elif p.dias_lapso_actual > DIAS_LAPSO_MAXIMOS:
            r.motivos.append(MotivoDescarte.LAPSO_EXCEDIDO)
            r.detalle["lapso"] = {
                "valor": p.dias_lapso_actual,
                "maximo": DIAS_LAPSO_MAXIMOS,
            }

    # --- Siniestros ---------------------------------------------------------
    # Máximo 2 en 6 años, y SOLO en las voluntarias. Con 3 claims el cliente
    # no entra al voluntario, pero eso lo manda A los residuales — MAIP,
    # Progressive, Bristol West y National General no tienen tope.
    #
    # El límite vive en el carrier (`c.siniestros_maximos`), no en una
    # constante global. Cuando era global, un cliente con 3 claims quedaba
    # sin NINGUNA opción, lo cual es imposible: en Massachusetts el seguro
    # es obligatorio y MAIP existe como mercado de último recurso.
    if c.siniestros_maximos is not None:
        if p.siniestros_ultimos_6_anios is None:
            falta("siniestros_ultimos_6_anios")
        elif p.siniestros_ultimos_6_anios > c.siniestros_maximos:
            r.motivos.append(MotivoDescarte.DEMASIADOS_SINIESTROS)
            r.detalle["siniestros"] = {
                "valor": p.siniestros_ultimos_6_anios,
                "maximo": c.siniestros_maximos,
                "ventana_anios": VENTANA_SINIESTROS_ANIOS,
            }

    # El monto anual es bandera, no descarte: el supervisor de underwriting advirtió que $15.000 es
    # solo UNA PARTE de la evaluación. Decide el underwriter, no el motor.
    if (p.valor_total_siniestros_anual or 0) > VALOR_MAXIMO_CLAIMS_ANUAL:
        r.banderas.append(Bandera.CLAIMS_SOBRE_MONTO_ANUAL)

    # Juicio del underwriter, no regla. El motor marca, no decide.
    if p.tiene_siniestro_de_alto_valor:
        r.banderas.append(Bandera.SINIESTRO_ALTO_VALOR)

    # --- TNC / Rideshare ----------------------------------------------------
    if p.usa_rideshare is None:
        falta("usa_rideshare")
    elif p.usa_rideshare:
        if not c.permite_tnc:
            r.motivos.append(MotivoDescarte.TNC_NO_PERMITIDO)
        else:
            r.condiciones.append(Condicion.REQUIERE_ENDOSO_TNC)
            # El tope de millaje es criterio VOLUNTARIO. Los residuales no
            # lo tienen: un conductor de rideshare a tiempo completo hace
            # 30-40 mil millas al año y consigue seguro igual.
            if (
                c.millaje_maximo_tnc is not None
                and p.millaje_anual is not None
                and p.millaje_anual > c.millaje_maximo_tnc
            ):
                r.motivos.append(MotivoDescarte.MILLAJE_TNC_EXCEDIDO)
                r.detalle["millaje"] = {
                    "valor": p.millaje_anual,
                    "maximo": c.millaje_maximo_tnc,
                }

    # Millaje alto SIN rideshare no descalifica — es bandera de revisión.
    if (p.millaje_anual is not None
            and p.millaje_anual > MILLAJE_MAXIMO_TNC
            and not p.usa_rideshare):
        r.banderas.append(Bandera.MILLAJE_ALTO)

    # --- Edad ----------------------------------------------------------------
    if c.edad_maxima is not None:
        if p.edad_conductor is None:
            # No bloquea: el carrier sirve, solo hay que confirmar la edad.
            r.condiciones.append(Condicion.VERIFICAR_EDAD_MAXIMA)
            r.detalle["verificar_edad"] = {"maximo": c.edad_maxima}
        elif p.edad_conductor > c.edad_maxima:
            r.motivos.append(MotivoDescarte.EDAD_EXCEDIDA)
            r.detalle["edad"] = {"valor": p.edad_conductor, "maximo": c.edad_maxima}

    # --- Vehículo: valor, marca, modelo --------------------------------------
    if c.valor_vehiculo_maximo is not None:
        if p.valor_vehiculo_nuevo is None:
            r.condiciones.append(Condicion.VERIFICAR_VALOR_VEHICULO)
            r.detalle["verificar_valor"] = {"maximo": c.valor_vehiculo_maximo}
        elif p.valor_vehiculo_nuevo > c.valor_vehiculo_maximo:
            r.motivos.append(MotivoDescarte.VEHICULO_DEMASIADO_CARO)
            r.detalle["valor_vehiculo"] = {
                "valor": p.valor_vehiculo_nuevo,
                "maximo": c.valor_vehiculo_maximo,
            }

    if (c.marcas_inelegibles and p.marca_vehiculo
            and p.marca_vehiculo.strip().lower() in c.marcas_inelegibles):
        r.motivos.append(MotivoDescarte.MARCA_INELEGIBLE)
        r.detalle["marca"] = {"valor": p.marca_vehiculo}

    # BUG ENCONTRADO POR EL CASO DE PRUEBA 6, no por ningún linter:
    # la lista de modelos inelegibles existía en reglas_carriers.py pero
    # el motor nunca la consultaba. Un Tesla Cybertruck pasaba como
    # elegible en MAPFRE. Sintaxis perfecta, resultado equivocado.
    # MAPFRE acepta Tesla salvo el Cybertruck. Si no se sabe el modelo, el
    # carrier sirve igual — solo hay que mirar que no sea uno de la lista.
    if c.modelos_inelegibles and not p.modelo_vehiculo:
        r.condiciones.append(Condicion.VERIFICAR_MODELO_VEHICULO)
        r.detalle["verificar_modelo"] = {
            "inelegibles": sorted(c.modelos_inelegibles),
        }

    if (c.modelos_inelegibles and p.modelo_vehiculo
            and p.modelo_vehiculo.strip().lower() in c.modelos_inelegibles):
        r.motivos.append(MotivoDescarte.MODELO_INELEGIBLE)
        r.detalle["modelo"] = {"valor": p.modelo_vehiculo}

    # --- Vehículo: título -----------------------------------------------------
    # Las restricciones de salvage y reconstruido aplican SOLO si el cliente
    # quiere cobertura total. Sin este chequeo el motor rechazaría de más.
    # SALVAGE: descarte total, en todos los carriers.
    # No es una restricción de cobertura — un salvage NO ES STREET LEGAL y no
    # puede circular. Por eso no se asegura en ninguna parte. La única salida
    # es que obtenga título reconstruido primero.
    if p.tipo_titulo is TipoVehiculo.SALVAGE:
        r.motivos.append(MotivoDescarte.VEHICULO_SALVAGE)

    # RECONSTRUIDO: ya es street legal. Liability sin problema; la cobertura
    # total requiere revisión de underwriting y puede negarse.
    elif p.tipo_titulo is TipoVehiculo.RECONSTRUIDO:
        if p.quiere_cobertura_total is None:
            falta("quiere_cobertura_total")
        elif p.quiere_cobertura_total:
            r.condiciones.append(Condicion.REQUIERE_REVISION_UNDERWRITING)

    # --- Exclusión de conductores ---------------------------------------------
    if (c.max_conductores_excluidos is not None
            and p.conductores_excluidos
            and p.conductores_excluidos > c.max_conductores_excluidos):
        r.motivos.append(MotivoDescarte.EXCLUSIONES_EXCEDIDAS)
        r.detalle["exclusiones"] = {
            "valor": p.conductores_excluidos,
            "maximo": c.max_conductores_excluidos,
        }

    # --- NPC: no descarta, cambia la FORMA DE PAGO ----------------------------
    # Hallazgo que obligó a un tipo de salida nuevo: el motor no solo dice
    # dónde entra el cliente, dice cómo tiene que pagar en cada carrier.
    # El NPC no bloquea la elegibilidad — cambia la FORMA DE PAGO. Pero eso
    # tenía una consecuencia no prevista: como el motor solo pedía los
    # campos que impiden decidir, el NPC NUNCA se preguntaba.
    #
    # el SME de carriers (12 ago 2026) lo listó como información básica requerida antes
    # de que una decisión pueda siquiera empezar. Un cliente cotizado sin
    # saber su historial de pago puede recibir un plan de cuotas que el
    # carrier va a rechazar.
    #
    # Por eso se pide explícitamente aunque no descarte a nadie.
    npc24 = p.npc_24_deducido
    if npc24 is None:
        falta("npc_ultimos_24_meses", TipoFaltante.AFECTA_FORMA_DE_PAGO)
    elif npc24:
        if c.npc_solo_afecta_installments:
            # Progressive y Bristol West tienen excepción documentada:
            # póliza de propiedad activa con Global (HO4 NO cuenta),
            # máximo 1 NPC en 12 meses, y con historial en el RMV.
            excepcion = (
                p.tiene_poliza_propiedad_global
                and p.npc_12_deducido is not None
                and p.npc_12_deducido <= 1
                and p.tiene_historial_en_rmv
            )
            if not excepcion:
                r.condiciones.append(Condicion.SOLO_PIF_SIN_INSTALLMENTS)
        else:
            r.condiciones.append(Condicion.REQUIERE_PAGO_TOTAL)
            r.condiciones.append(Condicion.SIN_DESCUENTO_PIF)

    # --- Estado final ---------------------------------------------------------
    # Prioridad: descarte > indeterminado > condiciones > elegible.
    # El descarte gana porque no tiene sentido pedir más datos a alguien que
    # ya quedó fuera por una regla dura.
    bloqueantes = [
        f for f in r.faltantes if f.tipo is not TipoFaltante.AFECTA_FORMA_DE_PAGO
    ]

    if r.motivos:
        r.estado = Estado.NO_ELEGIBLE
        # Un carrier descartado no necesita que le verifiquen nada: ya está
        # fuera. Mostrar "verificar que no supere $150.000" junto a un
        # descarte es ruido que hace dudar de si el resultado es correcto.
        r.faltantes.clear()
        r.condiciones.clear()
    elif bloqueantes:
        r.estado = Estado.INDETERMINADO
    elif r.condiciones:
        r.estado = Estado.ELEGIBLE_CON_CONDICIONES
    else:
        r.estado = Estado.ELEGIBLE

    return r


# ---------------------------------------------------------------------------
# Evaluación completa
# ---------------------------------------------------------------------------


def evaluar(
    p: PerfilCliente, carriers: tuple[CriteriosCarrier, ...] = CARRIERS
) -> ResultadoEvaluacion:
    """Evalúa el perfil contra todos los carriers y arma el resultado."""
    res = ResultadoEvaluacion()

    for c in carriers:
        r = _evaluar_carrier(p, c)
        if r.estado is Estado.ELEGIBLE:
            res.elegibles.append(r)
        elif r.estado is Estado.ELEGIBLE_CON_CONDICIONES:
            res.con_condiciones.append(r)
        elif r.estado is Estado.INDETERMINADO:
            res.indeterminados.append(r)
        else:
            res.descartados.append(r)

    # Ratio vehículos/conductor: señal de posible fraude, no regla.
    # Carlos lo definió así: alguien con 15 carros rotándolos cada año es
    # sospechoso. El documento dice "must make sense" sin dar umbral, y no
    # se va a inventar uno. El motor expone y marca; decide un humano.
    ratio = p.ratio_vehiculos_por_conductor
    if ratio is not None and ratio > 1:
        res.banderas_globales.append(Bandera.POSIBLE_FRAUDE_RATIO_VEHICULOS)

    # El NPC de 24 meses se consulta por su propiedad deducida: si ya se
    # sabe que hubo uno en los últimos 12, no tiene sentido volver a
    # preguntar por los 24.
    def _valor_basico(campo: str) -> object:
        if campo == "npc_ultimos_24_meses":
            return p.npc_24_deducido
        return getattr(p, campo, None)

    res.basicos_faltantes = [
        campo
        for campo in ORDEN_DE_PREGUNTAS
        if campo in CAMPOS_BASICOS and _valor_basico(campo) is None
    ]

    res.siguiente_pregunta = _siguiente_pregunta(res)
    # Si no hay nada más que preguntar por elegibilidad pero faltan básicos,
    # se pide el primero de ellos. Antes la conversación se quedaba muda con
    # datos básicos sin recoger.
    if res.siguiente_pregunta is None and res.basicos_faltantes:
        res.siguiente_pregunta = res.basicos_faltantes[0]

    return res


def _siguiente_pregunta(res: ResultadoEvaluacion) -> str | None:
    """Qué preguntar a continuación, si es que hace falta preguntar algo.

    Solo se preguntan campos que un carrier TODAVÍA VIVO necesita. Los
    descartados ya no cuentan: si el cliente quedó fuera de los cuatro
    voluntarios, su edad deja de importar salvo que National General siga
    en juego.

    El orden sale de `ORDEN_DE_PREGUNTAS`, ordenado por poder discriminante:
    la licencia primero porque una sola respuesta puede reducir 8 carriers a 3.
    """
    pendientes = {
        f.campo
        for r in (*res.indeterminados, *res.elegibles, *res.con_condiciones)
        for f in r.faltantes
    }
    if not pendientes:
        return None
    for campo in ORDEN_DE_PREGUNTAS:
        if campo in pendientes:
            return campo
    # Si ninguno está en ORDEN_DE_PREGUNTAS, se toma el primero alfabético
    # para que el resultado sea estable entre corridas.
    return min(pendientes)
