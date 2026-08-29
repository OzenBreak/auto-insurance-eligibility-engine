#!/usr/bin/env bash
# verificar.sh — pasada de calidad y seguridad sobre el proyecto.
# Se corre antes de dar por bueno cualquier cambio.
#
# Instalación por única vez (CachyOS / Arch):
#   sudo pacman -S ruff
#   pip install mypy bandit pip-audit
#
# Las cuatro primeras capas atrapan errores MECÁNICOS. Ninguna atrapa
# errores de DOMINIO: código correcto que hace lo incorrecto para el
# negocio. Para eso está el paso 5.

set -uo pipefail
fallo=0

echo "── 1. RUFF · errores, bugs y reglas de seguridad ──────────────"
# S   = reglas de Bandit reimplementadas en Ruff (rápidas)
# B   = flake8-bugbear, atrapa errores lógicos reales
# DTZ = fechas sin zona horaria — crítico acá: el reloj de 6 años del
#       SDIP se cuenta en días y la máquina está en otra zona que MA
ruff check --select E,F,W,B,S,SIM,UP,DTZ,C4,RET . || fallo=1

echo
echo "── 2. MYPY · consistencia de tipos ────────────────────────────"
mypy . --ignore-missing-imports || fallo=1

echo
echo "── 3. BANDIT · análisis de seguridad completo ─────────────────"
# B105 omitido: `VARIABLE_PASS = "UNDERWRITING_PASS"` es el NOMBRE de una
# variable de entorno, no una contraseña. La contraseña real nunca aparece
# en el código — si la variable no está definida, la edición se deshabilita.
#
# B310 omitido: urlopen en extractor.py usa URL_OLLAMA, una constante del
# módulo, y el propio código verifica el esquema antes de abrirla. No hay
# forma de que una URL externa llegue ahí.
#
# B311 omitido: `random` en generador.py produce DATOS DE PRUEBA sintéticos,
# no secretos. La semilla fija es un requisito — la misma corrida debe dar
# los mismos clientes para que un caso que rompe el motor sea reproducible.
# Si algún día se generan tokens o contraseñas, usar `secrets` y quitar esto.
bandit -r . -q --skip B311,B310,B105 --exclude ./__pycache__ || fallo=1

echo
echo "── 4. PIP-AUDIT · vulnerabilidades en dependencias ────────────"
# CORRECCIÓN de dos bugs de la versión anterior de este script:
#
# Bug 1: `pip-audit || echo "no instalado"` — pip-audit devuelve código
#        distinto de cero cuando ENCUENTRA vulnerabilidades, no solo
#        cuando falta. El mensaje "no instalado" salía justo cuando el
#        hallazgo era real. Un fallo reportado al revés es peor que
#        ninguno: entrena a ignorar la salida.
#
# Bug 2: sin `-r`, escanea TODO el Python del sistema, incluyendo lo
#        que instaló pacman. Mezcla vulnerabilidades del sistema
#        operativo con las del proyecto. Son responsabilidades
#        distintas: el sistema se arregla con `pacman -Syu`, el
#        proyecto con pip.
if ! command -v pip-audit >/dev/null 2>&1; then
    echo "  pip-audit no instalado — omitido"
elif [ -f requirements.txt ]; then
    pip-audit -r requirements.txt || fallo=1
else
    echo "  Sin requirements.txt — el proyecto usa solo librería estándar."
    echo "  Superficie de ataque por dependencias: cero."
    echo "  Crear requirements.txt cuando entren librerías externas."
fi

echo
echo "── 5. PRUEBAS · el código hace lo que debe ────────────────────"
# Única capa que ve errores de DOMINIO. Un linter no sabe que SDIP 99
# significa récord impecable y no 99 puntos.
if python3 prueba_rmv.py > /dev/null 2>&1 && python3 test_motor.py > /dev/null 2>&1 && python3 reporte.py --es > /dev/null 2>&1; then
    echo "  OK"
else
    echo "  FALLA"
    fallo=1
fi

echo
echo "── 6. JAVASCRIPT · sintaxis del HTML embebido en web.py ───────"
# El HTML/JS de web.py vive dentro de un string de Python. Ruff y mypy no
# pueden validar JS, así que un backslash mal puesto (como el que se coló
# al generar botones dinamicos con comillas anidadas) pasaba las 5 capas
# sin que nadie lo notara hasta abrir el navegador. Se extrae el <script>
# y se valida con `node --check`, que sí entiende JS de verdad.
if command -v node >/dev/null 2>&1; then
    python3 -c "
import re, sys
import web
m = re.search(r'<script>(.*?)</script>', web.PAGINA, re.S)
if not m:
    print('  No se encontró <script> en PAGINA'); sys.exit(1)
open('/tmp/_web_check.js', 'w').write(m.group(1))
" || fallo=1
    if node --check /tmp/_web_check.js 2>&1; then
        echo "  OK"
    else
        echo "  FALLA — hay un error de sintaxis en el JS de web.py"
        fallo=1
    fi
    rm -f /tmp/_web_check.js
else
    echo "  node no está instalado — omitido"
fi
echo
if [ $fallo -eq 0 ]; then
    echo "TODO LIMPIO"
else
    echo "HAY HALLAZGOS — revisar arriba"
fi
exit $fallo
