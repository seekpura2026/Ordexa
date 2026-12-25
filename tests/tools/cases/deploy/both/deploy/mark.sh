#!/bin/sh
set -eu
curl -fsS --max-time 10 -X POST "http://127.0.0.1:$1/api/notes"
