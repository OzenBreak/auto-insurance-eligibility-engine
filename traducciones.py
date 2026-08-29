"""
traducciones.py — Códigos del motor a texto legible, en español e inglés.

FASE 1, PASO 5.

POR QUÉ ESTE ARCHIVO EXISTE
---------------------------
El motor nunca devuelve texto. Devuelve códigos como
`MotivoDescarte.EXPERIENCIA_INSUFICIENTE`. Todo el texto que un humano lee
vive acá y solo acá.

Tres ventajas concretas de haberlo separado:

  1. Agregar un idioma es agregar una columna a un diccionario. No se toca
     ni una línea de lógica de decisión.
  2. El motor se puede probar sin importar en qué idioma responde. Un caso
     de prueba compara códigos, no frases — así un cambio de redacción no
     rompe las pruebas.
  3. Los códigos se pueden contar. "El 40% de los descartes fueron por
     experiencia insuficiente" es una consulta trivial sobre códigos e
     imposible sobre texto libre.

REGLA: si alguna vez aparece una cadena en español dentro de `motor.py` o
`reglas_carriers.py`, está en el archivo equivocado.
"""

from dataclasses import fields
from typing import Any

from motor import ResultadoCarrier, ResultadoEvaluacion, TipoFaltante
from perfil_cliente import PerfilCliente
from reglas_carriers import CARRIERS, Bandera, Condicion, MotivoDescarte

Idioma = str  # "es" | "en"

# Cuántos carriers hay en total, para saber si TODOS quedaron descartados.
CARRIERS_TOTAL = CARRIERS


MOTIVOS: dict[MotivoDescarte, dict[Idioma, str]] = {
    MotivoDescarte.LICENCIA_NO_PERMITIDA: {
        "es": "no acepta este tipo de licencia",
        "en": "does not accept this license type",
    },
    MotivoDescarte.EXPERIENCIA_INSUFICIENTE: {
        "es": "años de experiencia insuficientes",
        "en": "insufficient driving experience",
    },
    MotivoDescarte.SDIP_EXCEDIDO: {
        "es": "puntos SDIP por encima del máximo",
        "en": "SDIP points above the maximum",
    },
    MotivoDescarte.VIOLACION_MAYOR: {
        "es": "antecedente de violación mayor",
        "en": "major violation on record",
    },
    MotivoDescarte.DEMASIADOS_SINIESTROS: {
        "es": "demasiados siniestros en 6 años",
        "en": "too many claims in the past 6 years",
    },
    MotivoDescarte.SIN_COBERTURA_PREVIA: {
        "es": "sin cobertura previa",
        "en": "no prior coverage",
    },
    MotivoDescarte.COBERTURA_INSUFICIENTE: {
        "es": "menos de 1 año de cobertura continua",
        "en": "less than 1 year of continuous coverage",
    },
    MotivoDescarte.LAPSO_EXCEDIDO: {
        "es": "lapso de cobertura mayor al permitido",
        "en": "coverage lapse exceeds the limit",
    },
    MotivoDescarte.TNC_NO_PERMITIDO: {
        "es": "no acepta rideshare",
        "en": "does not accept rideshare",
    },
    MotivoDescarte.MILLAJE_TNC_EXCEDIDO: {
        "es": "millaje anual por encima del límite para TNC",
        "en": "annual mileage above the TNC limit",
    },
    MotivoDescarte.EDAD_EXCEDIDA: {
        "es": "edad por encima del máximo",
        "en": "driver age above the maximum",
    },
    MotivoDescarte.VEHICULO_DEMASIADO_CARO: {
        "es": "valor del vehículo por encima del máximo",
        "en": "vehicle value above the maximum",
    },
    MotivoDescarte.MARCA_INELEGIBLE: {
        "es": "marca del vehículo no elegible",
        "en": "vehicle make not eligible",
    },
    MotivoDescarte.MODELO_INELEGIBLE: {
        "es": "modelo del vehículo no elegible",
        "en": "vehicle model not eligible",
    },
    MotivoDescarte.VEHICULO_SALVAGE: {
        "es": "vehículo con título salvage, no asegurable",
        "en": "salvage title vehicle, not insurable",
    },
    MotivoDescarte.EXCLUSIONES_EXCEDIDAS: {
        "es": "más conductores excluidos de los permitidos",
        "en": "more excluded drivers than allowed",
    },
}

CONDICIONES: dict[Condicion, dict[Idioma, str]] = {
    Condicion.REQUIERE_PAGO_TOTAL: {
        "es": "requiere pago total por historial de falta de pago",
        "en": "payment in full required due to non-pay history",
    },
    Condicion.SIN_DESCUENTO_PIF: {
        "es": "sin descuento por pago anticipado",
        "en": "without the paid-in-full discount",
    },
    Condicion.SOLO_PIF_SIN_INSTALLMENTS: {
        "es": "solo pago total, sin plan de cuotas",
        "en": "paid in full only, no installment plan",
    },
    Condicion.LLAMAR_AL_CARRIER: {
        "es": "llamar al carrier antes de ofrecer cobertura total",
        "en": "call the carrier before offering full coverage",
    },
    Condicion.SIN_COBERTURA_TOTAL: {
        "es": "se coloca sin cobertura total",
        "en": "can be written without full coverage",
    },
    Condicion.REQUIERE_TRADUCCION_OFICIAL: {
        "es": "requiere traducción oficial de la licencia",
        "en": "official license translation required",
    },
    Condicion.REQUIERE_ENDOSO_TNC: {
        "es": "requiere endoso TNC",
        "en": "TNC endorsement required",
    },
    Condicion.VERIFICAR_EDAD_MAXIMA: {
        "es": "verificar que el conductor no supere los 80 años",
        "en": "verify the driver is not over 80",
    },
    # El texto nombra el Cybertruck porque hoy es el único modelo de la
    # lista de MAPFRE. Si mañana entran otros, el motor ya expone la lista
    # completa en `detalle["verificar_modelo"]` y este texto se ajusta acá,
    # sin tocar la lógica.
    Condicion.VERIFICAR_MODELO_VEHICULO: {
        "es": "si es Tesla, verificar que no sea un Cybertruck",
        "en": "if it is a Tesla, verify it is not a Cybertruck",
    },
    Condicion.VERIFICAR_VALOR_VEHICULO: {
        "es": "verificar que el vehículo no supere los $150.000",
        "en": "verify the vehicle is not over $150,000",
    },
    Condicion.REQUIERE_REVISION_UNDERWRITING: {
        "es": "cobertura total requiere revisión de underwriting",
        "en": "full coverage requires underwriting review",
    },
}

BANDERAS: dict[Bandera, dict[Idioma, str]] = {
    Bandera.POSIBLE_FRAUDE_RATIO_VEHICULOS: {
        "es": "revisar: más vehículos que conductores",
        "en": "review: more vehicles than drivers",
    },
    Bandera.SINIESTRO_ALTO_VALOR: {
        "es": "revisar: siniestro de alto valor",
        "en": "review: high-dollar claim",
    },
    Bandera.MILLAJE_ALTO: {
        "es": "revisar: millaje anual alto sin rideshare declarado",
        "en": "review: high annual mileage with no rideshare declared",
    },
    Bandera.CLAIMS_SOBRE_MONTO_ANUAL: {
        "es": "revisar: monto de siniestros sobre el límite anual",
        "en": "review: claims amount over the annual limit",
    },
    Bandera.REGLA_NO_DOCUMENTADA: {
        "es": "reglas no documentadas en la guía de binding",
        "en": "rules not documented in the binding guide",
    },
    Bandera.CARRIER_EN_APRENDIZAJE: {
        "es": "carrier nuevo, criterios aún en aprendizaje",
        "en": "new carrier, criteria still being learned",
    },
}

CAMPOS: dict[str, dict[Idioma, str]] = {
    "tipo_licencia": {"es": "tipo de licencia", "en": "license type"},
    "anios_experiencia": {"es": "años de experiencia", "en": "years of experience"},
    "sdip_rating": {"es": "puntos SDIP", "en": "SDIP rating"},
    "tiene_violacion_mayor": {
        "es": "violaciones mayores (DUI)",
        "en": "major violations (DUI)",
    },
    "meses_cobertura_continua": {
        "es": "meses de cobertura continua",
        "en": "months of continuous coverage",
    },
    "dias_lapso_actual": {"es": "días de lapso", "en": "days of lapse"},
    "siniestros_ultimos_6_anios": {
        "es": "claims en 6 años",
        "en": "claims in 6 years",
    },
    "usa_rideshare": {"es": "uso de rideshare", "en": "rideshare use"},
    "edad_conductor": {"es": "edad del conductor", "en": "driver age"},
    "valor_vehiculo_nuevo": {"es": "valor del vehículo", "en": "vehicle value"},
    "quiere_cobertura_total": {
        "es": "cobertura total deseada",
        "en": "full coverage wanted",
    },
    "anios_licencia_extranjera": {
        "es": "años con licencia extranjera",
        "en": "years with foreign license",
    },
    "tiene_traduccion_oficial": {
        "es": "traducción oficial de la licencia",
        "en": "official license translation",
    },
    "declaro_primera_licencia_en_llamada": {
        "es": "declaró en la llamada su primera licencia",
        "en": "stated first license date on the call",
    },
    "tiene_siniestro_de_alto_valor": {
        "es": "tiene siniestro de alto valor",
        "en": "has a high-dollar claim",
    },
    "valor_total_siniestros_anual": {
        "es": "valor total de siniestros del año",
        "en": "total claims amount for the year",
    },
    "npc_ultimos_24_meses": {
        "es": "NPC en 24 meses",
        "en": "NPC in 24 months",
    },
    "meses_desde_ultimo_npc": {
        "es": "meses desde el último NPC",
        "en": "months since the last NPC",
    },
    "npc_ultimos_12_meses": {
        "es": "cancelaciones por falta de pago en 12 meses",
        "en": "non-payment cancellations in 12 months",
    },
    "tiene_historial_en_rmv": {
        "es": "historial de seguros en el RMV",
        "en": "insurance history in the RMV",
    },
    "tiene_poliza_propiedad_global": {
        "es": "póliza de propiedad activa con Global",
        "en": "active property policy with Global",
    },
    "puede_pagar_100_por_ciento": {
        "es": "puede pagar el 100% por adelantado",
        "en": "can pay 100% down",
    },
    "millaje_anual": {"es": "millaje anual", "en": "annual mileage"},
    "marca_vehiculo": {"es": "marca del vehículo", "en": "vehicle make"},
    "modelo_vehiculo": {"es": "modelo del vehículo", "en": "vehicle model"},
    "tipo_titulo": {"es": "tipo de título", "en": "title type"},
    "num_vehiculos": {"es": "cantidad de vehículos", "en": "number of vehicles"},
    "num_conductores": {"es": "cantidad de conductores", "en": "number of drivers"},
    "conductores_excluidos": {
        "es": "conductores excluidos", "en": "excluded drivers",
    },
    "convivientes_en_edad_de_manejar": {
        "es": "convivientes en edad de manejar",
        "en": "household members of driving age",
    },
    "estado_civil": {"es": "estado civil", "en": "marital status"},
    "cobertura_total_en_salvage": {
        "es": "si el carrier da cobertura total en salvage",
        "en": "whether the carrier writes full coverage on salvage",
    },
}

ETIQUETAS: dict[str, dict[Idioma, str]] = {
    "elegibles": {"es": "Elegibles", "en": "Eligible"},
    "con_condiciones": {
        "es": "Elegibles con condiciones",
        "en": "Eligible with conditions",
    },
    "indeterminados": {"es": "Falta información", "en": "Missing information"},
    "descartados": {"es": "Descartados", "en": "Not eligible"},
    "banderas": {"es": "Para revisar", "en": "For review"},
    "siguiente": {"es": "Siguiente pregunta", "en": "Next question"},
    "preguntar_al_cliente": {"es": "preguntar al cliente", "en": "ask the customer"},
    "escalar": {
        "es": "confirmar con supervisor o carrier",
        "en": "confirm with supervisor or carrier",
    },
    "sin_opciones": {
        "es": "Ningún carrier disponible con la información actual.",
        "en": "No carrier available with the current information.",
    },
}


def _t(tabla: dict[Any, dict[Idioma, str]], clave: Any, idioma: Idioma) -> str:
    """Traduce con degradación elegante: si falta la entrada, devuelve el código.

    Nunca lanza excepción. Un código sin traducir es feo pero informativo;
    una excepción en producción deja al CSR sin respuesta.
    """
    entrada = tabla.get(clave)
    if not entrada:
        return getattr(clave, "value", str(clave))
    return entrada.get(idioma) or entrada.get("es", str(clave))


def _linea_carrier(r: ResultadoCarrier, idioma: Idioma) -> str:
    partes = [r.carrier]
    if r.motivos:
        partes.append(" · ".join(_t(MOTIVOS, m, idioma) for m in r.motivos))
    if r.condiciones:
        partes.append(" · ".join(_t(CONDICIONES, c, idioma) for c in r.condiciones))
    if r.faltantes:
        etiqueta = {
            TipoFaltante.DATO_DEL_CLIENTE: "preguntar_al_cliente",
            TipoFaltante.REGLA_NO_DOCUMENTADA: "escalar",
        }
        detalle = ", ".join(
            f"{_t(CAMPOS, f.campo, idioma)} ({_t(ETIQUETAS, etiqueta[f.tipo], idioma)})"
            for f in r.faltantes
        )
        partes.append(detalle)
    return " — ".join(partes)


RESUMEN: dict[str, dict[Idioma, str]] = {
    "listo": {"es": "Listo para cotizar", "en": "Ready to quote"},
    "condiciones": {"es": "Con condiciones", "en": "With conditions"},
    "para_determinar": {
        "es": "Para determinar si califica en {carriers} se necesita saber",
        "en": "To determine eligibility for {carriers}, we need to know",
    },
    "no_cotiza": {"es": "No se puede cotizar en", "en": "Cannot quote with"},
    "basicos": {
        "es": "Datos básicos que faltan",
        "en": "Basic information still missing",
    },
    "antes_cotizar": {
        "es": "Antes de cotizar hay que confirmar",
        "en": "Before quoting, confirm",
    },
    "no_cotiza_todos": {
        "es": "No se puede cotizar en ningún carrier",
        "en": "Cannot quote with any carrier",
    },
    "sin_opciones": {
        "es": "NO HAY OPCIONES con la información actual",
        "en": "NO OPTIONS with the current information",
    },
    "detalle": {
        "es": "Desglose por carrier:  --detalle",
        "en": "Per-carrier breakdown:  --detalle",
    },
}


def _inicial_mayuscula(texto: str) -> str:
    """Sube la primera letra sin tocar el resto. Preserva siglas."""
    return texto[:1].upper() + texto[1:] if texto else texto


def _y(nombres: list[str], idioma: Idioma) -> str:
    """Une nombres con comas y una conjunción al final.

    "A, B y C" se lee como habla una persona. "A · B · C" es una lista de
    máquina. En una frase corrida, la conjunción importa.
    """
    if not nombres:
        return ""
    if len(nombres) == 1:
        return nombres[0]
    union = " y " if idioma == "es" else " and "
    return ", ".join(nombres[:-1]) + union + nombres[-1]


def resumen(res: ResultadoEvaluacion, idioma: Idioma = "es") -> str:
    """Lo esencial primero, agrupado, sin repetición.

    ESTRUCTURA, en el orden en que una persona hace las preguntas:

        Listo para cotizar:      los que entran ya
        Con condiciones:         los que entran cumpliendo algo
        Para determinar si       los que podrían entrar, con los campos
        califica en X, Y, Z:     que faltan dichos UNA vez
        No se puede cotizar en:  los descartados, con el motivo
        → Siguiente pregunta:    una sola cosa

    POR QUÉ AGRUPAR LOS FALTANTES: la versión anterior repetía los mismos
    cuatro campos en los cuatro carriers voluntarios, con "(preguntar al
    cliente)" cada vez. Dieciséis repeticiones para transmitir cuatro datos.

    Si los mismos campos bloquean a varios carriers, se nombran los carriers
    en una frase y los campos una sola vez.
    """
    o: list[str] = []

    def r(clave: str, **kw: object) -> str:
        return RESUMEN[clave][idioma].format(**kw)

    if not (res.elegibles or res.con_condiciones or res.indeterminados):
        o.append(r("sin_opciones"))
    else:
        if res.elegibles:
            nombres = _y([x.carrier for x in res.elegibles], idioma)
            o.append(f"{r('listo')}: {nombres}")

        for x in res.con_condiciones:
            conds = " · ".join(_t(CONDICIONES, c, idioma) for c in x.condiciones)
            o.append(f"{r('condiciones')}: {x.carrier} — {conds}")

        if res.indeterminados:
            # Solo los que BLOQUEAN. Lo que afecta la forma de pago va en
            # su propia línea: no abre opciones nuevas, condiciona las que
            # ya existen. Mezclarlos hace pensar que el NPC desbloquea
            # carriers, y no es así.
            campos: list[str] = []
            for x in res.indeterminados:
                for f in x.faltantes:
                    if (
                        f.tipo is not TipoFaltante.AFECTA_FORMA_DE_PAGO
                        and f.campo not in campos
                    ):
                        campos.append(f.campo)
            if not campos:
                return "\n".join(o).strip()
            carriers = _y([x.carrier for x in res.indeterminados], idioma)
            # Cada campo con inicial en mayúscula: son etiquetas de un
            # listado, no parte de una frase corrida.
            #
            # Se usa _inicial_mayuscula y no .capitalize() porque este
            # último pasa TODO lo demás a minúscula y destroza las siglas:
            # "Puntos SDIP" quedaba como "Puntos sdip", y "(DUI)" como
            # "(dui)". En un dominio lleno de siglas eso importa.
            etiquetas = " · ".join(
                _inicial_mayuscula(_t(CAMPOS, c, idioma)) for c in campos
            )
            o.append(r("para_determinar", carriers=carriers) + ":")
            o.append("  " + etiquetas)

    if res.descartados:
        # Si TODOS caen por lo mismo, se dice una vez. Repetir "vehículo con
        # título salvage" ocho veces no agrega información: agrega ruido y
        # hace que el lector deje de leer.
        motivos_por_carrier = {
            tuple(x.motivos) for x in res.descartados
        }
        todos_caen = len(res.descartados) == len(CARRIERS_TOTAL)
        o.append("")
        if todos_caen and len(motivos_por_carrier) == 1:
            unico = next(iter(motivos_por_carrier))
            motivos = " · ".join(_t(MOTIVOS, m, idioma) for m in unico)
            o.append(f"{r('no_cotiza_todos')}: {motivos}")
        else:
            o.append(r("no_cotiza") + ":")
            for x in res.descartados:
                motivos = " · ".join(_t(MOTIVOS, m, idioma) for m in x.motivos)
                o.append(f"  {x.carrier} — {motivos}")

    # Los faltantes que no bloquean la elegibilidad pero sí hacen falta
    # antes de cotizar (hoy: el historial de NPC, que decide si el cliente
    # puede pagar en cuotas). Van aparte porque la acción es distinta: no
    # abren opciones nuevas, condicionan la cotización de las que ya hay.
    pago: list[str] = []
    for x in (*res.elegibles, *res.con_condiciones, *res.indeterminados):
        for f in x.faltantes:
            if f.tipo is TipoFaltante.AFECTA_FORMA_DE_PAGO and f.campo not in pago:
                pago.append(f.campo)
    # Los básicos van SIEMPRE, aunque ningún carrier vivo los necesite para
    # decidir. Un CSR los tiene que anotar igual: son la información mínima
    # antes de que una cotización pueda armarse.
    #
    # Se muestran los que no aparecieron ya en el bloque de bloqueantes,
    # para no repetirlos.
    ya_pedidos: set[str] = set()
    for x in res.indeterminados:
        ya_pedidos.update(f.campo for f in x.faltantes)
    pendientes_basicos = [c for c in res.basicos_faltantes if c not in ya_pedidos]
    if pendientes_basicos:
        o.append("")
        etiquetas_b = " · ".join(
            _inicial_mayuscula(_t(CAMPOS, c, idioma)) for c in pendientes_basicos
        )
        o.append(f"{r('basicos')}: {etiquetas_b}")

    if pago:
        o.append("")
        etiquetas_pago = " · ".join(
            _inicial_mayuscula(_t(CAMPOS, c, idioma)) for c in pago
        )
        o.append(f"{r('antes_cotizar')}: {etiquetas_pago}")

    if res.banderas_globales:
        o.append("")
        o.append(f"{_t(ETIQUETAS, 'banderas', idioma)}:")
        o.extend(f"  · {_t(BANDERAS, b, idioma)}" for b in res.banderas_globales)

    if res.siguiente_pregunta:
        o.append("")
        campo = _t(CAMPOS, res.siguiente_pregunta, idioma)
        o.append(f"→ {_t(ETIQUETAS, 'siguiente', idioma)}: {campo}")

    return "\n".join(o).strip()


def redactar(res: ResultadoEvaluacion, idioma: Idioma = "es") -> str:
    """Desglose por carrier. Modo --detalle.

    Muestra carrier por carrier, pero SIN repetir "(preguntar al cliente)"
    en cada campo: esa etiqueta se dice una vez en el encabezado de la
    sección. Antes aparecía cuatro veces por carrier y cuatro carriers,
    o sea dieciséis veces en una sola pantalla.

    La vista de primera pantalla es `resumen()`. Esta es para cuando alguien
    quiere ver por qué cada carrier quedó donde quedó.
    """
    o: list[str] = []

    def seccion(clave: str, items: list[ResultadoCarrier], detalle) -> None:
        if not items:
            return
        o.append(f"{_t(ETIQUETAS, clave, idioma)}:")
        for x in items:
            partes = detalle(x)
            texto = " · ".join(partes) if partes else ""
            o.append(f"  {x.carrier}" + (f" — {texto}" if texto else ""))
        o.append("")

    seccion(
        "elegibles", res.elegibles,
        lambda x: [_t(BANDERAS, b, idioma) for b in x.banderas],
    )
    seccion(
        "con_condiciones", res.con_condiciones,
        lambda x: [_t(CONDICIONES, c, idioma) for c in x.condiciones]
        + [_t(BANDERAS, b, idioma) for b in x.banderas],
    )
    seccion(
        "indeterminados", res.indeterminados,
        lambda x: [_t(CAMPOS, f.campo, idioma) for f in x.faltantes],
    )
    seccion(
        "descartados", res.descartados,
        lambda x: [_t(MOTIVOS, m, idioma) for m in x.motivos],
    )

    if res.banderas_globales:
        o.append(f"{_t(ETIQUETAS, 'banderas', idioma)}:")
        o.extend(f"  · {_t(BANDERAS, b, idioma)}" for b in res.banderas_globales)
        o.append("")

    if not res.hay_opciones:
        o.append(_t(ETIQUETAS, "sin_opciones", idioma))

    if res.siguiente_pregunta:
        campo = _t(CAMPOS, res.siguiente_pregunta, idioma)
        o.append(f"→ {_t(ETIQUETAS, 'siguiente', idioma)}: {campo}")

    return "\n".join(o).rstrip()


def campos_sin_traducir() -> list[str]:
    """Campos del perfil que no tienen entrada en CAMPOS.

    Se llama desde las pruebas. Sin esto, agregar un campo al perfil y
    olvidar su traducción hace que el CSR vea `anios_licencia_extranjera`
    en pantalla en vez de texto legible.
    """
    return [
        f.name
        for f in fields(PerfilCliente)
        if f.name != "id_caso" and f.name not in CAMPOS
    ]


def cobertura_de_traducciones() -> list[str]:
    """Códigos sin traducción en algún idioma.

    Se llama desde las pruebas. Sin esto, agregar un código nuevo al motor y
    olvidar su traducción pasa desapercibido hasta que un CSR ve algo como
    `modelo_inelegible` en pantalla.
    """
    faltantes: list[str] = []
    tablas: list[tuple[Any, dict[Any, dict[Idioma, str]]]] = [
        (MotivoDescarte, MOTIVOS),
        (Condicion, CONDICIONES),
        (Bandera, BANDERAS),
    ]
    for enum_cls, tabla in tablas:
        for codigo in enum_cls:
            entrada = tabla.get(codigo)
            if not entrada:
                faltantes.append(f"{enum_cls.__name__}.{codigo.name}: sin entrada")
            else:
                faltantes.extend(
                    f"{enum_cls.__name__}.{codigo.name}: falta '{idi}'"
                    for idi in ("es", "en")
                    if not entrada.get(idi)
                )
    return faltantes


__all__ = [
    "campos_sin_traducir",
    "cobertura_de_traducciones",
    "redactar",
    "resumen",
]
