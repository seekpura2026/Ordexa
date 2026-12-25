import { mkdirSync, readdirSync, writeFileSync } from 'node:fs'

/** 等到两个测试进程都走到这里：证明它们真的在同时跑。 */
export async function meet(place: string, who: string) {
  mkdirSync(`met/${place}`, { recursive: true })
  writeFileSync(`met/${place}/${who}`, '')
  for (const end = Date.now() + 15_000; readdirSync(`met/${place}`).length < 2;) {
    if (Date.now() > end) throw new Error('另一个测试进程一直没来')
    await new Promise((resolve) => setTimeout(resolve, 50))
  }
}
