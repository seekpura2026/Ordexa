#!/bin/sh
# 用短信验证码登录，打印以后要带的头。用法：sh deploy/login.sh <端口> <演练的名字>
set -eu
curl -fsS --max-time 10 -X POST -H 'content-type: application/json' -d '{"phone":"13800000001"}' "http://127.0.0.1:$1/api/code" > /dev/null
docker exec "$2-fakes-1" node rehearse-fakes.mjs received sms |
  node -e "let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{const {phone,code}=JSON.parse(s).at(-1).body;console.log('authorization: '+phone+' '+code)})"
