#!/bin/sh
# 部署演练用的 compose.sh，用法一样。有 scripts/fakes/ 就把假服务带上，网站的地址变量指过去；正式部署只用 compose.sh，那里没有假服务。
set -eu
name=$1; version=$2; port=$3; shift 3
if [ -d scripts/fakes ]; then
  urls=$(node scripts/rehearse-fakes.mjs env)
  export $urls
  set -- -f deploy/compose.fakes.yml "$@"
fi
exec sh deploy/compose.sh "$name" "$version" "$port" "$@"
