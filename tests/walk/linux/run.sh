#!/bin/sh
# 在 Linux 容器里走到 verify（容器里没有 Docker，部署演练不在这里跑）。用法：sh tests/walk/linux/run.sh [起步模板]
set -eu
cd "$(dirname "$0")/../../.."
docker build -q -t ordexa-dev-linux tests/walk/linux
exec docker run --rm --init --name "ordexa-dev-linux-$$" -v "$PWD:/repo:ro" ordexa-dev-linux bash -c '
  set -e
  service postgresql start >/dev/null
  su postgres -c "psql -qc \"create role app superuser login password '"'app'"'\""
  export DATABASE_URL=postgres://app:app@127.0.0.1:5432/postgres
  python3 --version; node --version
  python3 tests/walk/walk.py --work /tmp/walk --starter "$1" --until verify
' walk "${1:-node-next}"
