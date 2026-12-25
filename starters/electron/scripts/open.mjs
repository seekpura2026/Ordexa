// 给人打开用：打一个包，用一个自己的数据目录，放好演示数据。关掉窗口或按 Ctrl-C 就停，数据一起删。
import { execSync, spawn } from 'node:child_process'
import { once } from 'node:events'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { open } from '../src/store.js'
import { BUILT_BIN } from './launch.mjs'

execSync('pnpm pack:dir', { stdio: 'inherit' })
const data = fs.mkdtempSync(path.join(os.tmpdir(), 'supplies-open-'))
const store = open(path.join(data, 'supplies.db'))
store.add('A4 纸', 2)
store.add('订书钉', 1)
store.receive(1, true)
store.close()

const child = spawn(BUILT_BIN, [`--user-data-dir=${data}`], { stdio: 'ignore' })
for (const signal of /** @type {const} */ (['SIGINT', 'SIGTERM'])) process.on(signal, () => child.kill())
console.log(`开着了，没有账号，谁都能用。数据在 ${data}，关掉窗口就删。`)
await once(child, 'exit')
fs.rmSync(data, { recursive: true, force: true, maxRetries: 5 })
