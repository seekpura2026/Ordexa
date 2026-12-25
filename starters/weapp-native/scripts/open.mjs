// 打开看：浏览器替身，后端在上一层的就带着演示数据和账号一起开。端口用 E2E_PORT，没设就挑一个空的。按 Ctrl-C 停。
process.argv[2] = 'open'
await import('../preview/serve.mjs')
