#!/usr/bin/env bash
# VERSIONES.md tiene las mismas versiones y fechas que CHANGELOG.md, en el mismo
# orden, y el README lo enlaza.
# Uso: bash scripts/tests/test-versiones.sh [carpeta del repo]
set -euo pipefail
cd "${1:-$(dirname "$0")/../..}"

# auto-tag.yml crea el tag con solo leer «## [X.Y.Z]»: un encabezado sin fecha también cuenta.
sin_fecha="$(grep -E '^## \[[0-9]+\.[0-9]+\.[0-9]+\]' CHANGELOG.md | grep -vE '^## \[[0-9.]+\] - [0-9]{4}-[0-9]{2}-[0-9]{2}$' || true)"
[ -z "$sin_fecha" ] || { echo "FALLA: en CHANGELOG.md falta « - AAAA-MM-DD» en: $sin_fecha"; exit 1; }

changelog="$(sed -nE 's/^## \[([0-9]+\.[0-9]+\.[0-9]+)\] - ([0-9-]+).*/\1 \2/p' CHANGELOG.md)"
# La versión del texto y la del enlace tienen que ser la misma. Sin enlace, solo la
# 0.1.0, que no tiene tag.
versiones="$(sed -nE 's/^\| \[`v([0-9.]+)`\]\([^)]*\/v([0-9.]+)\) \| ([0-9-]+) \| .+ \|$/\1 \2 \3/p; s/^\| `v(0\.1\.0)` \| ([0-9-]+) \| .+ \|$/\1 \1 \2/p' VERSIONES.md | awk '$1 == $2 { print $1, $3 }')"

[ -n "$changelog" ] || { echo "FALLA: no se encontró ninguna versión en CHANGELOG.md"; exit 1; }
if [ "$changelog" != "$versiones" ]; then
  echo "FALLA: VERSIONES.md no coincide con CHANGELOG.md (< CHANGELOG, > VERSIONES):"
  diff <(echo "$changelog") <(echo "$versiones") || true
  exit 1
fi
grep -q '](\./VERSIONES\.md)' README.md || { echo "FALLA: el README no enlaza VERSIONES.md"; exit 1; }
echo "OK: VERSIONES.md al día ($(echo "$changelog" | wc -l | tr -d ' ') versiones)"
