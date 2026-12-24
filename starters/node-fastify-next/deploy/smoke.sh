#!/bin/sh
# 冒烟：网站和数据库都要通。用法：sh deploy/smoke.sh <端口>
set -eu
curl -fsS --max-time 10 "http://127.0.0.1:$1/api/health"
curl -fsS --max-time 10 -o /dev/null "http://127.0.0.1:$1/"
