"""
sesion.py — Conversación con memoria. Varios clientes a la vez.

FASE 3, PASO 2.

QUÉ RESUELVE
------------
Hasta acá, cada frase empezaba de cero. Si el bot pedía el SDIP y se lo
dabas, olvidaba todo lo anterior y evaluaba solo con eso.

Ahora cada mensaje se SUMA al perfil que ya existe. La conversación avanza:

    > Cliente de 8 years MA, 2 carros, 1 claim de 5420
      Listo para cotizar: MAIP, Progressive y Bristol West
      → Siguiente pregunta: puntos SDIP

    > SDIP 4, lleva 3 años con seguro sin lapsos, no tuvo NPC
      Listo para cotizar: MAPFRE, Plymouth Rock, Travelers, ...

DOS REGLAS DE FUSIÓN
--------------------
1. GANA LO ÚLTIMO. Si un turno contradice al anterior, se toma el nuevo:
   casi siempre es una corrección ("son 8 años... perdón, 18").

2. EL CAMBIO SE DICE EN VOZ ALTA. "Actualicé experiencia: 8 → 18". Nada
   cambia en silencio. Si el modelo extrajo mal y sobrescribió un dato
   bueno, hay que poder verlo en el momento, no descubrirlo al final.

VARIOS CLIENTES A LA VEZ
------------------------
Cada caso tiene nombre. `nuevo Maria` abre uno, `caso Juan` vuelve al otro.
Sin esto, los datos de un cliente se arrastran al siguiente — el peor error
posible en esta herramienta, y silencioso.

RESTRICCIÓN: nada se guarda en disco. Al cerrar, la sesión desaparece.
"""

from __future__ import annotations

import contextlib
import sys
import termios
from dataclasses import asdict, fields, replace

from extractor import MODELO_POR_DEFECTO, extraer, precalentar
from idioma import elegir_idioma
from motor import evaluar
from perfil_cliente import PerfilCliente
from poliza import evaluar_poliza, redactar_poliza
from preguntas import PREGUNTAS, parsear_valor, siguiente_campo_pendiente
from reglas_carriers import ORDEN_DE_PREGUNTAS
from reglas_editables import (
    cambiar_regla,
    edicion_habilitada,
    listar_reglas,
    ver_historial,
    verificar_pass,
)
from traducciones import CAMPOS, RESUMEN, _t, redactar, resumen

ANCHO = 70

TEXTOS: dict[str, dict[str, str]] = {
    "titulo": {"es": "ASISTENTE DE COTIZACIÓN", "en": "QUOTING ASSISTANT"},
    "ayuda": {
        "es": (
            "  Describe al cliente en lenguaje natural. Cada mensaje se suma\n"
            "  a lo anterior.\n\n"
            "  Comandos:\n"
            "    nuevo NOMBRE   abre un caso nuevo\n"
            "    caso NOMBRE    vuelve a un caso abierto\n"
            "    casos          lista los casos abiertos\n"
            "    perfil         muestra lo que se sabe del caso actual\n"
            "    detalle        desglose por carrier\n"
            "    borrar         borra el caso actual\n"
            "    poliza         evalúa todos los casos como UNA póliza\n"
            "    reglas [CARRIER]  ver las reglas vigentes\n"
            "    cambiar        modificar una regla (requiere contraseña)\n"
            "    historial      cambios hechos a las reglas\n"
            "    salir          termina"
        ),
        "en": (
            "  Describe the customer in plain language. Each message adds\n"
            "  to what came before.\n\n"
            "  Commands:\n"
            "    new NAME       open a new case\n"
            "    case NAME      switch to an open case\n"
            "    cases          list open cases\n"
            "    profile        show what is known about the current case\n"
            "    detail         per-carrier breakdown\n"
            "    clear          delete the current case\n"
            "    policy         evaluate all cases as ONE policy\n"
            "    rules [CARRIER]   view current rules\n"
            "    change         modify a rule (password required)\n"
            "    history        changes made to the rules\n"
            "    quit           exit"
        ),
    },
    "caso_actual": {"es": "Caso", "en": "Case"},
    "caso_nuevo": {"es": "Caso nuevo abierto", "en": "New case opened"},
    "caso_cambiado": {"es": "Ahora en el caso", "en": "Now on case"},
    "caso_borrado": {"es": "Caso borrado", "en": "Case deleted"},
    "no_existe": {"es": "No existe el caso", "en": "No such case"},
    "sin_casos": {"es": "No hay casos abiertos", "en": "No open cases"},
    "abiertos": {"es": "Casos abiertos", "en": "Open cases"},
    "datos": {"es": "datos", "en": "fields"},
    "nada_sabido": {
        "es": "Todavía no se sabe nada de este caso",
        "en": "Nothing known about this case yet",
    },
    "agregado": {"es": "Agregado", "en": "Added"},
    "actualizado": {"es": "Actualicé", "en": "Updated"},
    "nada_extraido": {
        "es": "No identifiqué ningún dato en ese mensaje",
        "en": "No data identified in that message",
    },
    "ya_sabido": {
        "es": "Eso ya estaba registrado, sin cambios",
        "en": "That was already on file, no changes",
    },
    "pensando": {"es": "  ...", "en": "  ..."},
    "adios": {"es": "Listo.", "en": "Done."},
    "cargando": {
        "es": "  Cargando el modelo, un momento...",
        "en": "  Loading the model, one moment...",
    },
    "modelo_listo": {"es": "  Modelo listo.", "en": "  Model ready."},
    "modelo_falla": {
        "es": "  No respondió el modelo. ¿Está Ollama corriendo?  ollama serve",
        "en": "  The model did not respond. Is Ollama running?  ollama serve",
    },
    "pista_pegar": {
        "es": "  (si pegaste varias líneas, escríbelas en una sola)",
        "en": "  (if you pasted several lines, put them on one line)",
    },
    "pide_pass": {"es": "  Contraseña: ", "en": "  Password: "},
    "pide_carrier": {"es": "  Carrier: ", "en": "  Carrier: "},
    "pide_campo": {"es": "  Campo: ", "en": "  Field: "},
    "pide_valor": {
        "es": "  Valor nuevo (o 'nada' para sin tope): ",
        "en": "  New value (or 'none' for no limit): ",
    },
    "cancelado": {"es": "  Cancelado", "en": "  Cancelled"},
    "no_entendi": {
        "es": "No entendí esa respuesta. Elige una de estas opciones:",
        "en": "Didn't catch that. Pick one of these options:",
    },
    "fallo_extraer": {
        "es": "No pude procesar ese mensaje, pero el caso sigue intacto",
        "en": "Could not process that message, but the case is intact",
    },
}


# Los comandos se aceptan SIEMPRE en los dos idiomas, sin importar cuál
# esté elegido. La ayuda muestra los del idioma actual, pero si alguien
# escribe "casos" en modo inglés, funciona igual. Rechazar un comando que
# el usuario claramente quiso decir es fricción sin ninguna ganancia.
COMANDOS: dict[str, frozenset[str]] = {
    "salir": frozenset({"salir", "exit", "quit", "q"}),
    "ayuda": frozenset({"ayuda", "help", "?"}),
    "nuevo": frozenset({"nuevo", "new"}),
    "caso": frozenset({"caso", "case"}),
    "casos": frozenset({"casos", "cases"}),
    "perfil": frozenset({"perfil", "profile"}),
    "detalle": frozenset({"detalle", "detail"}),
    "borrar": frozenset({"borrar", "clear", "reset"}),
    "poliza": frozenset({"poliza", "póliza", "policy"}),
    "reglas": frozenset({"reglas", "rules"}),
    "cambiar": frozenset({"cambiar", "change", "editar", "edit"}),
    "historial": frozenset({"historial", "history", "log"}),
}


def _es(comando: str, cual: str) -> bool:
    return comando in COMANDOS[cual]


def _leer(prompt: str) -> str:
    """input() que convierte Ctrl+C y Ctrl+D en cadena vacía.

    En medio de un cambio de regla, un traceback dejaría el archivo a medio
    escribir. Devolver vacío hace que el flujo se cancele limpiamente.
    """
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        return ""


def _tx(clave: str, idioma: str) -> str:
    return TEXTOS[clave][idioma]


def _valor_legible(v: object) -> str:
    if v is None:
        return "?"
    if isinstance(v, bool):
        return "sí" if v else "no"
    if hasattr(v, "value"):
        return str(v.value)
    return str(v)


def fusionar(
    actual: PerfilCliente, nuevo: PerfilCliente
) -> tuple[PerfilCliente, list[str], list[str]]:
    """Suma lo nuevo sobre lo que ya se sabía. Gana lo último.

    Devuelve (perfil fusionado, agregados, actualizados).

    Los `None` del perfil nuevo NO borran datos existentes: significan "no
    lo dijo en este mensaje", no "no lo tiene". Solo los valores concretos
    sobrescriben.
    """
    cambios_agregados: list[str] = []
    cambios_actualizados: list[str] = []
    datos = asdict(actual)

    for f in fields(PerfilCliente):
        if f.name == "id_caso":
            continue
        valor_nuevo = getattr(nuevo, f.name)
        if valor_nuevo is None:
            continue
        valor_viejo = getattr(actual, f.name)
        if valor_viejo is None:
            cambios_agregados.append(f.name)
        elif valor_viejo != valor_nuevo:
            cambios_actualizados.append(
                f"{f.name}: {_valor_legible(valor_viejo)} → "
                f"{_valor_legible(valor_nuevo)}"
            )
        else:
            continue
        datos[f.name] = valor_nuevo

    return replace(actual, **datos), cambios_agregados, cambios_actualizados


def _mostrar_perfil(p: PerfilCliente, idioma: str) -> None:
    conocidos = [
        (f.name, getattr(p, f.name))
        for f in fields(PerfilCliente)
        if f.name != "id_caso" and getattr(p, f.name) is not None
    ]
    if not conocidos:
        print(f"\n  {_tx('nada_sabido', idioma)}\n")
        return
    print()
    for campo, valor in conocidos:
        etiqueta = _t(CAMPOS, campo, idioma)
        print(f"  {etiqueta:<38} {_valor_legible(valor)}")
    print()


def _mostrar_opciones(campo: str, idioma: str) -> None:
    """Imprime la siguiente pregunta en modo slot filling: cerrada, exacta.

    Sin esto el usuario no sabe que cambió de modo (texto libre -> opción
    cerrada) y podría seguir escribiendo prosa que el parser determinista
    no entiende. Mostrar las opciones deja claro qué formato se espera.
    """
    if campo not in PREGUNTAS:
        return
    tipo, es, en, opciones = PREGUNTAS[campo]
    texto = es if idioma == "es" else en
    print(f"\n  → {texto}")
    if tipo == "opcion":
        idx = 1 if idioma == "es" else 2
        for op in opciones:
            print(f"      {op[0]}) {op[idx]}")
    elif tipo == "sino":
        opts = "(s/n)" if idioma == "es" else "(y/n)"
        print(f"      {opts}")


def main() -> int:
    idioma = elegir_idioma(sys.argv)
    modelo = MODELO_POR_DEFECTO
    for a in sys.argv[1:]:
        if a.startswith("--modelo="):
            modelo = a.split("=", 1)[1]

    print("\n" + "═" * ANCHO)
    print(f"  {_tx('titulo', idioma)}")
    print("═" * ANCHO)
    print("\n" + _tx("ayuda", idioma) + "\n")

    # Se precalienta ANTES del primer mensaje: cargar 5 GB a la VRAM puede
    # tardar más que el timeout, y ese retraso caía sobre el primer mensaje
    # del usuario como si fuera un fallo suyo.
    print(_tx("cargando", idioma), flush=True)
    listo = precalentar(modelo)
    print(_tx("modelo_listo" if listo else "modelo_falla", idioma))

    # Lo que el usuario escribió MIENTRAS cargaba el modelo queda en el
    # buffer del teclado y se consume como primer mensaje sin que lo vea.
    # Se descarta: es mejor que vuelva a escribir a que su texto desaparezca.
    with contextlib.suppress(Exception):
        termios.tcflush(sys.stdin, termios.TCIFLUSH)

    casos: dict[str, PerfilCliente] = {}
    # Los COMANDOS se aceptan en los dos idiomas siempre (ver más abajo),
    # pero la ayuda muestra los del idioma elegido, y el nombre del caso
    # por defecto también. Mezclar "quoting assistant" con "[cliente] >"
    # se ve como un descuido.
    actual = "cliente" if idioma == "es" else "customer"
    casos[actual] = PerfilCliente(id_caso=actual)
    # Casos que ya usaron su única oportunidad con el LLM. A partir de ahí,
    # TODO lo que falte se pregunta con slot filling determinista.
    usado_llm: set[str] = set()

    while True:
        try:
            entrada = input(f"\n[{actual}] > ").strip()
        except (EOFError, KeyboardInterrupt):
            print(f"\n\n  {_tx('adios', idioma)}\n")
            return 0

        if not entrada:
            continue

        bajo = entrada.lower()
        partes = entrada.split(maxsplit=1)
        comando = partes[0].lower()
        argumento = partes[1].strip() if len(partes) > 1 else ""

        # --- Comandos ------------------------------------------------------
        if _es(bajo, "salir"):
            print(f"\n  {_tx('adios', idioma)}\n")
            return 0

        if _es(bajo, "ayuda"):
            print("\n" + _tx("ayuda", idioma) + "\n")
            continue

        if _es(comando, "nuevo") and argumento:
            actual = argumento
            casos[actual] = PerfilCliente(id_caso=actual)
            usado_llm.discard(actual)
            print(f"  {_tx('caso_nuevo', idioma)}: {actual}")
            continue

        if _es(comando, "caso") and argumento:
            if argumento in casos:
                actual = argumento
                print(f"  {_tx('caso_cambiado', idioma)}: {actual}")
                print(resumen(evaluar(casos[actual]), idioma))
            else:
                print(f"  {_tx('no_existe', idioma)}: {argumento}")
            continue

        if _es(bajo, "casos"):
            if not casos:
                print(f"  {_tx('sin_casos', idioma)}")
            else:
                print(f"\n  {_tx('abiertos', idioma)}:")
                for nombre, perfil in casos.items():
                    marca = " ←" if nombre == actual else ""
                    # Se calcula, no se fija a mano: si mañana se agrega un
                    # campo al perfil, un 30 escrito acá quedaría mintiendo.
                    total = len(fields(PerfilCliente)) - 1
                    sabidos = total - len(perfil.campos_faltantes())
                    unidad = _tx("datos", idioma)
                    print(f"    {nombre:<24} {sabidos} {unidad}{marca}")
            continue

        if _es(bajo, "perfil"):
            _mostrar_perfil(casos[actual], idioma)
            continue

        if _es(bajo, "detalle"):
            print()
            print(redactar(evaluar(casos[actual]), idioma))
            continue

        if _es(comando, "reglas"):
            print()
            print(listar_reglas(argumento or None, idioma))
            continue

        if _es(bajo, "historial"):
            print()
            print(ver_historial(idioma))
            continue

        if _es(bajo, "cambiar"):
            # La contraseña se pide SIEMPRE, aunque la sesión ya la haya
            # verificado antes. Cambiar una regla de elegibilidad no es una
            # acción que deba quedar "desbloqueada" por el resto de la
            # sesión: alguien que se aleje del computador deja el sistema
            # abierto a cambios que después nadie sabe de dónde salieron.
            if not edicion_habilitada():
                from reglas_editables import _t as _tr

                print("\n  " + _tr("sin_pass", idioma))
                continue
            if not verificar_pass(_leer(_tx("pide_pass", idioma))):
                from reglas_editables import _t as _tr

                print("  " + _tr("pass_mal", idioma))
                continue
            carrier = _leer(_tx("pide_carrier", idioma))
            campo = _leer(_tx("pide_campo", idioma))
            valor = _leer(_tx("pide_valor", idioma))
            if not (carrier and campo and valor):
                print(_tx("cancelado", idioma))
                continue
            r = cambiar_regla(carrier, campo, valor, idioma)
            print(f"  {r.mensaje}")
            continue

        if _es(bajo, "poliza"):
            # Una póliza con varios conductores entra donde entran TODOS.
            # No es simplificación: las aseguradoras no compartimentan el
            # riesgo entre conductores de una misma póliza, así que el
            # historial de cada uno afecta al conjunto.
            print()
            print(redactar_poliza(evaluar_poliza(casos), idioma))
            continue

        if _es(bajo, "borrar"):
            casos[actual] = PerfilCliente(id_caso=actual)
            usado_llm.discard(actual)
            print(f"  {_tx('caso_borrado', idioma)}: {actual}")
            continue

        # --- SLOT FILLING: si este caso ya usó el LLM una vez, el resto de
        # la conversación es determinista. Cero texto libre, cero modelo.
        #
        # POR QUÉ: en sistemas de diálogo orientados a tareas esto se llama
        # "slot filling", y la práctica establecida (p. ej. Rasa) es que
        # cuando un slot se puede llenar con una asignación fija, el LLM
        # queda bloqueado para ese slot — solo trabaja donde no hay una
        # regla determinista disponible.
        #
        # El modelo nunca vuelve a tocar un campo después del primer
        # intento. Si no lo sacó bien la primera vez, se pregunta con una
        # opción cerrada — no se le da una segunda oportunidad de
        # confundirlo con otro campo, que era la fuente de casi todos los
        # bugs de la Fase 3 (números que se le pegaban al campo vecino).
        if actual in usado_llm:
            campo_pendiente = siguiente_campo_pendiente(
                casos[actual], ORDEN_DE_PREGUNTAS
            )
            if campo_pendiente is None:
                # Nada estructurado que preguntar; puede ser un campo sin
                # catálogo o ya no queda nada. Se cae de vuelta al LLM.
                pass
            else:
                valor_slot = parsear_valor(campo_pendiente, entrada)
                if valor_slot is None:
                    print(f"  {_tx('no_entendi', idioma)}")
                    _mostrar_opciones(campo_pendiente, idioma)
                    continue
                # mypy no puede tipar un `replace(**dict_dinamico)`: el
                # campo se decide en tiempo de ejecución según cuál esté
                # pendiente. Es una limitación conocida de tipos con
                # kwargs dinámicos, no un descuido — se documenta con el
                # ignore en vez de perder la verificación de tipos del
                # resto del archivo.
                casos[actual] = replace(
                    casos[actual],
                    **{campo_pendiente: valor_slot},  # type: ignore[arg-type]
                )
                etiqueta = _t(CAMPOS, campo_pendiente, idioma)
                print(f"  {_tx('agregado', idioma)}: {etiqueta}")
                print()
                print(resumen(evaluar(casos[actual]), idioma))
                pista = "detalle" if idioma == "es" else "detail"
                dpista = _t(RESUMEN, "detalle", idioma).replace("--detalle", pista)
                print(f"\n  {dpista}")
                siguiente = siguiente_campo_pendiente(
                    casos[actual], ORDEN_DE_PREGUNTAS
                )
                if siguiente:
                    _mostrar_opciones(siguiente, idioma)
                continue

        # --- Texto libre: extraer y fusionar (solo la PRIMERA vez por caso) -
        print(_tx("pensando", idioma))
        try:
            res = extraer(entrada, modelo, id_caso=actual)
        except Exception as exc:  # noqa: BLE001
            # Red de seguridad de último recurso. `extraer` ya atrapa todo
            # lo previsible, pero si algo se escapa, la sesión NO puede
            # morir: se perderían los datos de todos los turnos anteriores.
            # Mejor un mensaje feo que un caso perdido a mitad de llamada.
            print(f"  {_tx('fallo_extraer', idioma)}: {exc}")
            continue
        if res.hubo_error:
            print(f"  {res.error}")
            # Pegar un bloque manda cada línea por separado, así que las
            # posteriores llegan sueltas y disparan esta guarda. La pista
            # evita que parezca un fallo del programa.
            mensaje = res.error or ""
            if "corta" in mensaje or "short" in mensaje:
                print(_tx("pista_pegar", idioma))
            continue

        fusionado, agregados, actualizados = fusionar(casos[actual], res.perfil)
        casos[actual] = fusionado
        # A partir de acá, este caso pasa a modo determinista. El LLM ya
        # tuvo su única oportunidad con este cliente.
        usado_llm.add(actual)

        # Se distingue "no extraje nada" de "extraje lo mismo que ya estaba".
        # Antes los dos decían "no identifiqué nada nuevo", que hacía parecer
        # que el bot no entendió cuando en realidad sí lo hizo.
        if not agregados and not actualizados:
            if res.campos_extraidos:
                print(f"  {_tx('ya_sabido', idioma)}")
            else:
                print(f"  {_tx('nada_extraido', idioma)}")

        if agregados:
            etiquetas = ", ".join(_t(CAMPOS, c, idioma) for c in agregados)
            print(f"  {_tx('agregado', idioma)}: {etiquetas}")
        # Los cambios se dicen SIEMPRE en voz alta. Si el modelo extrajo mal
        # y sobrescribió un dato bueno, hay que poder verlo en el momento.
        for cambio in actualizados:
            campo, valores = cambio.split(":", 1)
            print(
                f"  {_tx('actualizado', idioma)} "
                f"{_t(CAMPOS, campo, idioma)}:{valores}"
            )

        print()
        print(resumen(evaluar(fusionado), idioma))
        pista = "detalle" if idioma == "es" else "detail"
        print(f"\n  {_t(RESUMEN, 'detalle', idioma).replace('--detalle', pista)}")

        siguiente = siguiente_campo_pendiente(fusionado, ORDEN_DE_PREGUNTAS)
        if siguiente:
            _mostrar_opciones(siguiente, idioma)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
