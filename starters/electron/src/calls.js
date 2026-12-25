// 页面能叫主进程做的事，全在这里登记。名字就是 package/design/api.json 里的 /ipc/<名字>。
// 参数在这里再查一次：页面查过的不算数。不行就 throw new Refusal('错误码')，页面拿到 { error }，成了拿到 { data }。

export class Refusal extends Error {
  /** why 只进日志，页面看到的是错误码。 @param {string} code @param {string} [why] */
  constructor(code, why) { super(why ? `${code}：${why}` : code); this.code = code }
}

/** @typedef {{ store: import('./store.js').Store, save: (name: string, text: string) => Promise<string> }} Context */
/** @param {unknown} input @returns {Record<string, unknown>} */
const fields = (input) => (typeof input === 'object' && input !== null ? { ...input } : {})
/** @param {unknown} value @param {number} most @returns {value is number} */
const whole = (value, most) => Number.isSafeInteger(value) && Number(value) >= 1 && Number(value) <= most

/** 表格软件会把 = + - @ 开头的当公式算，前面加个单引号。 @param {string | number} value */
const cell = (value) => `"${String(value).replace(/^[=+\-@\t\r]/, "'$&").replaceAll('"', '""')}"`

export const calls = {
  /** @param {Context} context */
  'request-list': ({ store }) => store.list(),

  /** @param {Context} context @param {unknown} input */
  'request-add': ({ store }, input) => {
    const { item, quantity } = fields(input), name = typeof item === 'string' ? item.trim() : ''
    if (name.length < 1 || name.length > 50 || !whole(quantity, 99)) throw new Refusal('BAD_REQUEST')
    store.add(name, quantity)
    return store.list()
  },

  /** @param {Context} context @param {unknown} input */
  'request-receive': ({ store }, input) => {
    const { id, received } = fields(input)
    if (!whole(id, Number.MAX_SAFE_INTEGER) || typeof received !== 'boolean') throw new Refusal('BAD_REQUEST')
    if (!store.receive(id, received)) throw new Refusal('NOT_FOUND')
    return store.list()
  },

  /** 返回存成了哪个文件，没存就是空的。 @param {Context} context */
  'request-export': ({ store, save }) => {
    const rows = [['物品', '数量', '领到了'], ...store.list().map((one) => [one.item, one.quantity, one.received ? '是' : '否'])]
    return save('办公用品申领.csv', '\uFEFF' + rows.map((row) => row.map(cell).join(',') + '\r\n').join(''))
  },
}
