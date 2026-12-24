#!/bin/sh
# 从正式接口申领 1 支笔。用法：sh deploy/mark.sh <端口>
set -eu
curl -fsS --max-time 10 -X POST -H 'content-type: application/json' -d '{"item":"pen","quantity":1}' "http://127.0.0.1:$1/api/requests"
