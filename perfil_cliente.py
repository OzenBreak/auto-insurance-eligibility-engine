"""
perfil_cliente.py — Estructura de datos del motor de underwriting.

FASE 1, PASO 1.

PRINCIPIO CENTRAL: todo campo es Optional y su valor por defecto es None.

    None  = "no se ha averiguado"  -> el motor lo pide
    valor = "dato confirmado"      -> la regla se puede evaluar

POR QUÉ: un booleano en False es indistinguible de un campo sin preguntar.
Sin esta distinción el motor diría "no elegible" cuando la respuesta correcta
es "falta información" — y mandaría al MAIP negocio que sí era colocable.

SEGUNDO PRINCIPIO: se guarda el dato CRUDO tal como aparece en el RMV, no la
categoría. Se guarda el odómetro y las fechas, no "millaje alto". La
categorización vive en las reglas. Si un carrier cambia un umbral, se toca
la regla y no hay que recapturar ningún perfil.

TERCER PRINCIPIO: este módulo no devuelve texto legible, solo datos y códigos.
El motor bilingüe depende de eso — ver `motor.py`.

RESTRICCIÓN NO NEGOCIABLE: cero datos reales de clientes.
"""

from dataclasses import dataclass, fields
from enum import Enum

# ---------------------------------------------------------------------------
# SDIP — el punto donde la primera versión de este archivo tenía un bug grave
# ---------------------------------------------------------------------------
#
# La columna "Rating" del RMV muestra un número que NO siempre son puntos:
#
#     99  = Excellent Driver Discount Plus  (6+ años, cero incidentes en 6)
#     98  = Excellent Driver Discount       (5+ años, cero incidentes en 5)
#     0-45 = puntos reales de recargo, donde más alto es peor
#
# Si se guarda como un entero simple y la regla evalúa `sdip <= 4`, entonces
# un cliente con 99 — el MEJOR conductor posible — sería rechazado por los
# cuatro carriers voluntarios. Es el error más caro que este motor podría
# cometer, y es silencioso: nadie lo nota hasta que se pierde el negocio.
#
# Solución: se guarda el valor tal cual se ve en pantalla, y una propiedad
# derivada traduce a "puntos efectivos" para que las reglas comparen peras
# con peras.

CODIGO_EXCELLENT_PLUS = 99
CODIGO_EXCELLENT = 98
SDIP_PUNTOS_MAXIMO = 45  # rango oficial del MRB: 00 a 45


class TipoLicencia(str, Enum):
    MA = "massachusetts"
    OUT_OF_STATE = "fuera_de_estado"
    FOREIGN = "extranjera"


class TipoVehiculo(str, Enum):
    """Se lee directo del RMV, pestaña Vehicles -> Title, columna Type.

    No se le pregunta al cliente. Muchos clientes no saben que su carro
    tiene título reconstruido.
    """

    CLEAR = "clear"
    SALVAGE = "salvage"
    RECONSTRUIDO = "reconstructed"


@dataclass
class PerfilCliente:
    """Todo lo que el motor necesita para evaluar los 8 carriers.

    Los campos están marcados con su ORIGEN, porque de eso depende si el bot
    debe preguntar o simplemente leer:

        [RMV]      se consulta en el RMV
        [CALC]     se calcula a partir del RMV (ver rmv.py)
        [PREGUNTA] hay que preguntárselo al cliente
        [CSR]      lo decide o lo sabe el CSR
    """

    # --- Licencia y experiencia -------------------------------------------
    tipo_licencia: TipoLicencia | None = None  # [RMV] License State
    anios_experiencia: float | None = None  # [CALC] desde License History

    # Para voluntarias solo cuenta con traducción oficial (Evette / Dorchester).
    # Para Progressive y Bristol West basta que el cliente lo mencione.
    # CRÉDITO POR LICENCIA EXTRANJERA — es ACUMULATIVO, no sustitutivo.
    #
    # Ejemplo confirmado (10 ago 2026): 1 año de licencia de MA + 5 años de
    # licencia extranjera traducida = 6 años totales, que alcanza el mínimo
    # de las voluntarias.
    #
    # Dos requisitos, ambos obligatorios:
    #   - mínimo 1 año de historial de licencia de MA
    #   - licencia extranjera traducida oficialmente (Evette / Dorchester)
    #
    # Travelers NO lo acepta ni con traducción.
    anios_licencia_extranjera: float | None = None          # [CSR]
    tiene_traduccion_oficial: bool | None = None            # [CSR]

    # Progressive y Bristol West: basta que el cliente declare en la llamada
    # cuándo obtuvo su primera licencia ("tuve licencia a los 18", "saqué
    # licencia en el 2015"), más nota en el CRM.
    declaro_primera_licencia_en_llamada: bool | None = None  # [CSR]

    # --- SDIP --------------------------------------------------------------
    # Valor tal como aparece en RMV -> SDIP -> Inquiries, columna Rating.
    # Puede ser 99, 98, o un puntaje de 0 a 45. NO normalizar al guardar.
    sdip_rating: int | None = None  # [RMV]

    # El documento lista las violaciones mayores aparte del número. Carlos
    # aclaró que para COTIZAR manda el número; la cláusula de violaciones es
    # guía de servicio al cliente. Se guarda igual porque el caso borde
    # existe: un DUI viejo reducido por "Clean in 3" llega a 4 puntos y
    # pasaría un chequeo ingenuo. Ver PENDIENTE_CONFIRMAR en reglas.
    tiene_violacion_mayor: bool | None = None  # [RMV] SDIP -> Claims

    # VENTANA DE 6 AÑOS, no de 3. El documento dice "no more than 3 in the
    # past 3 years", pero la práctica confirmada es máximo 2 en los últimos
    # 6 años. La ventana coincide con el reloj del SDIP, que también es de 6.
    siniestros_ultimos_6_anios: int | None = None  # [RMV] SDIP -> Claims
    tiene_siniestro_de_alto_valor: bool | None = None

    # $15.000 USD es el máximo POR AÑO. Repartido durante el año no genera
    # problema. el supervisor de underwriting: el monto es solo UNA PARTE de la evaluación, así que
    # levanta bandera de revisión y no descarta automáticamente.
    valor_total_siniestros_anual: int | None = None  # [RMV] + juicio

    # --- Historial de pago (NPC) ------------------------------------------
    npc_ultimos_24_meses: bool | None = None  # [CALC] Cancel Reason
    npc_ultimos_12_meses: int | None = None

    # Cuántos meses hace del NPC más reciente. Con este dato las dos
    # ventanas anteriores se deducen solas: "hace 3 años" son 36 meses, o
    # sea fuera de 12 y fuera de 24.
    #
    # Sin él, decir "1 NPC hace 3 años" dejaba abierta la pregunta de los
    # 24 meses, porque cero en 12 no implica cero en 24.
    meses_desde_ultimo_npc: int | None = None  # [CALC]
    tiene_historial_en_rmv: bool | None = None  # [RMV] Insurance Policies

    # Solo para la excepción de Progressive y Bristol West.
    # OJO: HO4 no cuenta. Está escrito así en el documento.
    tiene_poliza_propiedad_global: bool | None = None  # [CSR]
    puede_pagar_100_por_ciento: bool | None = None  # [PREGUNTA]

    # --- Historial de seguro ------------------------------------------------
    meses_cobertura_continua: int | None = None  # [CALC]
    dias_lapso_actual: int | None = None  # [CALC] None = sin cobertura previa

    # --- Vehículo ------------------------------------------------------------
    tipo_titulo: TipoVehiculo | None = None  # [RMV] Title -> Type
    marca_vehiculo: str | None = None  # [RMV] Vehicle Detail
    modelo_vehiculo: str | None = None  # [RMV]
    valor_vehiculo_nuevo: int | None = None  # [CSR] Cost New, USD
    millaje_anual: int | None = None  # [CALC] desde Inspections

    # Las restricciones de salvage y reconstruido aplican SOLO a cobertura
    # total. Sin este campo el motor rechazaría de más.
    quiere_cobertura_total: bool | None = None  # [PREGUNTA]

    # --- Uso y hogar ---------------------------------------------------------
    # Se pregunta SIEMPRE, aunque el RMV no muestre inspección APTNC: hay
    # gente que compra un carro que fue de Uber, y eso se resuelve con
    # reinspección. El dato del RMV confirma, no reemplaza la pregunta.
    usa_rideshare: bool | None = None  # [PREGUNTA]

    # "¿Con quién vive?" — si la aseguradora descubre un conviviente en edad
    # de manejar, lo agrega como asegurado y sube la prima. Preguntarlo
    # temprano evita el ajuste posterior.
    convivientes_en_edad_de_manejar: int | None = None  # [PREGUNTA]
    num_vehiculos: int | None = None  # [RMV] Vehicles
    num_conductores: int | None = None  # [CSR]
    conductores_excluidos: int | None = None  # [CSR]

    edad_conductor: int | None = None  # [RMV] Date of Birth
    estado_civil: str | None = None  # [PREGUNTA] solo si asegura cónyuge

    # --- Metadatos -----------------------------------------------------------
    id_caso: str = ""  # NUNCA un nombre real

    # ------------------------------------------------------------------
    # Derivados
    # ------------------------------------------------------------------

    @property
    def sdip_puntos_efectivos(self) -> int | None:
        """Convierte el rating del RMV a puntos comparables contra un umbral.

        99 y 98 son códigos de crédito, no puntajes: significan récord
        impecable. Se traducen a 0 puntos.

        Esta propiedad existe precisamente para que ninguna regla del motor
        tenga que acordarse de este detalle. Las reglas comparan
        `sdip_puntos_efectivos`, nunca `sdip_rating` directo.
        """
        if self.sdip_rating is None:
            return None
        if self.sdip_rating in (CODIGO_EXCELLENT_PLUS, CODIGO_EXCELLENT):
            return 0
        return self.sdip_rating

    @property
    def anios_experiencia_totales(self) -> float | None:
        """Experiencia de MA más el crédito extranjero, si aplica.

        El crédito SUMA a los años de MA, no los reemplaza. Ejemplo real:
        1 año de licencia de MA + 5 años de licencia extranjera traducida
        = 6 años totales, que alcanza el mínimo de las voluntarias.

        Solo cuenta si se cumplen los DOS requisitos:
          - al menos 1 año de historial de licencia de MA
          - licencia extranjera traducida oficialmente

        Las reglas comparan contra esta propiedad. Travelers es la excepción
        y evalúa solo los años de MA; esa distinción vive en el motor.
        """
        if self.anios_experiencia is None:
            return None
        if (
            self.anios_licencia_extranjera
            and self.tiene_traduccion_oficial
            and self.anios_experiencia >= 1
        ):
            return self.anios_experiencia + self.anios_licencia_extranjera
        return self.anios_experiencia

    @property
    def npc_12_deducido(self) -> int | None:
        """NPC en 12 meses, deduciendo de la antigüedad si se conoce."""
        if self.npc_ultimos_12_meses is not None:
            return self.npc_ultimos_12_meses
        if self.meses_desde_ultimo_npc is not None:
            return 0 if self.meses_desde_ultimo_npc > 12 else 1
        return None

    @property
    def npc_24_deducido(self) -> bool | None:
        """NPC en 24 meses, deduciendo lo que se puede deducir.

        POR QUÉ EXISTE: si hubo un NPC dentro de los últimos 12 meses,
        necesariamente hubo dentro de los 24 — doce meses está contenido en
        veinticuatro. No hace falta preguntarlo.

        Caso real que lo destapó: el usuario dijo "1 NPC hace 3 años" y el
        sistema seguía pidiendo el dato de 24 meses, cuando tres años cae
        claramente fuera de esa ventana.

        Se deduce solo hacia arriba (12 → 24). Al revés no se puede: saber
        que hubo NPC en 24 meses no dice si fue en los últimos 12.
        """
        if self.npc_ultimos_24_meses is not None:
            return self.npc_ultimos_24_meses
        # La antigüedad decide las dos ventanas de una vez.
        if self.meses_desde_ultimo_npc is not None:
            return self.meses_desde_ultimo_npc <= 24
        if self.npc_ultimos_12_meses:
            return True
        return None

    @property
    def tiene_cobertura_previa(self) -> bool | None:
        if self.meses_cobertura_continua is None:
            return None
        return self.meses_cobertura_continua > 0

    @property
    def ratio_vehiculos_por_conductor(self) -> float | None:
        """Señal de posible fraude, NO una regla de elegibilidad.

        Carlos lo definió así: alguien con 15 carros cambiándolos cada año
        es sospechoso. El documento dice "the car-to-driver ratio must make
        sense" sin definir un umbral, y no se va a inventar uno. El motor
        expone el número y levanta bandera de revisión humana.
        """
        if self.num_vehiculos is None or not self.num_conductores:
            return None
        return self.num_vehiculos / self.num_conductores

    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------

    def campos_faltantes(self) -> list[str]:
        """Campos todavía en None.

        Devuelve TODOS los faltantes. Cuáles son relevantes lo decide el
        motor según qué carriers sigan vivos: preguntar los 25 campos sería
        tan inútil como no preguntar nada.
        """
        return [
            f.name
            for f in fields(self)
            if f.name != "id_caso" and getattr(self, f.name) is None
        ]

    def esta_completo(self) -> bool:
        return not self.campos_faltantes()


# ---------------------------------------------------------------------------
# LO QUE ESTE MÓDULO DELIBERADAMENTE NO HACE
# ---------------------------------------------------------------------------
#
# 1. No valida rangos. La validación va en su propia capa; si el dataclass
#    empieza a tener opiniones deja de ser un contenedor de datos.
#
# 2. No codifica juicio humano. Dos reglas del documento son subjetivas y el
#    motor debe marcarlas para revisión en vez de fingir que las resuelve:
#      - "A high-dollar claim may disqualify a customer even with only 1 claim"
#      - "the car-to-driver ratio must make sense"
#
# 3. No cubre pólizas de propiedad. Van en su propio dataclass más adelante.
