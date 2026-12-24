#!/bin/sh
# 打印库存和每条申领。只打印各版本都有的字段，升级前后才能比。用法：sh deploy/read.sh <端口>
set -eu
curl -fsS --max-time 10 "http://127.0.0.1:$1/api/requests" |
  node -e "let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{const b=JSON.parse(s);console.log(b.items[0].stock,JSON.stringify(b.requests.map(r=>[r.id,r.item,r.quantity])))})"
