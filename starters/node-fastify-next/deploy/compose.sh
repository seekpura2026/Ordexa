#!/bin/sh
# 用法：sh deploy/compose.sh <名字> <版本> <端口> <docker compose 的参数…>
set -eu
name=$1; version=$2; port=$3; shift 3
export APP_IMAGE="$name:$version" APP_PORT="$port" DB_PASSWORD="${DB_PASSWORD:-rehearsal}"
exec docker compose -p "$name" -f deploy/compose.yml "$@"
