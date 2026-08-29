"""Verificación de rmv.py contra el ejemplo simulado del RMV."""

from datetime import date

from perfil_cliente import PerfilCliente
from rmv import (
    Inspeccion,
    PolizaRMV,
    RegistroLicencia,
    analizar_cobertura,
    calcular_anios_experiencia,
    calcular_millaje_anual,
)

HOY = date(2026, 8, 8)

insp = [
    Inspeccion(date(2025, 9, 29), 126594),
    Inspeccion(date(2024, 9, 18), 108711),
    Inspeccion(date(2023, 8, 21), 85212, "Reinspection"),
    Inspeccion(date(2023, 8, 17), 84772, aprobo=False),
    Inspeccion(date(2020, 6, 1), 44604),
    Inspeccion(date(2019, 5, 3), 25968),
    Inspeccion(date(2018, 6, 8), 13710),
    Inspeccion(date(2017, 6, 5), 6508),
    Inspeccion(date(2016, 5, 18), 31),
]
lic = [
    RegistroLicencia(
        date(2024, 7, 2), "Class D License", "Class D License", "Reinstatement"
    ),
    RegistroLicencia(
        date(2024, 2, 25), "Class D License", "Class D License", "Renewal"
    ),
    RegistroLicencia(
        date(2022, 8, 15), "Class D License", "Class D License", "Amendment"
    ),
    RegistroLicencia(
        date(2020, 10, 31), "Class D License", "Class D License", "Amendment"
    ),
    RegistroLicencia(
        date(2019, 11, 29), "Class D License", "Class D License", "New Issuance"
    ),
    RegistroLicencia(
        date(2018, 6, 20), "Class D Permit", "Junior Operator License", "New Issuance"
    ),
]
pol = [
    PolizaRMV(
        date(2022, 12, 10), date(2023, 6, 10), date(2023, 4, 9), "Non-Payment", 0
    ),
    PolizaRMV(
        date(2021, 11, 15), date(2022, 11, 15), date(2022, 5, 30), "Non-Payment", 1056
    ),
    PolizaRMV(date(2021, 9, 2), date(2022, 9, 2), date(2021, 11, 12), "Other", 0),
    PolizaRMV(
        date(2021, 2, 22), date(2022, 2, 22), date(2021, 9, 1), "Financed Account", 1457
    ),
    PolizaRMV(
        date(2020, 10, 15), date(2021, 4, 15), date(2020, 11, 23), "Non-Payment", 0
    ),
    PolizaRMV(date(2020, 4, 15), date(2020, 10, 15)),
    PolizaRMV(date(2019, 7, 6), date(2020, 7, 6), date(2020, 2, 10), "Non-Payment", 0),
]

m = calcular_millaje_anual(insp)
print("MILLAJE ANUAL")
print(f"  {m.millaje_anual:,} millas/año")
print(f"  {m.millas_recorridas:,} millas en {m.dias} días")
print(f"  ({m.fecha_inicial} -> {m.fecha_final})")
print(f"  aviso: {m.advertencia}")

print("\nTRAMPA: si no exigiéramos separación mínima")
m2 = calcular_millaje_anual([i for i in insp if i.fecha.year == 2023], dias_minimos=0)
print(f"  {m2.millaje_anual:,} millas/año  <- absurdo, {m2.dias} días entre lecturas")

e = calcular_anios_experiencia(lic, HOY)
print("\nEXPERIENCIA")
print(f"  {e.anios} años desde {e.fecha_primera_licencia}")
print(f"  ignorado: {e.ignorados}")
permit = round((HOY - date(2018, 6, 20)).days / 365.25, 2)
print(f"  si contáramos el permit: {permit} años")

c = analizar_cobertura(pol, HOY)
print("\nCOBERTURA")
print(f"  lapso actual: {c.dias_lapso_actual} días")
print(f"  NPC en 24 meses: {c.npc_ultimos_24_meses}")
print(f"  NPC en 12 meses: {c.npc_ultimos_12_meses}")
print(f"  lapsos históricos: {len(c.lapsos or [])}")

print("\nSDIP — el bug corregido")
for r in (99, 98, 9, 4):
    p = PerfilCliente(sdip_rating=r)
    print(f"  rating {r:>2} -> {p.sdip_puntos_efectivos} puntos efectivos")
