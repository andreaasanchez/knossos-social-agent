#!/usr/bin/env bash
# Actualiza el servidor a la última versión de GitHub sin tocar los datos.
# Uso (en el servidor):  ./actualizar.sh
set -e
cd "$(dirname "$0")"
mkdir -p backups
STAMP=$(date +%Y%m%d-%H%M)
echo "→ Copia de seguridad de los datos (backups/pre-update-$STAMP.tar.gz)"
tar czf "backups/pre-update-$STAMP.tar.gz" --ignore-failed-read .env config.yaml weeks editorial context library 2>/dev/null || true
echo "→ Descargando cambios"
git pull --ff-only
echo "→ Reconstruyendo y reiniciando"
docker compose up -d --build
docker image prune -f >/dev/null
echo "→ Estado"
docker compose ps
echo "→ Últimas líneas del worker"
docker compose logs --tail 15 worker