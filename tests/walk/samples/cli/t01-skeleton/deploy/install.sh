set -e
mkdir -p "$1/bin" "$1/versions" "$1/home"
cp dist/supplies "$1/versions/$2"
ln -sf "../versions/$2" "$1/bin/supplies"
