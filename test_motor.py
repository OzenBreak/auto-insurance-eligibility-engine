"""
test_motor.py — Casos de prueba con ASERCIONES.

FASE 1, PASO 6.

DIFERENCIA CON LA VERSIÓN ANTERIOR: los casos ya no imprimen para que un
humano lea. Ahora AFIRMAN. Si una regla cambia y rompe un caso, el script
falla solo, sin que nadie tenga que revisar la salida.

Esta es la única capa que ve errores de DOMINIO. Ruff, mypy y Bandit
revisaron `motor.py` sin quejarse mientras el Tesla Cybertruck pasaba como
elegible en MAPFRE: sintaxis perfecta, resultado equivocado. Lo encontró un
caso de prueba, no una herramienta.

TODOS los datos son sintéticos. Cero información real de clientes.
"""

from typing import Any

from extractor import (
    CAMPOS_HISTORIAL,
    CAMPOS_PAGO,
    CAMPOS_VEHICULO,
    ESQUEMA,
    GUIA,
    _convertir_unidades,
    _digitalizar,
    _esquema_de,
    _instrucciones_de,
    _tiene_sustancia,
    _validar,
)
from motor import Estado, evaluar
from perfil_cliente import PerfilCliente, TipoLicencia, TipoVehiculo
from poliza import evaluar_poliza, redactar_poliza
from preguntas import PREGUNTAS, parsear_valor, siguiente_campo_pendiente
from reglas_carriers import (
    CAMPOS_BASICOS,
    ORDEN_DE_PREGUNTAS,
    Bandera,
    Condicion,
    MotivoDescarte,
)
from reglas_editables import EDITABLES, cambiar_regla, listar_reglas
from sesion import COMANDOS, TEXTOS, fusionar
from traducciones import (
    campos_sin_traducir,
    cobertura_de_traducciones,
    redactar,
    resumen,
)

fallos: list[str] = []


def check(condicion: bool, descripcion: str) -> None:
    if condicion:
        print(f"  OK   {descripcion}")
    else:
        print(f"  FALLA {descripcion}")
        fallos.append(descripcion)


def estado_de(res, carrier: str):
    for grupo, estado in (
        (res.elegibles, Estado.ELEGIBLE),
        (res.con_condiciones, Estado.ELEGIBLE_CON_CONDICIONES),
        (res.indeterminados, Estado.INDETERMINADO),
        (res.descartados, Estado.NO_ELEGIBLE),
    ):
        for r in grupo:
            if r.carrier == carrier:
                return estado, r
    raise AssertionError(f"carrier no evaluado: {carrier}")


VOLUNTARIOS = ("MAPFRE", "Plymouth Rock", "Travelers", "Foremost - Farmers")

PERFIL_LIMPIO: dict[str, Any] = {
    "tipo_licencia": TipoLicencia.MA,
    "anios_experiencia": 12.0,
    "sdip_rating": 99,
    "meses_cobertura_continua": 60,
    "dias_lapso_actual": 0,
    "npc_ultimos_24_meses": False,
    "siniestros_ultimos_6_anios": 0,
    "tiene_violacion_mayor": False,
    "valor_total_siniestros_anual": 0,
    "usa_rideshare": False,
    "tipo_titulo": TipoVehiculo.CLEAR,
    "edad_conductor": 40,
    "valor_vehiculo_nuevo": 30000,
    "marca_vehiculo": "Honda",
    "modelo_vehiculo": "Civic",
}


print("CASO 1 · Experiencia insuficiente descarta a los 4 voluntarios")
res = evaluar(PerfilCliente(id_caso="T-001", anios_experiencia=3))
for c in VOLUNTARIOS:
    estado, r = estado_de(res, c)
    check(
        estado is Estado.NO_ELEGIBLE
        and MotivoDescarte.EXPERIENCIA_INSUFICIENTE in r.motivos,
        c,
    )
check(
    res.siguiente_pregunta == "tipo_licencia",
    "pregunta primero la licencia (mayor poder de descarte)",
)


print("\nCASO 2 · REGRESIÓN DEL BUG SDIP 99 — no debe volver nunca")
res = evaluar(PerfilCliente(id_caso="T-002", **PERFIL_LIMPIO))
for c in VOLUNTARIOS:
    estado, _ = estado_de(res, c)
    check(estado is Estado.ELEGIBLE, f"{c} acepta SDIP 99")
p98: dict[str, Any] = dict(PERFIL_LIMPIO)
p98["sdip_rating"] = 98
check(
    evaluar(PerfilCliente(**p98)).elegibles != [], "SDIP 98 tambien es record impecable"
)
p5: dict[str, Any] = dict(PERFIL_LIMPIO)
p5["sdip_rating"] = 5
estado, r = estado_de(evaluar(PerfilCliente(**p5)), "MAPFRE")
check(
    estado is Estado.NO_ELEGIBLE and MotivoDescarte.SDIP_EXCEDIDO in r.motivos,
    "SDIP 5 si excede el maximo de 4",
)
p4: dict[str, Any] = dict(PERFIL_LIMPIO)
p4["sdip_rating"] = 4
estado, _ = estado_de(evaluar(PerfilCliente(**p4)), "MAPFRE")
check(estado is Estado.ELEGIBLE, "SDIP 4 exacto entra (CONFIRMADO por el SME de carriers)")


print("\nCASO 3 · REGRESIÓN DEL BUG CYBERTRUCK")
pc: dict[str, Any] = dict(PERFIL_LIMPIO)
pc.update(marca_vehiculo="Tesla", modelo_vehiculo="Cybertruck")
estado, r = estado_de(evaluar(PerfilCliente(**pc)), "MAPFRE")
check(
    estado is Estado.NO_ELEGIBLE and MotivoDescarte.MODELO_INELEGIBLE in r.motivos,
    "MAPFRE rechaza el Cybertruck",
)
pt: dict[str, Any] = dict(PERFIL_LIMPIO)
pt.update(marca_vehiculo="Tesla", modelo_vehiculo="Model 3")
estado, _ = estado_de(evaluar(PerfilCliente(**pt)), "MAPFRE")
check(estado is Estado.ELEGIBLE, "MAPFRE si acepta un Tesla Model 3")


print("\nCASO 4 · Licencia extranjera: solo 3 carriers sobreviven")
res = evaluar(PerfilCliente(id_caso="T-004", tipo_licencia=TipoLicencia.FOREIGN))
sobreviven = {
    r.carrier for r in (*res.elegibles, *res.con_condiciones, *res.indeterminados)
}
check(
    sobreviven == {"MAIP", "Progressive", "Bristol West"},
    f"sobreviven exactamente MAIP, Progressive y BW -> {sorted(sobreviven)}",
)
check(len(res.descartados) == 5, "descarta 5 carriers con UNA sola respuesta")


print("\nCASO 5 · NPC no descarta: cambia la forma de pago")
pn: dict[str, Any] = dict(PERFIL_LIMPIO)
pn.update(
    npc_ultimos_24_meses=True,
    npc_ultimos_12_meses=1,
    tiene_poliza_propiedad_global=False,
    tiene_historial_en_rmv=True,
)
res = evaluar(PerfilCliente(**pn))
check(len(res.descartados) == 0, "ningun carrier se pierde por NPC")
_, r = estado_de(res, "MAPFRE")
check(
    Condicion.REQUIERE_PAGO_TOTAL in r.condiciones
    and Condicion.SIN_DESCUENTO_PIF in r.condiciones,
    "MAPFRE exige PIF sin descuento",
)
_, r = estado_de(res, "Progressive")
check(
    Condicion.SOLO_PIF_SIN_INSTALLMENTS in r.condiciones,
    "Progressive pierde los installments, no la colocacion",
)

pe: dict[str, Any] = dict(pn)

pe["tiene_poliza_propiedad_global"] = True
_, r = estado_de(evaluar(PerfilCliente(**pe)), "Progressive")
check(
    Condicion.SOLO_PIF_SIN_INSTALLMENTS not in r.condiciones,
    "con poliza de propiedad en Global, conserva installments",
)


print("\nCASO 6 · Salvage: descarte TOTAL (correccion del 10 ago)")
ps: dict[str, Any] = dict(PERFIL_LIMPIO)
ps.update(tipo_titulo=TipoVehiculo.SALVAGE, quiere_cobertura_total=False)
res = evaluar(PerfilCliente(**ps))
check(len(res.descartados) == 8, "salvage descarta los 8 carriers, sin excepcion")
_, r = estado_de(res, "MAPFRE")
check(MotivoDescarte.VEHICULO_SALVAGE in r.motivos,
      "motivo correcto: no es street legal")


print("\nCASO 6f · Campos opcionales: verificacion, no bloqueo")
# Un dato faltante que solo afecta a UN carrier no debe bloquearlo entero.
# Si falta la edad, National General sirve igual — solo hay que confirmar
# que el conductor no pase de 80. Bloquearlo obligaria al CSR a empezar de
# nuevo; avisarlo le dice exactamente que comprobar.
pv: dict[str, Any] = dict(PERFIL_LIMPIO)
pv["edad_conductor"] = None
estado, r = estado_de(evaluar(PerfilCliente(**pv)), "National General")
check(estado is Estado.ELEGIBLE_CON_CONDICIONES,
      "sin edad, NatGen sigue elegible con verificacion")
check(Condicion.VERIFICAR_EDAD_MAXIMA in r.condiciones,
      "avisa que hay que verificar el tope de 80")

pm2: dict[str, Any] = dict(PERFIL_LIMPIO)
pm2["modelo_vehiculo"] = None
_, r = estado_de(evaluar(PerfilCliente(**pm2)), "MAPFRE")
check(Condicion.VERIFICAR_MODELO_VEHICULO in r.condiciones,
      "sin modelo, MAPFRE avisa lo del Cybertruck")

pval: dict[str, Any] = dict(PERFIL_LIMPIO)
pval["valor_vehiculo_nuevo"] = None
_, r = estado_de(evaluar(PerfilCliente(**pval)), "MAPFRE")
check(Condicion.VERIFICAR_VALOR_VEHICULO in r.condiciones,
      "sin valor, MAPFRE avisa el tope de 150k")

# Un carrier DESCARTADO no debe mostrar verificaciones: ya esta fuera.
pd2: dict[str, Any] = dict(PERFIL_LIMPIO)
pd2.update(sdip_rating=30, edad_conductor=None, valor_vehiculo_nuevo=None)
_, r = estado_de(evaluar(PerfilCliente(**pd2)), "MAPFRE")
check(not r.condiciones, "un carrier descartado no arrastra verificaciones")


print("\nCASO 7 · Banderas de revision, no reglas")
pf: dict[str, Any] = dict(PERFIL_LIMPIO)
pf.update(num_vehiculos=15, num_conductores=1)
res = evaluar(PerfilCliente(**pf))
check(
    Bandera.POSIBLE_FRAUDE_RATIO_VEHICULOS in res.banderas_globales,
    "15 vehiculos y 1 conductor levanta bandera",
)
check(len(res.descartados) == 0, "pero NO descarta: decide un humano")

pm: dict[str, Any] = dict(PERFIL_LIMPIO)

pm["millaje_anual"] = 40000
_, r = estado_de(evaluar(PerfilCliente(**pm)), "MAPFRE")
check(
    Bandera.MILLAJE_ALTO in r.banderas and not r.motivos,
    "millaje alto SIN rideshare es bandera, no descarte",
)


print("\nCASO 9 · Extractor: validacion contra alucinaciones")
# El esquema JSON garantiza la FORMA de la respuesta, no su SENTIDO. Un
# modelo puede devolver 200 anios de experiencia o un SDIP de 500 con
# sintaxis perfecta. Esta capa descarta lo imposible en vez de aceptarlo.
#
# Se descarta en vez de corregir: si dijo 200, no sabemos si quiso decir
# 20 o 2. Ponerlo en None hace que el motor lo pregunte, que es lo honesto.
bueno = {
    "tipo_licencia": "massachusetts",
    "anios_experiencia": 8,
    "num_vehiculos": 2,
    "usa_rideshare": False,
    "siniestros_ultimos_6_anios": 1,
    "valor_total_siniestros_anual": 5420,
}
limpio, ok, desc = _validar(bueno)
check(len(ok) == 6 and not desc, "acepta los 6 campos de una frase real")
check(limpio["tipo_licencia"] is TipoLicencia.MA, "convierte el enum de licencia")

absurdo = {
    "anios_experiencia": 200,
    "sdip_rating": 500,
    "millaje_anual": -3000,
    "tipo_licencia": "california",
    "edad_conductor": 45,
}
limpio2, ok2, desc2 = _validar(absurdo)
check(ok2 == ["edad_conductor"], "solo acepta el unico valor plausible")
check(len(desc2) == 4, f"descarta las 4 alucinaciones -> {desc2}")

# null NO es un error: es la respuesta correcta cuando el dato no esta.
nulos = {"sdip_rating": None, "edad_conductor": None, "anios_experiencia": 10}
limpio3, ok3, desc3 = _validar(nulos)
check(ok3 == ["anios_experiencia"] and not desc3,
      "los null se omiten sin marcarlos como error")

# Un perfil extraido a medias debe seguir siendo evaluable.
res_parcial = evaluar(PerfilCliente(id_caso="T-009", **limpio))
check(res_parcial.hay_opciones,
      "con extraccion parcial el motor sigue dando opciones")
check(res_parcial.siguiente_pregunta is not None,
      "y sabe que preguntar a continuacion")


print("\nCASO 9c · El prompt ensena a extraer NEGACIONES")
# BUG REAL: "no tuvo NPC y no tiene DUI" devolvia null en los dos campos.
# Causa: el prompt insistia tanto en "si no esta, devuelve null" que el
# modelo trataba una negacion como ausencia de dato.
#
# Pero "no tuvo NPC" SI es un dato: es false. La diferencia es:
#   la frase NO menciona el tema  -> null
#   la frase dice que NO ocurre   -> false (o 0 si es numero)
inst = _instrucciones_de(CAMPOS_HISTORIAL)
check("negación" in inst.lower(),
      "el prompt menciona explicitamente las negaciones")
check("no hacen uber" in inst, "da al menos un ejemplo de negacion")
check("false" in inst, "y aclara que la respuesta es false, no null")
# El prompt tiene un punto optimo y hay que respetarlo en LOS DOS sentidos.
# Se probaron tres versiones con la misma frase:
#   ~1400 chars (esta)  -> 6 campos correctos, cero inventados
#   ~2000 chars         -> invento tipo de titulo, conductores, exclusiones
#   ~400 chars          -> peor: sin guia por campo, rellenaba al azar
# Ni muy largo ni muy corto. Cualquier cambio se prueba antes de darlo bueno.
# CAUSA RAIZ de las alucinaciones: 10 de 23 campos estaban en el esquema
# SIN guia en el prompt. El modelo los veia como huecos a rellenar sin
# saber que significaban, y los rellenaba al azar — asi inventaba "tipo de
# titulo" y "conductores excluidos" en frases que no los mencionaban.
#
# Caso real que lo destapo: "82-year-old woman" no extrajo la edad, porque
# edad_conductor no tenia guia Y habia un ejemplo que decia que las edades
# no se extraen. National General quedo como elegible cuando no acepta
# mayores de 80.
# DOS PASADAS. Con los 23 campos en un solo esquema, qwen3:8b llena entre
# 4 y 6 — siempre. CUALES llena depende de que se enfatizo mas reciente en
# el prompt, no de que dice la frase. Cinco intentos de ajustar el prompt
# lo confirmaron: agregar guia para unos campos hacia perder otros.
#
# No es problema de prompt, es capacidad. La exactitud por campo cae a
# medida que crece el esquema.
campos_cubiertos = set(CAMPOS_HISTORIAL) | set(CAMPOS_PAGO) | set(CAMPOS_VEHICULO)
# Se preguntan, no se extraen: los tres de conteo porque nadie los dice en
# voz alta, y los tres derivados porque salen de cantidad+unidad.
no_extraidos = {
    "num_vehiculos", "num_conductores", "conductores_excluidos",
    "meses_cobertura_continua", "dias_lapso_actual", "meses_desde_ultimo_npc",
}
faltan_cubrir = set(ESQUEMA["properties"]) - no_extraidos - campos_cubiertos
check(not faltan_cubrir,
      f"los grupos cubren todo lo extraible -> {faltan_cubrir}")
solape_total = (len(CAMPOS_HISTORIAL) + len(CAMPOS_PAGO)
                + len(CAMPOS_VEHICULO) - len(campos_cubiertos))
check(solape_total == 0, f"y no se solapan entre si ({solape_total})")

# La conversion de unidades la hace PYTHON, no el modelo. Pedirle a un LLM
# "3 anios -> 36 meses" es pedirle aritmetica, que es lo que peor hace, y
# fallaba de forma inconsistente: a veces convertia y a veces no.
lim_u, ok_u2 = _convertir_unidades(
    {"cobertura_cantidad": 3, "cobertura_unidad": "anios"},
    ["cobertura_cantidad", "cobertura_unidad"],
)
check(lim_u.get("meses_cobertura_continua") == 36, "3 anios -> 36 meses")
lim_l, _ = _convertir_unidades(
    {"lapso_cantidad": 8, "lapso_unidad": "meses"},
    ["lapso_cantidad", "lapso_unidad"],
)
check(lim_l.get("dias_lapso_actual") == 240, "8 meses de lapso -> 240 dias")
lim_n, _ = _convertir_unidades(
    {"npc_cantidad": 3, "npc_unidad": "anios"}, ["npc_cantidad", "npc_unidad"]
)
check(lim_n.get("meses_desde_ultimo_npc") == 36, "NPC hace 3 anios -> 36 meses")
lim_d, _ = _convertir_unidades({"cobertura_cantidad": 24}, ["cobertura_cantidad"])
check(lim_d.get("meses_cobertura_continua") == 24,
      "sin unidad se asume meses para cobertura")

# Numeros escritos con palabras. El modelo los lee de forma inconsistente,
# asi que se convierten ANTES de que los vea.
check("15" in _digitalizar("quince años de experiencia"), "quince -> 15")
check("6" in _digitalizar("seis años de cobertura"), "seis -> 6")
check("15" in _digitalizar("fifteen years of experience"), "fifteen -> 15")
# "once" queda fuera a proposito: en espanol es 11, en ingles "una vez".
check("11" not in _digitalizar("he was cancelled once last year"),
      "'once' en ingles NO se convierte en 11")


print("\nCASO 9e · REGRESION: anclaje con limites de palabra (bugs reales)")
# BUG 1: "age" (ancla de edad_conductor) es subcadena de "coverage",
# "average", "damage", "garage". Sin limites de palabra, CUALQUIER frase
# con esas palabras activaba falsamente el ancla de edad.
# Encontrado en escenarios.py: "had coverage for 3 years" dejo pasar
# edad_conductor=25, un numero inventado de la nada.
frase_cov = "MA license 9 years, had coverage for 3 years, lapsed 30 days ago"
lim_e, ok_e3, desc_e = _validar({"edad_conductor": 25}, frase_cov)
check("edad_conductor" not in ok_e3,
      "'coverage' ya NO activa falsamente el ancla de edad")

# Pero una edad real SI debe aceptarse -- el fix no puede pasarse de listo.
lim_e2, ok_e4, _ = _validar({"edad_conductor": 82}, "An 82-year-old woman")
check("edad_conductor" in ok_e4, "una edad real sigue aceptandose")

# BUG 2, encontrado al arreglar el 1: limite en AMBOS lados rompia anclas
# legitimas. "mile" (ancla de millaje_anual) no encontraba "miles" ni
# "mileage" porque la letra siguiente rompia el limite de cierre.
lim_m, ok_m, _ = _validar({"millaje_anual": 25000}, "drives 25,000 miles a year")
check("millaje_anual" in ok_m, "'mile' SI encuentra 'miles' (limite solo al inicio)")
lim_m2, ok_m2, _ = _validar(
    {"millaje_anual": 30000}, "high mileage, about 30,000 miles a year"
)
check("millaje_anual" in ok_m2, "y tambien 'mileage', con el numero real presente")

# El simbolo $ no tiene limite de palabra que valga -- se busca literal.
lim_d, ok_d, _ = _validar({"valor_total_siniestros_anual": 5420}, "claim of $5420")
check("valor_total_siniestros_anual" in ok_d, "el simbolo $ se reconoce sin \\b")


print("\nCASO 9f · REGRESION: unidades huerfanas ya no truenan el perfil")
# BUG REAL (encontrado por escenarios.py): si el modelo mandaba la UNIDAD
# sin la CANTIDAD, la clave derivada se borraba de `limpio` pero
# sobrevivia en `aceptados`. PerfilCliente no tiene esos atributos, y
# escenarios.py reventaba con AttributeError al leerlos con getattr().
crudo_huerfano = {
    "lapso_unidad": "dias", "npc_unidad": "meses", "anios_experiencia": 12,
}
lim_h, ok_h, _ = _validar(crudo_huerfano, "Cliente MA, 12 anios manejando")
lim_h2, ok_h2 = _convertir_unidades(lim_h, ok_h)
check("lapso_unidad" not in ok_h2 and "npc_unidad" not in ok_h2,
      "las unidades huerfanas no sobreviven en aceptados")
# Y el perfil se construye sin reventar.
perfil_h = PerfilCliente(id_caso="T-huerfano", **lim_h2)
check(perfil_h.anios_experiencia == 12.0, "el perfil se arma sin error")


print("\nCASO 9g · REGRESION: NPC no se contradice a si mismo (escenario 12)")
# BUG REAL, EL MAS GRAVE: npc_cantidad y npc_unidad nunca se agregaron al
# ESQUEMA JSON -- solo a GUIA/ANCLAS/RANGOS. Ollama nunca podia devolverlos,
# asi que _validar los tiraba siempre por "campo inexistente".
#
# Consecuencia real: "cancelacion por falta de pago hace 18 meses" hizo que
# el modelo devolviera DIRECTAMENTE npc_ultimos_12_meses=1 -- FALSO, 18
# meses cae FUERA de la ventana de 12. Ademas aplico el mismo "18" a
# dias_lapso_actual=540, un campo sin relacion.
check("npc_cantidad" in ESQUEMA["properties"], "npc_cantidad SI esta en el esquema")
check("npc_unidad" in ESQUEMA["properties"], "npc_unidad SI esta en el esquema")

crudo_npc = {
    "anios_experiencia": 11, "sdip_rating": 0,
    "npc_cantidad": 18, "npc_unidad": "meses",
    "npc_ultimos_12_meses": 1, "npc_ultimos_24_meses": True,
}
frase_npc = (
    "Cliente MA, 11 anios manejando, SDIP 0, tuvo una cancelacion "
    "por falta de pago hace 18 meses, sin claims"
)
lim_n2, ok_n2, _ = _validar(crudo_npc, frase_npc)
lim_n3, ok_n3 = _convertir_unidades(lim_n2, ok_n2)
check(lim_n3.get("meses_desde_ultimo_npc") == 18,
      "la cantidad+unidad se usa: 18 meses")
check("npc_ultimos_12_meses" not in lim_n3,
      "el campo directo CONTRADICTORIO se descarta, no se mezcla")
check("npc_ultimos_24_meses" not in lim_n3,
      "los dos campos directos se descartan cuando hay cantidad+unidad")

# Y la deduccion resultante es la CORRECTA: 18 meses esta fuera de 12,
# dentro de 24.
perfil_npc = PerfilCliente(id_caso="T-npc18", **lim_n3)
check(perfil_npc.npc_12_deducido == 0, "18 meses: fuera de la ventana de 12")
check(perfil_npc.npc_24_deducido is True, "pero dentro de la ventana de 24")


print("\nCASO 9h · REGRESION: ancla 'hace' era demasiado generica")
# "hace" capturaba CUALQUIER frase con tiempo, sin relacion con el lapso.
# Se saco de las anclas de lapso_cantidad.
lim_h3, ok_h3, desc_h3 = _validar(
    {"lapso_cantidad": 18, "lapso_unidad": "meses"}, frase_npc
)
check("lapso_cantidad" not in ok_h3,
      "'hace 18 meses' de un NPC ya NO se cuela como lapso")


print("\nCASO 9i · REGRESION: cuantificador vago sin digito (escenario 22)")
# El prompt YA decia explicitamente "un par NO es 2" y el modelo lo
# ignoro. Defensa determinista: numero NO CERO sin ningun digito en toda
# la frase se descarta. El cero por negacion ("sin claims" -> 0) queda
# protegido porque no necesita digito.
frase_vaga = (
    "Es un conductor mayor, con bastante experiencia, buen historial "
    "y un par de incidentes menores hace tiempo"
)
lim_v, ok_v, desc_v = _validar(
    {"anios_experiencia": 2.0, "siniestros_ultimos_6_anios": 2}, frase_vaga
)
check(not lim_v, "los dos numeros inventados de 'un par' se descartan")

lim_cero, ok_cero, _ = _validar(
    {"siniestros_ultimos_6_anios": 0}, "sin claims, no hace uber"
)
check(lim_cero.get("siniestros_ultimos_6_anios") == 0,
      "pero el cero por negacion SI sobrevive sin digito")


print("\nCASO 9j · REGRESION: pregunta sin datos no llama al modelo (escenario 20)")
# "Que carriers aceptan licencia extranjera?" tiene palabras del dominio
# (licencia, extranjera) y por eso pasaba el chequeo de sustancia, pero es
# una PREGUNTA sobre las reglas, no una descripcion de cliente. Extraia
# tipo_licencia=extranjera solo porque la palabra aparecia ahi.
pasa, motivo = _tiene_sustancia(
    "¿Qué carriers aceptan conductores con licencia extranjera?"
)
check(not pasa, "una pregunta sin numeros no se procesa")
pasa2, _ = _tiene_sustancia("¿Un cliente de 5 años calificaría en MAPFRE?")
check(pasa2, "pero una pregunta CON numeros si se intenta, puede traer datos")
pasa3, _ = _tiene_sustancia("Cliente MA con 8 años de experiencia")
check(pasa3, "y una descripcion normal sigue funcionando")
for nombre_g, grupo in (("historial", CAMPOS_HISTORIAL), ("pago", CAMPOS_PAGO),
                        ("vehiculo", CAMPOS_VEHICULO)):
    check(len(grupo) <= 10,
          f"grupo {nombre_g} en el rango donde el modelo acierta ({len(grupo)})")

# Solo los campos que SE EXTRAEN necesitan guía. Los derivados
# (meses_cobertura_continua y compañía) salen de cantidad+unidad.
sin_guia = [c for c in campos_cubiertos if c not in GUIA]
check(not sin_guia, f"todo campo extraible tiene guia -> {sin_guia}")

# Cada pasada recibe SOLO la guia de sus campos: darle al modelo guia de
# campos que no puede devolver es ruido que compite con lo que si importa.
inst_h = _instrucciones_de(CAMPOS_HISTORIAL)
check("edad_conductor" not in inst_h,
      "la pasada de historial no menciona campos de vehiculo")
check("sdip_rating" in inst_h, "pero si los suyos")
check(len(inst_h) < 1600, f"grupo historial se mantiene corto ({len(inst_h)} chars)")
inst_p = _instrucciones_de(CAMPOS_PAGO)
check(len(inst_p) < 2000,
      f"grupo pago se mantiene bajo 2000 ({len(inst_p)} chars) — "
      "subio al agregar 'usa el numero pegado al tema', vale la pena")
# Guias que salieron de los escenarios de prueba, no de suponer.
check("ÚLTIMO valor" in inst_h, "explica que hacer con una correccion")
check("un par" in inst_h, "y que los adjetivos vagos no son numeros")
check("PEGADO" in inst_p, "el grupo de pago exige el numero pegado al tema")

esq_h = _esquema_de(CAMPOS_HISTORIAL)
check(len(esq_h["properties"]) == len(CAMPOS_HISTORIAL),
      "el esquema parcial tiene solo los campos del grupo")


print("\nCASO 9d · Anclaje al texto: el campo necesita que se mencione el tema")
# HALLAZGO de los 15 escenarios: el modelo COPIA numeros de donde sea.
#   "38,000 miles a year"     -> edad_conductor = 38
#   "15 anios de experiencia" -> edad_conductor = 15
#   "12 anios de experiencia" -> anios_licencia_extranjera = 12
#
# El ultimo es peligroso: otorgaria credito por licencia extranjera a
# alguien que nunca tuvo una, y eso cambia la elegibilidad.
uber = "Driver does Uber full time, about 38,000 miles a year, MA license"
lim, ok_u, desc_u = _validar(
    {"edad_conductor": 38, "millaje_anual": 38000}, uber
)
check("millaje_anual" in ok_u, "acepta el millaje, que si esta en la frase")
check("edad_conductor" not in ok_u, "descarta la edad copiada de '38,000 miles'")

sin_extranjera = "Cliente con licencia de MA desde hace 12 anios, SDIP 99"
lim2, ok_e, _ = _validar(
    {"anios_licencia_extranjera": 12.0, "anios_experiencia": 12.0},
    sin_extranjera,
)
check("anios_licencia_extranjera" not in ok_e,
      "no otorga credito extranjero si la frase no lo menciona")
check("anios_experiencia" in ok_e, "pero si conserva la experiencia real")

# Y NO estorba cuando el dato si esta.
con_edad = "An 82-year-old woman with 5 years of driving experience"
lim3, ok_c, _ = _validar({"edad_conductor": 82}, con_edad)
check("edad_conductor" in ok_c, "una edad real SI se acepta")

con_ext = "tiene 5 anios de licencia de Colombia ya traducida"
lim4, ok_x, _ = _validar(
    {"anios_licencia_extranjera": 5.0, "tiene_traduccion_oficial": True},
    con_ext,
)
check(len(ok_x) == 2, "y la licencia extranjera real tambien")

# Sin texto de referencia, no se filtra: el anclaje es opcional.
lim5, ok_s, _ = _validar({"edad_conductor": 40}, "")
check("edad_conductor" in ok_s, "sin texto de referencia no se filtra nada")


print("\nCASO 9b · REGRESION: no extraer de entradas sin sustancia")
# HALLAZGO REAL: con la entrada "tu frase" —dos palabras, cero datos—
# qwen3:14b invento SEIS campos completos, incluidos 3 claims que
# descartaron a los cuatro carriers voluntarios. Una decision de negocio
# construida sobre nada.
#
# La validacion de rangos NO lo detecta: 10 anios de experiencia y 3 claims
# son valores plausibles. Se detecta lo imposible, no lo inventado.
#
# Por eso la defensa va ANTES de llamar al modelo.
sin_sustancia = [
    "tu frase",
    "hola",
    "ok",
    "Hoy hace mucho calor en Bogota y no se que hacer",
    "quiero pedir una pizza grande con doble queso por favor",
]
for entrada in sin_sustancia:
    pasa, _ = _tiene_sustancia(entrada)
    check(not pasa, f"rechaza: {entrada[:40]!r}")

con_sustancia = [
    "Tengo un cliente de 8 years de experiencia MA, 2 carros, 1 claim de 5420",
    "MA 8 years 1 claim",
    "cliente nuevo quiere cotizar su carro",
    "licencia extranjera, 3 anios manejando, sin cobertura previa",
]
for entrada in con_sustancia:
    pasa, motivo = _tiene_sustancia(entrada)
    check(pasa, f"acepta: {entrada[:40]!r} {motivo}")


print("\nCASO 10 · Resumen: lo esencial primero, sin repeticion")
# La salida completa repetia los mismos 4 campos faltantes en los 4
# carriers voluntarios, con "(preguntar al cliente)" cada vez: 16
# repeticiones para transmitir 4 datos. El resumen los agrupa.
pr: dict[str, Any] = {
    "tipo_licencia": TipoLicencia.MA, "anios_experiencia": 8.0,
    "num_vehiculos": 2, "usa_rideshare": False,
    "siniestros_ultimos_6_anios": 1, "valor_total_siniestros_anual": 5420,
}
txt = resumen(evaluar(PerfilCliente(id_caso="T-010", **pr)), "es")
check(txt.startswith("Listo para cotizar"), "empieza por lo que SI se puede")
check(txt.count("preguntar al cliente") == 0,
      "no repite 'preguntar al cliente' en cada carrier")
check(txt.count("puntos SDIP") <= 2, "cada campo faltante se nombra una vez")
check("Para determinar si califica" in txt,
      "agrupa los carriers que dependen de los mismos datos")
# REGRESION: .capitalize() destrozaba las siglas — "Puntos SDIP" quedaba
# como "Puntos sdip" y "(DUI)" como "(dui)". En un dominio lleno de siglas
# eso hace que el texto parezca un error.
check("Puntos SDIP" in txt, "las siglas conservan sus mayusculas")
check("sdip" not in txt.replace("SDIP", ""), "no quedan siglas en minuscula")
check("→" in txt, "termina con la siguiente pregunta")
lineas = len(txt.split(chr(10)))
check(lineas < 15, f"cabe en pantalla ({lineas} lineas)")

txt_en = resumen(evaluar(PerfilCliente(id_caso="T-010", **pr)), "en")
check("Ready to quote" in txt_en, "el resumen tambien es bilingue")

# Sin ninguna opcion, lo dice claro y no muestra una lista vacia.
sin: dict[str, Any] = dict(PERFIL_LIMPIO)
sin["tipo_titulo"] = TipoVehiculo.SALVAGE
txt2 = resumen(evaluar(PerfilCliente(**sin)), "es")
check("NO HAY OPCIONES" in txt2, "dice claramente cuando no hay opciones")
# Si TODOS caen por lo mismo, se dice una vez. Repetir "vehiculo con titulo
# salvage" ocho veces no agrega informacion, agrega ruido.
veces = txt2.count("salvage")
check(veces <= 2, f"no repite el motivo 8 veces ({veces})")
check("ningún carrier" in txt2, "agrupa cuando el motivo es el mismo")

# Pero si los motivos DIFIEREN, sigue detallando por carrier.
mixto: dict[str, Any] = dict(PERFIL_LIMPIO)
mixto.update(sdip_rating=30, edad_conductor=85)
txt3 = resumen(evaluar(PerfilCliente(**mixto)), "es")
check("MAPFRE —" in txt3 and "National General —" in txt3,
      "con motivos distintos si lista carrier por carrier")

# REGRESION: la repeticion tampoco debe volver en el modo --detalle.
det = redactar(evaluar(PerfilCliente(id_caso="T-010b", **pr)), "es")
check(det.count("preguntar al cliente") == 0,
      "el modo detalle tampoco repite la etiqueta")

# La condicion de pre-binding se elimino: nadie sabe que la dispara, asi
# que aparecia en toda cotizacion sin que nadie pudiera accionarla.
todos = evaluar(PerfilCliente(**PERFIL_LIMPIO))
texto_todo = redactar(todos, "es") + resumen(todos, "es")
check("documentos antes de emitir" not in texto_todo,
      "la condicion de pre-binding ya no aparece")


print("\nCASO 11 · NPC: se pregunta aunque no bloquee (el SME de carriers, 12 ago)")
# BUG ENCONTRADO EN USO REAL: el motor tenia el campo de NPC pero NUNCA lo
# preguntaba. Causa: solo pedia los campos que impiden decidir, y el NPC no
# impide — cambia la forma de pago.
#
# el SME de carriers lo listo como informacion basica requerida ANTES de que una
# decision pueda siquiera empezar. Un cliente cotizado sin saber su
# historial de pago puede recibir un plan de cuotas que el carrier rechaza.
pnpc: dict[str, Any] = {
    "tipo_licencia": TipoLicencia.MA, "anios_experiencia": 8.0,
    "siniestros_ultimos_6_anios": 1, "usa_rideshare": False,
}
res_npc = evaluar(PerfilCliente(id_caso="T-011", **pnpc))
txt_npc = resumen(res_npc, "es")
check("NPC" in txt_npc, "el NPC aparece en la salida")
check("Antes de cotizar" in txt_npc,
      "va en su propia linea, no mezclado con los bloqueantes")

# Y NO debe tumbar a INDETERMINADO a quien ya estaba listo: el NPC no
# decide elegibilidad, solo forma de pago.
check(len(res_npc.elegibles) > 0,
      "los carriers listos siguen listos aunque falte el NPC")
check("Listo para cotizar" in txt_npc, "la lista de listos se conserva")


print("\nCASO 12 · Memoria: cada turno se suma al anterior")
base = PerfilCliente(id_caso="MEM")
t1 = PerfilCliente(id_caso="MEM", tipo_licencia=TipoLicencia.MA,
                   anios_experiencia=8.0, siniestros_ultimos_6_anios=1)
f1, ag1, ac1 = fusionar(base, t1)
check(len(ag1) == 3 and not ac1, "primer turno agrega 3 campos, no actualiza nada")

# Segundo turno: agrega SDIP y CORRIGE la experiencia.
t2 = PerfilCliente(id_caso="MEM", sdip_rating=4, anios_experiencia=18.0)
f2, ag2, ac2 = fusionar(f1, t2)
check(f2.siniestros_ultimos_6_anios == 1, "conserva lo del turno anterior")
check(f2.anios_experiencia == 18.0, "gana lo ultimo cuando hay contradiccion")
check(len(ac2) == 1 and "8.0" in ac2[0] and "18.0" in ac2[0],
      f"reporta el cambio con los dos valores -> {ac2}")

# Un None NO borra: significa "no lo dijo en este mensaje", no "no lo tiene".
t3 = PerfilCliente(id_caso="MEM", edad_conductor=40)
f3, _, _ = fusionar(f2, t3)
check(f3.anios_experiencia == 18.0, "un None no borra un dato ya conocido")
check(f3.sdip_rating == 4, "ni tampoco los demas")


print("\nCASO 12b · La sesion no mezcla idiomas")
# Salio en uso real: en modo ingles la ayuda decia "QUOTING ASSISTANT"
# pero los comandos seguian en espanol (nuevo, casos, perfil, borrar) y
# el prompt decia [cliente]. Se ve como un descuido.
for clave, par in TEXTOS.items():
    check("es" in par and "en" in par, f"TEXTOS[{clave!r}] tiene los dos idiomas")
    # Algunas palabras son iguales en los dos idiomas por naturaleza
    # ("Carrier"), y los puntos suspensivos no son texto.
    iguales_a_proposito = {"pensando", "pide_carrier"}
    check(par["es"] != par["en"] or clave in iguales_a_proposito,
          f"TEXTOS[{clave!r}] esta realmente traducido")

ayuda_en = TEXTOS["ayuda"]["en"]
for palabra in ("new NAME", "case NAME", "cases", "profile", "quit"):
    check(palabra in ayuda_en, f"la ayuda en ingles menciona {palabra!r}")
for palabra in ("nuevo NOMBRE", "borrar"):
    check(palabra not in ayuda_en, f"y NO menciona {palabra!r} en espanol")

# Pero los comandos se aceptan en los dos idiomas siempre: rechazar uno
# que el usuario claramente quiso decir es friccion sin ganancia.
check("casos" in COMANDOS["casos"] and "cases" in COMANDOS["casos"],
      "acepta el comando en ambos idiomas")
check("salir" in COMANDOS["salir"] and "quit" in COMANDOS["salir"],
      "y tambien el de salida")


print("\nCASO 12c · Etiquetas uniformes: sustantivos, no preguntas")
# Salio en uso real: la lista mezclaba "Puntos SDIP" (sustantivo) con
# "¿hace rideshare?" (pregunta en minuscula con signos). En un listado
# separado por puntos, todas deben tener la misma forma gramatical.
mezcla: dict[str, Any] = {
    "tipo_licencia": TipoLicencia.MA, "anios_experiencia": 8.0,
}
txt_lab = resumen(evaluar(PerfilCliente(id_caso="T-012c", **mezcla)), "es")
check("¿" not in txt_lab, "ninguna etiqueta es una pregunta")
check("Claims" in txt_lab, "usa 'Claims', el termino que se usa en la oficina")
check("Siniestros" not in txt_lab, "y no 'Siniestros'")
check("NPC" in txt_lab, "usa la sigla NPC, no la frase larga")


print("\nCASO 17z · REGRESION: DUI debe activar slot filling, no texto libre")
# BUG REAL EN LA INTERFAZ WEB (15 ago 2026): tiene_violacion_mayor SI
# estaba en PREGUNTAS con su texto y tipo sino listos, pero nunca se
# agrego a ORDEN_DE_PREGUNTAS. Como slot filling solo activa botones para
# campos que aparecen en esa tupla, el DUI se quedaba pidiendo texto libre
# para siempre -- el usuario escribio "No tiene DUI" y "DUI negative" dos
# veces sin que nunca aparecieran los botones Si/No.
check("tiene_violacion_mayor" in ORDEN_DE_PREGUNTAS,
      "el DUI esta en el orden de preguntas de slot filling")

perfil_dui: dict[str, Any] = dict(PERFIL_LIMPIO)
del perfil_dui["tiene_violacion_mayor"]
sig = siguiente_campo_pendiente(PerfilCliente(id_caso="T-dui", **perfil_dui),
                                 ORDEN_DE_PREGUNTAS)
check(sig == "tiene_violacion_mayor",
      f"si es el unico campo que falta, se elige para preguntar -> {sig}")
check(sig is not None and PREGUNTAS[sig][0] == "sino",
      "y trae tipo sino -> activa botones, no texto")


print("\nCASO 17 · Slot filling: tras el LLM, cero modelo, todo determinista")
# Patron de la industria: "slot filling". Rasa, entre otros frameworks de
# dialogo orientado a tareas, bloquea al LLM para un slot en cuanto existe
# una asignacion determinista disponible. Es el mismo principio aplicado
# aca: el modelo solo interviene UNA vez por caso, en el primer mensaje.
perfil_parcial = PerfilCliente(
    id_caso="T-017", tipo_licencia=TipoLicencia.MA, anios_experiencia=8.0,
    siniestros_ultimos_6_anios=1, usa_rideshare=False,
)
siguiente = siguiente_campo_pendiente(perfil_parcial, ORDEN_DE_PREGUNTAS)
check(siguiente is not None, "hay al menos un campo pendiente")
siguiente = siguiente or ""
check(siguiente in PREGUNTAS, "hay un campo pendiente con pregunta cerrada")
check(siguiente == "sdip_rating", "y es el de mayor poder discriminante")

valor_ok = parsear_valor(siguiente, "4")
check(valor_ok == 4, "una respuesta valida se parsea sin tocar el modelo")

valor_amb = parsear_valor(siguiente, "no se, tal vez 4")
check(valor_amb is None,
      "una respuesta ambigua se rechaza en vez de adivinar")

# Las opciones cerradas (tipo 'opcion') solo aceptan las claves exactas o
# el texto exacto -- nunca un numero inventado de otra parte de la frase.
campo_lic: str = "tipo_licencia"
val_licencia = parsear_valor(campo_lic, "3")
check(val_licencia is not None, "una opcion valida por clave se acepta")
val_licencia_mal = parsear_valor(campo_lic, "quizas extranjera")
check(val_licencia_mal is None, "pero texto libre NO cuela como opcion")

# sino: acepta variantes conocidas, rechaza el resto.
check(parsear_valor("usa_rideshare", "si") is True, "'si' -> True")
check(parsear_valor("usa_rideshare", "no") is False, "'no' -> False")
check(parsear_valor("usa_rideshare", "tal vez") is None,
      "una respuesta que no es si/no se rechaza, no se adivina")

# Duraciones: la conversion la hace Python, nunca el modelo -- coherente
# con el resto del proyecto.
check(parsear_valor("meses_cobertura_continua", "3 años") == 36,
      "duracion con unidad se convierte deterministicamente")


print("\nCASO 14 · Poliza con varios conductores: entra donde entran TODOS")
# Las aseguradoras no compartimentan el riesgo entre conductores de una
# misma poliza: el historial de cada uno afecta al conjunto. Por eso la
# poliza es la INTERSECCION, no la union.
base_c: dict[str, Any] = dict(PERFIL_LIMPIO)
del base_c["anios_experiencia"]
del base_c["sdip_rating"]
perfil_bueno = PerfilCliente(
    id_caso="Juan", anios_experiencia=12.0, sdip_rating=99, **base_c
)
perfil_malo = PerfilCliente(
    id_caso="Maria", anios_experiencia=4.0, sdip_rating=6, **base_c
)

solo = evaluar_poliza({"Juan": perfil_bueno})
check(len(solo.elegibles) == 8, "un conductor limpio entra en los 8")

dos = evaluar_poliza({"Juan": perfil_bueno, "Maria": perfil_malo})
nombres_ok = {r.carrier for r in dos.elegibles}
check("MAPFRE" not in nombres_ok,
      "un conductor malo saca a la poliza de las voluntarias")
check("MAIP" in nombres_ok, "pero los residuales siguen aceptandola")

# Lo accionable: QUIEN bloquea, y que se abre excluyendolo.
bloqueado = next(r for r in dos.descartados if r.carrier == "MAPFRE")
check("Maria" in bloqueado.bloqueadores, "identifica al conductor que bloquea")
check(bloqueado.desbloquea_excluyendo == "Maria",
      "y dice que excluirla desbloquearia el carrier")
check(bloqueado.permite_exclusion, "MAPFRE permite 1 exclusion")

plymouth = next(r for r in dos.descartados if r.carrier == "Plymouth Rock")
check(not plymouth.permite_exclusion, "Plymouth Rock NO permite exclusiones")

txt_pol = redactar_poliza(dos, "es")
check("Maria" in txt_pol, "el texto nombra al bloqueador")
check("Excluyendo" in txt_pol, "y ofrece la exclusion como salida")
check("Plymouth Rock" in txt_pol, "y avisa cual no la permite")


print("\nCASO 15 · Reglas consultables y editables desde el chat")
# El objetivo: que quien conoce el negocio mantenga las reglas sin tocar
# codigo. Las reglas de underwriting cambian; el motor no.
txt_reglas = listar_reglas("MAPFRE", "es")
check("Puntos SDIP" in txt_reglas, "muestra las reglas del carrier")
check("150,000" in txt_reglas, "con los valores vigentes")
check("MAIP" not in txt_reglas, "y solo del carrier pedido")
check("SDIP" in listar_reglas("MAPFRE", "en"), "tambien en ingles")

# La validacion rechaza lo imposible ANTES de guardarlo. Un archivo de
# reglas corrupto rompe el motor entero.
malo_r = cambiar_regla("MAPFRE", "sdip_maximo", "500", "es")
check(not malo_r.ok, "rechaza un SDIP de 500")
malo2 = cambiar_regla("MAPFRE", "nombre", "otro", "es")
check(not malo2.ok, "y rechaza campos que no son editables")
malo3 = cambiar_regla("NoExiste", "sdip_maximo", "4", "es")
check(not malo3.ok, "y carriers que no existen")

# TODO campo editable tiene etiqueta en los dos idiomas.
for campo, meta in EDITABLES.items():
    check("es" in meta and "en" in meta, f"{campo} tiene etiqueta bilingue")


print("\nCASO 16 · Datos basicos: se piden SIEMPRE (el SME de carriers, 12 ago)")
# BUG EN USO REAL: con los 4 voluntarios ya descartados y los residuales
# sin exigir cobertura previa, el LAPSO desaparecia de la conversacion.
# El motor solo pedia campos que algun carrier vivo necesitara.
#
# el SME de carriers los listo como "la informacion basica requerida antes de que una
# decision pueda siquiera empezar". Un CSR los anota igual.
pb: dict[str, Any] = {
    "tipo_licencia": TipoLicencia.MA, "anios_experiencia": 5.0,
    "siniestros_ultimos_6_anios": 5, "npc_ultimos_24_meses": False,
    "usa_rideshare": False, "edad_conductor": 82,
    "tiene_violacion_mayor": False,
}
res_b = evaluar(PerfilCliente(id_caso="T-016", **pb))
check("dias_lapso_actual" in res_b.basicos_faltantes,
      "el lapso aparece aunque ningun carrier vivo lo exija")
check("sdip_rating" in res_b.basicos_faltantes, "y el SDIP tambien")
txt_b = resumen(res_b, "es")
check("Días de lapso" in txt_b, "y se muestran en la salida")
check(res_b.siguiente_pregunta is not None,
      "la conversacion no se queda muda con basicos sin recoger")

# Todos los basicos de el SME de carriers estan cubiertos.
for campo in ("tipo_licencia", "anios_experiencia", "sdip_rating",
              "siniestros_ultimos_6_anios", "dias_lapso_actual",
              "npc_ultimos_24_meses", "usa_rideshare", "millaje_anual"):
    check(campo in CAMPOS_BASICOS, f"{campo} esta en los basicos")


print("\nCASO 16c · NPC: lo que se puede deducir no se pregunta")
# CASO REAL: el usuario dijo "1 NPC hace 3 years" y el sistema seguia
# pidiendo el dato de 24 meses. Tres anios cae fuera de esa ventana.
#
# Y al reves: si hubo NPC dentro de los ultimos 12 meses, necesariamente
# hubo dentro de los 24 — doce esta contenido en veinticuatro.
sin_npc24 = PerfilCliente(id_caso="T-016c", npc_ultimos_12_meses=1)
check(sin_npc24.npc_24_deducido is True,
      "un NPC en 12 meses implica NPC en 24")
res_ded = evaluar(sin_npc24)
check("npc_ultimos_24_meses" not in res_ded.basicos_faltantes,
      "y por eso ya no se pregunta")

# Hacia abajo NO se deduce: saber que hubo NPC en 24 meses no dice si fue
# en los ultimos 12.
solo24 = PerfilCliente(id_caso="T-016d", npc_ultimos_24_meses=True)
check(solo24.npc_24_deducido is True, "el valor explicito manda")
sin_datos = PerfilCliente(id_caso="T-016e")
check(sin_datos.npc_24_deducido is None, "sin datos no se inventa nada")
cero12 = PerfilCliente(id_caso="T-016f", npc_ultimos_12_meses=0)
check(cero12.npc_24_deducido is None,
      "cero NPC en 12 meses NO implica cero en 24")


print("\nCASO 16b · No se extraen los campos que nadie dice en voz alta")
# El modelo inventaba "1 vehiculo, 1 conductor, 0 exclusiones" en frases
# que no mencionaban ninguno. Nadie dice "tengo 1 conductor".
# Se preguntan, no se infieren.
for campo in ("num_vehiculos", "num_conductores", "conductores_excluidos"):
    check(campo not in CAMPOS_HISTORIAL and campo not in CAMPOS_VEHICULO,
          f"{campo} queda fuera de la extraccion")


print("\nCASO 13 · La salida NUNCA cuenta carriers, los nombra")
# Decir "listo para cotizar en 8 carriers" obliga al CSR a preguntar
# cuales. Nombrarlos siempre cuesta una linea y evita el ida y vuelta.
limpio_todo = evaluar(PerfilCliente(**PERFIL_LIMPIO))
txt_todo = resumen(limpio_todo, "es")
for numero in ("8 carriers", "7 carriers", "los 8", "8 opciones"):
    check(numero not in txt_todo, f"no dice {numero!r}")
check("MAPFRE" in txt_todo and "MAIP" in txt_todo,
      "nombra los carriers uno por uno")


print("\nCASO 8 · Traducciones completas y bilingues")
faltan = cobertura_de_traducciones()
check(not faltan, f"todos los codigos traducidos a es/en -> {faltan}")
sin_campo = campos_sin_traducir()
check(not sin_campo, f"todos los campos del perfil traducidos -> {sin_campo}")
res = evaluar(PerfilCliente(id_caso="T-008", anios_experiencia=3))
es, en = redactar(res, "es"), redactar(res, "en")
check("experiencia" in es and "experience" in en, "redacta en ambos idiomas")
check(es != en, "las dos versiones son distintas")


print("\n" + "=" * 60)
if fallos:
    print(f"{len(fallos)} FALLAS")
    for f in fallos:
        print(f"  - {f}")
    raise SystemExit(1)
print("TODOS LOS CASOS PASAN")
