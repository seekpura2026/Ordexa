import type { calls } from './calls.js'

type Calls = typeof calls
type Answer<T> = { data: T; error?: undefined } | { data?: undefined; error: string }

declare global {
  interface Window {
    desk: {
      /** 没登记过的名字，类型检查就不过。 */
      call<K extends keyof Calls>(name: K, input?: unknown): Promise<Answer<Awaited<ReturnType<Calls[K]>>>>
      onCommand(run: (name: string) => void): void
    }
  }
}
