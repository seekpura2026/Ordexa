# 放一版进去，换过去
set -e
mkdir -p "$1/versions"
cp -R dist "$1/versions/$2"
ln -sfn "versions/$2" "$1/now"
