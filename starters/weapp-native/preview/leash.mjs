// 跟着我们一起停：标准输入那根管子断了（我们被直接杀掉了），就给自己发停的信号，照平常的办法收尾。backend.mjs 开后端时带上它。
process.stdin.on('end', () => process.kill(process.pid, 'SIGTERM')).on('error', () => process.kill(process.pid, 'SIGTERM')).resume()
