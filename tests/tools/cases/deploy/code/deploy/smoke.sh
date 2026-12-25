#!/bin/sh
# 没登录进不去，登录了读得到
set -eu
[ "$(curl -s --max-time 10 -o /dev/null -w '%{http_code}' "http://127.0.0.1:$1/api/notes")" = 401 ]
sh deploy/read.sh "$1" "$2"
