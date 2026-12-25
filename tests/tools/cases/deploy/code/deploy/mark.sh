#!/bin/sh
set -eu
login=$(sh deploy/login.sh "$1" "$2")
curl -fsS --max-time 10 -X POST -H "$login" "http://127.0.0.1:$1/api/notes"
