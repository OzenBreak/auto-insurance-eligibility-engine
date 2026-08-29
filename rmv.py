"""
rmv.py — Cálculos deterministas sobre los datos del RMV.

FASE 1, PASO 2.

POR QUÉ EXISTE ESTE MÓDULO
--------------------------
Tres datos que el motor necesita NO se le preguntan al cliente: se calculan
a partir de lo que el RMV ya muestra en pantalla.

    millaje anual        <- odómetro de dos inspecciones (pestaña Inspections)
    años de experiencia  <- primera licencia real (pestaña Licensing -> Licenses)
    lapsos de cobertura  <- fechas de términos (pestaña SDIP -> Insurance Policies)

Ninguno de los tres está documentado en el binding guide. El guide dice
"annual mileage estimate [use RMV to confirm]" y ahí termina: alguien sabía
que se podía, pero no cómo. Se aprenden mirando a otro CSR hacerlo.

CERO IA AQUÍ. Son restas entre fechas y números. Un LLM haciendo esto sería
más lento, más caro y no determinista — el "error común" de saltar al paso
caro cuando el barato lo resuelve mejor.

Cada función devuelve el resultado Y su trazabilidad (qué registros usó),
para que el CSR pueda verificar el número contra la pantalla en vez de
confiar a ciegas.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

# Toda fecha "hoy" se resuelve en la zona horaria de Massachusetts, no en la
# del equipo que corre el código. Ruff (DTZ011) marcó el uso de date.today().
# No es cosmético: el reloj de 6 años del SDIP y las fechas efectivas de
# póliza se cuentan en días. Un servidor en Bogotá y uno en Boston pueden
# diferir en un día, y un día decide si un incidente ya se cayó del récord.
ZONA_MA = ZoneInfo("America/New_York")


def hoy_ma() -> date:
    """Fecha actual en Massachusetts."""
    return datetime.now(tz=ZONA_MA).date()


# ---------------------------------------------------------------------------
# Registros del RMV — un dataclass por tabla que se lee en pantalla
# ---------------------------------------------------------------------------


@dataclass
class Inspeccion:
    """Fila de Vehicles -> Inspections."""

    fecha: date
    odometro: int
    tipo: str = "Initial"  # Initial, Reinspection, ... (APTNC si aplica)
    aprobo: bool = True


@dataclass
class RegistroLicencia:
    """Fila de Licensing -> Licenses (License History)."""

    fecha_emision: date
    tipo: str  # "Class D License", "Class D Permit", ...
    categoria: str  # "Class D License", "Junior Operator License", ...
    issue_type: str  # "New Issuance", "Renewal", "Amendment", "Reinstatement"


@dataclass
class PolizaRMV:
    """Fila de SDIP -> Insurance Policies."""

    efectiva: date
    expira: date
    cancelada: date | None = None
    motivo_cancelacion: str | None = None  # "Non-Payment", "Other", ...
    prima_impaga: float = 0.0

    @property
    def fin_real_de_cobertura(self) -> date:
        """La cobertura termina cuando se cancela, no cuando expira el término.

        Detalle que parece menor y no lo es: en el ejemplo hay una póliza
        con término hasta jun-2023 cancelada en abr-2023. Usar la fecha de
        expiración inflaría la cobertura continua en dos meses y podría
        hacer elegible a alguien que no lo es.
        """
        return self.cancelada or self.expira

    @property
    def es_npc(self) -> bool:
        return (self.motivo_cancelacion or "").strip().lower() == "non-payment"


# ---------------------------------------------------------------------------
# Resultados — cada uno lleva su propia trazabilidad
# ---------------------------------------------------------------------------


@dataclass
class ResultadoMillaje:
    millaje_anual: int | None
    fecha_inicial: date | None = None
    fecha_final: date | None = None
    millas_recorridas: int | None = None
    dias: int | None = None
    advertencia: str | None = None


@dataclass
class ResultadoExperiencia:
    anios: float | None
    fecha_primera_licencia: date | None = None
    ignorados: list[str] | None = None
    advertencia: str | None = None


@dataclass
class ResultadoCobertura:
    meses_continuos: int
    dias_lapso_actual: int | None  # None = nunca tuvo cobertura
    npc_ultimos_24_meses: bool
    npc_ultimos_12_meses: int
    lapsos: list[dict[str, object]] | None = None


# ---------------------------------------------------------------------------
# 1. Millaje anual
# ---------------------------------------------------------------------------

DIAS_MINIMOS_ENTRE_INSPECCIONES = 180


def calcular_millaje_anual(
    inspecciones: list[Inspeccion],
    dias_minimos: int = DIAS_MINIMOS_ENTRE_INSPECCIONES,
) -> ResultadoMillaje:
    """Millaje anual a partir de dos lecturas de odómetro.

    TRAMPA REAL, encontrada en el ejemplo del RMV: hay dos inspecciones a
    cuatro días de distancia (una falló el 17-ago-2023, la reinspección pasó
    el 21-ago-2023). Anualizar 440 millas recorridas en 4 días da más de
    40.000 millas/año — un número absurdo que dispararía la bandera de TNC
    en un cliente perfectamente normal.

    Por eso se exige una separación mínima entre las dos lecturas. Se toma
    la inspección más reciente y se busca hacia atrás la primera que esté
    suficientemente separada.

    Nota operativa: superar 25.000 millas/año NO significa que el cliente
    haga rideshare. Es bandera de revisión, no regla — quien revisa los
    quotes suele preguntar por ello.
    """
    validas = sorted(
        [i for i in inspecciones if i.odometro is not None],
        key=lambda i: i.fecha,
        reverse=True,
    )
    if len(validas) < 2:
        return ResultadoMillaje(
            None, advertencia="Se necesitan al menos 2 inspecciones"
        )

    reciente = validas[0]
    anterior = next(
        (i for i in validas[1:] if (reciente.fecha - i.fecha).days >= dias_minimos),
        None,
    )
    if anterior is None:
        return ResultadoMillaje(
            None,
            advertencia=f"No hay dos inspecciones separadas por {dias_minimos}+ días",
        )

    dias = (reciente.fecha - anterior.fecha).days
    millas = reciente.odometro - anterior.odometro

    if millas < 0:
        # El odómetro no puede retroceder. Si retrocede es error de captura
        # o manipulación — señal de fraude que un humano debe mirar.
        return ResultadoMillaje(
            None,
            fecha_inicial=anterior.fecha,
            fecha_final=reciente.fecha,
            millas_recorridas=millas,
            dias=dias,
            advertencia="ODOMETRO_RETROCEDE — revisar manualmente",
        )

    anual = round(millas * 365 / dias)
    aviso = (
        "Supera 25.000 millas/año — confirmar uso del vehículo"
        if anual > 25_000
        else None
    )

    return ResultadoMillaje(anual, anterior.fecha, reciente.fecha, millas, dias, aviso)


# ---------------------------------------------------------------------------
# 2. Años de experiencia
# ---------------------------------------------------------------------------

CATEGORIAS_QUE_NO_CUENTAN = {"junior operator license"}
TIPOS_QUE_NO_CUENTAN = {"class d permit", "learner permit", "permit"}


def calcular_anios_experiencia(
    licencias: list[RegistroLicencia],
    a_fecha: date | None = None,
) -> ResultadoExperiencia:
    """Años licenciado, contando desde la primera licencia REAL.

    Dos reglas de negocio metidas aquí, ambas confirmadas por Carlos:

    1. Los permits y las Junior Operator License NO cuentan. En el ejemplo
       hay un Class D Permit / Junior Operator de jun-2018 y la primera
       Class D License real de nov-2019. Contar desde 2018 daría año y medio
       de más — suficiente para cruzar el umbral de 6 años de las voluntarias
       y colocar a alguien donde no califica.

    2. Las SUSPENSIONES NO rompen la cuenta. El ejemplo tiene dos períodos
       suspendido (nov-2023 a ene-2024, may-2024 a jul-2024). La definición
       oficial del SDIP habla de estar "activamente licenciado" durante los
       6 años, lo que sugeriría que sí las rompe. Carlos confirmó que en la
       práctica no: se toma la primera licencia y se ignoran las suspensiones,
       sin problemas con las compañías.

    Verificación cruzada disponible: el SDIP report también muestra los años
    de experiencia. Si los dos números no coinciden, gana el SDIP report y
    hay que revisar por qué.
    """
    hoy = a_fecha or hoy_ma()
    reales, ignorados = [], []

    for lic in licencias:
        if (lic.categoria or "").strip().lower() in CATEGORIAS_QUE_NO_CUENTAN or (
            lic.tipo or ""
        ).strip().lower() in TIPOS_QUE_NO_CUENTAN:
            ignorados.append(f"{lic.fecha_emision} {lic.tipo} / {lic.categoria}")
        else:
            reales.append(lic)

    if not reales:
        return ResultadoExperiencia(
            None,
            ignorados=ignorados,
            advertencia="Sin licencia real: solo permits o junior operator",
        )

    primera = min(reales, key=lambda x: x.fecha_emision).fecha_emision
    anios = round((hoy - primera).days / 365.25, 2)
    return ResultadoExperiencia(anios, primera, ignorados)


# ---------------------------------------------------------------------------
# 3. Cobertura continua, lapsos y NPC
# ---------------------------------------------------------------------------


def analizar_cobertura(
    polizas: list[PolizaRMV],
    a_fecha: date | None = None,
) -> ResultadoCobertura:
    """Cobertura continua, lapso actual y conteo de NPC.

    Sale todo del RMV. No se le pregunta al cliente "¿tuviste seguro
    continuo?" — se ordenan los términos y se miden los huecos.

    El NPC se lee directo de la columna Cancel Reason. El conteo de 12 meses
    existe solo para la excepción de Progressive y Bristol West.
    """
    hoy = a_fecha or hoy_ma()
    if not polizas:
        return ResultadoCobertura(
            meses_continuos=0,
            dias_lapso_actual=None,
            npc_ultimos_24_meses=False,
            npc_ultimos_12_meses=0,
            lapsos=[],
        )

    ordenadas = sorted(polizas, key=lambda p: p.efectiva)

    # Lapsos entre términos consecutivos
    lapsos = []
    fin_anterior = None
    for p in ordenadas:
        if fin_anterior and p.efectiva > fin_anterior:
            dias = (p.efectiva - fin_anterior).days
            if dias > 0:
                lapsos.append(
                    {"desde": fin_anterior, "hasta": p.efectiva, "dias": dias}
                )
        fin_anterior = (
            max(fin_anterior, p.fin_real_de_cobertura)
            if fin_anterior
            else p.fin_real_de_cobertura
        )

    # Lapso vigente: desde el fin de la última cobertura hasta hoy
    ultimo_fin = max(p.fin_real_de_cobertura for p in ordenadas)
    dias_lapso = max((hoy - ultimo_fin).days, 0) if ultimo_fin < hoy else 0

    # Cobertura continua hacia atrás desde el final: se corta en el primer hueco
    inicio_tramo = ultimo_fin
    for p in sorted(ordenadas, key=lambda p: p.fin_real_de_cobertura, reverse=True):
        if (
            p.fin_real_de_cobertura >= inicio_tramo - timedelta(days=1)
            or p.expira >= inicio_tramo
        ):
            inicio_tramo = min(inicio_tramo, p.efectiva)
    meses = max(round((ultimo_fin - inicio_tramo).days / 30.44), 0)

    # Se extraen las FECHAS, no las pólizas: así el tipo es `date` y no
    # `date | None`. mypy señaló esto y tenía razón — el filtro de arriba
    # protege en tiempo de ejecución, pero si alguien lo quita al refactorizar
    # el error aparece en producción y no antes.
    fechas_npc = [p.cancelada for p in ordenadas if p.es_npc and p.cancelada]
    npc_24 = any((hoy - f).days <= 730 for f in fechas_npc)
    npc_12 = sum(1 for f in fechas_npc if (hoy - f).days <= 365)

    return ResultadoCobertura(meses, dias_lapso, npc_24, npc_12, lapsos)
