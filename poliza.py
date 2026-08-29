"""
poliza.py — Evalúa una póliza con varios conductores.

FASE 3, PASO 5.

LA REGLA, EN UNA LÍNEA
----------------------
La póliza entra donde entran TODOS los conductores.

No es una simplificación: es como funciona el mercado. Las aseguradoras no
pueden compartimentar el riesgo entre conductores individuales de una misma
póliza, así que el historial de cada uno afecta al conjunto. Un conductor
con mal historial puede sacar la póliza entera de un carrier.

Y por eso importa preguntar con quién vive el cliente: la mayoría de
aseguradoras exige que todos los miembros licenciados del hogar estén
listados. No hacerlo puede terminar en reclamos negados o cancelación.

LO QUE APORTA MÁS QUE LA INTERSECCIÓN
--------------------------------------
Decir "la póliza no entra a MAPFRE" es la mitad de la respuesta. La otra
mitad es QUIÉN la está bloqueando, y si excluirlo la desbloquea.

Los conductores excluidos son la salida estándar, y ya hay reglas por
carrier: MAPFRE y Travelers permiten máximo 1 exclusión, Plymouth Rock
ninguna, y el resto sujeto a que el ratio de carros por conductor tenga
sentido.

Por eso el resultado incluye tres cosas:
  1. Dónde entra con todos los conductores
  2. Quién bloquea cada carrier
  3. Dónde entraría excluyendo al bloqueador, si ese carrier lo permite

Es la misma lógica de los cuatro estados del motor: no basta decir que no,
hay que decir bajo qué condición sí.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from motor import Estado, ResultadoEvaluacion, TipoFaltante, evaluar
from perfil_cliente import PerfilCliente
from reglas_carriers import (
    CARRIERS,
    Bandera,
    Condicion,
    CriteriosCarrier,
    MotivoDescarte,
)
from traducciones import (
    BANDERAS,
    CAMPOS,
    CONDICIONES,
    MOTIVOS,
    _inicial_mayuscula,
    _t,
    _y,
)

# Máximo de conductores que se pueden excluir en total. Ningún carrier de la
# tabla permite más de uno, pero se deja como constante para que el día que
# aparezca uno que sí, sea un cambio de número.
MAX_EXCLUSIONES_CONSIDERADAS = 1


@dataclass
class ResultadoCarrierPoliza:
    """Cómo queda un carrier frente a la póliza completa."""

    carrier: str
    estado: Estado
    # Nombre del conductor que lo bloquea, y por qué. Vacío si nadie bloquea.
    bloqueadores: dict[str, list[MotivoDescarte]] = field(default_factory=dict)
    condiciones: list[Condicion] = field(default_factory=list)
    # Si excluir a UN conductor desbloquearía el carrier, cuál sería.
    desbloquea_excluyendo: str | None = None
    permite_exclusion: bool = False


@dataclass
class ResultadoPoliza:
    conductores: list[str]
    # Banderas de revisión humana y campos que hacen falta antes de cotizar,
    # agregados de todos los conductores. Un resultado individual ya los
    # mostraba; la póliza los perdía, y son justo la información que un CSR
    # necesita antes de llamar al cliente.
    banderas: list[Bandera] = field(default_factory=list)
    antes_de_cotizar: list[str] = field(default_factory=list)
    elegibles: list[ResultadoCarrierPoliza] = field(default_factory=list)
    con_condiciones: list[ResultadoCarrierPoliza] = field(default_factory=list)
    indeterminados: list[ResultadoCarrierPoliza] = field(default_factory=list)
    descartados: list[ResultadoCarrierPoliza] = field(default_factory=list)

    @property
    def hay_opciones(self) -> bool:
        return bool(self.elegibles or self.con_condiciones or self.indeterminados)

    @property
    def rescatables(self) -> list[ResultadoCarrierPoliza]:
        """Descartados que se desbloquearían excluyendo a un conductor."""
        return [
            r
            for r in self.descartados
            if r.desbloquea_excluyendo and r.permite_exclusion
        ]


def _estado_en(res: ResultadoEvaluacion, carrier: str) -> tuple[Estado, object]:
    for grupo, estado in (
        (res.elegibles, Estado.ELEGIBLE),
        (res.con_condiciones, Estado.ELEGIBLE_CON_CONDICIONES),
        (res.indeterminados, Estado.INDETERMINADO),
        (res.descartados, Estado.NO_ELEGIBLE),
    ):
        for r in grupo:
            if r.carrier == carrier:
                return estado, r
    raise AssertionError(carrier)


def _permite_exclusion(c: CriteriosCarrier) -> bool:
    """¿Este carrier acepta excluir a un conductor?

    `None` significa "permitido, sujeto a que el ratio tenga sentido" — se
    trata como permitido porque el ratio ya se evalúa aparte como bandera.
    """
    return c.max_conductores_excluidos is None or c.max_conductores_excluidos >= 1


def evaluar_poliza(conductores: dict[str, PerfilCliente]) -> ResultadoPoliza:
    """Evalúa una póliza con uno o más conductores.

    `conductores` es {nombre del caso: perfil}. Con un solo conductor el
    resultado equivale al del motor: la intersección de un conjunto es él
    mismo, así que no hace falta un camino especial.
    """
    res = ResultadoPoliza(conductores=list(conductores))
    if not conductores:
        return res

    por_conductor = {n: evaluar(p) for n, p in conductores.items()}

    # Banderas y pendientes de pago, agregados de todos los conductores.
    for nombre, evaluacion in por_conductor.items():
        for b in evaluacion.banderas_globales:
            if b not in res.banderas:
                res.banderas.append(b)
        for grupo in (
            evaluacion.elegibles,
            evaluacion.con_condiciones,
            evaluacion.indeterminados,
        ):
            for rc in grupo:
                for f in rc.faltantes:
                    if f.tipo is TipoFaltante.AFECTA_FORMA_DE_PAGO:
                        etiqueta = f"{nombre}: {f.campo}"
                        if etiqueta not in res.antes_de_cotizar:
                            res.antes_de_cotizar.append(etiqueta)

    for c in CARRIERS:
        r = ResultadoCarrierPoliza(carrier=c.nombre, estado=Estado.ELEGIBLE)
        indeterminado = False

        for nombre, evaluacion in por_conductor.items():
            estado, detalle = _estado_en(evaluacion, c.nombre)
            if estado is Estado.NO_ELEGIBLE:
                r.bloqueadores[nombre] = list(detalle.motivos)  # type: ignore[attr-defined]
            elif estado is Estado.INDETERMINADO:
                indeterminado = True
            elif estado is Estado.ELEGIBLE_CON_CONDICIONES:
                for cond in detalle.condiciones:  # type: ignore[attr-defined]
                    if cond not in r.condiciones:
                        r.condiciones.append(cond)

        if r.bloqueadores:
            r.estado = Estado.NO_ELEGIBLE
            r.permite_exclusion = _permite_exclusion(c)
            # Si UN solo conductor bloquea y el carrier acepta exclusiones,
            # excluirlo desbloquea la póliza. Con dos o más bloqueadores no
            # alcanza: ningún carrier de la tabla permite más de una.
            if len(r.bloqueadores) <= MAX_EXCLUSIONES_CONSIDERADAS:
                r.desbloquea_excluyendo = next(iter(r.bloqueadores))
            res.descartados.append(r)
        elif indeterminado:
            r.estado = Estado.INDETERMINADO
            res.indeterminados.append(r)
        elif r.condiciones:
            r.estado = Estado.ELEGIBLE_CON_CONDICIONES
            res.con_condiciones.append(r)
        else:
            res.elegibles.append(r)

    return res


# ---------------------------------------------------------------------------
# Presentación
# ---------------------------------------------------------------------------

TEXTOS: dict[str, dict[str, str]] = {
    "titulo": {
        "es": "Póliza con {n} conductores: {nombres}",
        "en": "Policy with {n} drivers: {nombres}",
    },
    "titulo_uno": {
        "es": "Póliza con 1 conductor: {nombres}",
        "en": "Policy with 1 driver: {nombres}",
    },
    "entra": {"es": "Entra en", "en": "Eligible with"},
    "condiciones": {"es": "Con condiciones", "en": "With conditions"},
    "falta": {"es": "Falta información para", "en": "Missing information for"},
    "fuera": {"es": "Fuera de", "en": "Not eligible with"},
    "sin_opciones": {
        "es": "Ningún carrier acepta la póliza completa",
        "en": "No carrier accepts the full policy",
    },
    "rescatable": {
        "es": "Excluyendo a {quien} se abriría",
        "en": "Excluding {quien} would open up",
    },
    "no_excluible": {
        "es": "(este carrier no permite exclusiones)",
        "en": "(this carrier does not allow exclusions)",
    },
    "antes": {
        "es": "Antes de cotizar hay que confirmar",
        "en": "Before quoting, confirm",
    },
    "revisar": {"es": "Para revisar", "en": "For review"},
}


def redactar_poliza(res: ResultadoPoliza, idioma: str = "es") -> str:
    """Resultado de la póliza, en el mismo formato que el resumen individual."""
    o: list[str] = []

    def t(clave: str, **kw: object) -> str:
        return TEXTOS[clave][idioma].format(**kw)

    nombres = _y(res.conductores, idioma)
    clave = "titulo_uno" if len(res.conductores) == 1 else "titulo"
    o.append(t(clave, n=len(res.conductores), nombres=nombres))
    o.append("")

    if res.elegibles:
        o.append(f"{t('entra')}: {_y([r.carrier for r in res.elegibles], idioma)}")
    for r in res.con_condiciones:
        conds = " · ".join(_t(CONDICIONES, c, idioma) for c in r.condiciones)
        o.append(f"{t('condiciones')}: {r.carrier} — {conds}")
    if res.indeterminados:
        lista = _y([r.carrier for r in res.indeterminados], idioma)
        o.append(f"{t('falta')}: {lista}")

    if not res.hay_opciones:
        o.append(t("sin_opciones"))

    # Los descartados se agrupan POR CONDUCTOR que bloquea: es la
    # información accionable. Saber que "MAPFRE dice no" sirve poco; saber
    # que "conductor2 bloquea MAPFRE, Plymouth Rock y Travelers" dice
    # exactamente sobre quién hay que decidir.
    if res.descartados:
        o.append("")
        por_bloqueador: dict[str, list[ResultadoCarrierPoliza]] = {}
        for r in res.descartados:
            clave_b = _y(sorted(r.bloqueadores), idioma)
            por_bloqueador.setdefault(clave_b, []).append(r)

        for quien, carriers in por_bloqueador.items():
            lista = _y([r.carrier for r in carriers], idioma)
            o.append(f"{t('fuera')} {lista}:")
            motivos: list[str] = []
            for r in carriers:
                for ms in r.bloqueadores.values():
                    for m in ms:
                        texto = _t(MOTIVOS, m, idioma)
                        if texto not in motivos:
                            motivos.append(texto)
            o.append(f"  {quien} — {' · '.join(motivos)}")

    # Qué se desbloquearía excluyendo a alguien. Convierte un "no se puede"
    # en una decisión: vale la pena excluir a este conductor o no.
    rescatables = res.rescatables
    if rescatables:
        o.append("")
        por_quien: dict[str, list[str]] = {}
        for r in rescatables:
            if r.desbloquea_excluyendo:
                por_quien.setdefault(r.desbloquea_excluyendo, []).append(r.carrier)
        for quien, nombres_carriers in por_quien.items():
            o.append(
                _inicial_mayuscula(t("rescatable", quien=quien))
                + f": {_y(nombres_carriers, idioma)}"
            )

    no_excluibles = [
        r
        for r in res.descartados
        if r.desbloquea_excluyendo and not r.permite_exclusion
    ]
    if no_excluibles:
        lista = _y([r.carrier for r in no_excluibles], idioma)
        o.append(f"  {lista} {t('no_excluible')}")

    if res.antes_de_cotizar:
        o.append("")
        o.append(f"{t('antes')}:")
        for entrada in res.antes_de_cotizar:
            quien, campo = entrada.split(": ", 1)
            o.append(f"  {quien} — {_inicial_mayuscula(_t(CAMPOS, campo, idioma))}")

    if res.banderas:
        o.append("")
        o.append(f"{t('revisar')}:")
        o.extend(f"  · {_t(BANDERAS, b, idioma)}" for b in res.banderas)

    return "\n".join(o).strip()
