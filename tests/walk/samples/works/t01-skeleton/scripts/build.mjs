// 静态文件原样抄到 dist/
import { cpSync, rmSync } from 'node:fs'
rmSync('dist', { recursive: true, force: true })
cpSync('site', 'dist', { recursive: true })
