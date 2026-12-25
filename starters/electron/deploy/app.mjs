// 部署演练用：node deploy/app.mjs <做什么> <演练目录> [哪一版]。照“装到电脑上”来演：成品不是源码。
import fs from 'node:fs'
import path from 'node:path'
import { APP, BIN, BUILT, launch } from '../scripts/launch.mjs'

const [step = '', dir = '', version = ''] = process.argv.slice(2)
const at = (/** @type {string[]} */ ...names) => path.join(dir, ...names)
const drop = (/** @type {string[]} */ ...names) => names.forEach((name) => fs.rmSync(at(name), { recursive: true, force: true }))
/** @param {string} from @param {string} to */
const copy = (from, to) => fs.cpSync(from, to, { recursive: true, verbatimSymlinks: true, mode: fs.constants.COPYFILE_FICLONE })
const data = at('data')

/** 打开装好的程序，看得到主窗口、数据打得开，再做 run。 @param {(page: import('@playwright/test').Page) => Promise<unknown>} [run] */
async function use(run, end = 'close') {
  const desk = await launch(at('Applications', BIN), data)
  try {
    await desk.page.getByLabel('物品').waitFor({ timeout: 5_000 }) // 数据打不开时，这个框不出来
    await run?.(desk.page)
  } catch (error) { await desk.kill(); throw error }
  await (end === 'close' ? desk.close() : desk.kill())
}

/** @type {Record<string, () => unknown>} */
const STEPS = {
  keep: () => { drop(`pkg/${version}`); copy(BUILT, at('pkg', version, APP)) },
  install: () => { drop('Applications'); copy(at('pkg', version, APP), at('Applications', APP)) }, // 数据不动
  smoke: () => use(),
  mark: () => use(async (page) => {
    await page.getByLabel('物品').fill('演练的订书钉')
    await page.getByLabel('数量').fill('3')
    await page.keyboard.press('Enter')
    await page.getByRole('listitem').first().waitFor()
  }),
  read: () => use(async (page) => console.log((await page.getByRole('listitem').locator('span').allTextContents()).join('\n'))),
  restart: async () => { await use(undefined, 'kill'); await use() }, // 正开着就强行结束，再打开
  backup: () => { drop('backup'); copy(data, at('backup')) },
  wipe: () => drop('data'),
  restore: () => { drop('data'); copy(at('backup'), data) },
  uninstall: () => drop('Applications'),
  clear: () => drop('pkg', 'Applications', 'data', 'backup'),
}
if (!STEPS[step] || !dir) throw new Error(`用法：node deploy/app.mjs ${Object.keys(STEPS).join('|')} <演练目录> [哪一版]`)
await STEPS[step]()
process.exit() // 调试端口的连接还开着，不等它
