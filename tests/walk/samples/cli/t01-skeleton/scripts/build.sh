set -e
mkdir -p "$1"
python3 -m zipapp app -o "$1/supplies" -p '/usr/bin/env python3'
chmod +x "$1/supplies"
