// 页面。只能通过 window.desk 叫主进程做事。
/** 每个错误码说一句人话：出了什么事，接下来怎么办。 @type {Record<string, string>} */
const WORDS = {
  BAD_REQUEST: '物品写 1 到 50 个字，数量写 1 到 99。',
  NOT_FOUND: '这一条已经不在了。',
  FAILED: '没有做成。看看磁盘满没满、那个位置能不能写，再试一次。',
  NEWER_DATA: '这份数据是更新的版本写的，这一版打不开。请装回新版；数据原样没动。',
  UPGRADE_FAILED: '数据升级没有做成，已经退回升级前的样子，一条没少。请先用回旧版，并告诉我们。',
  BROKEN: '数据文件打不开。它还在原处，没有改动。',
}
/** @template {HTMLElement} T @param {string} id @returns {T} */
const el = (id) => /** @type {T} */ (document.getElementById(id))
const form = /** @type {HTMLFormElement} */ (el('form')), say = el('say'), list = el('list')
const item = /** @type {HTMLInputElement} */ (el('item')), quantity = /** @type {HTMLInputElement} */ (el('quantity'))

/** 叫主进程做事。连叫都没叫成的（名字没登记），当场报出来，也给人一句话，不让人干等。 @type {typeof window.desk.call} */
const call = async (name, input) => {
  try { return await window.desk.call(name, input) } catch (error) { reportError(error); return { error: 'FAILED' } }
}

/** @param {string} text */
const tell = (text, bad = false) => { say.textContent = text; say.classList.toggle('bad', bad) }

/** 把列表画成最新的样子；没做成就说为什么，列表不动。 @param {Awaited<ReturnType<typeof ask>>} answer */
function show({ data, error }) {
  if (error !== undefined) return tell(WORDS[error] ?? error, true)
  tell(data.length ? '' : '还没有申领过。写上物品和数量，按回车。')
  const focused = document.activeElement?.id ?? ''
  list.replaceChildren(...data.map((one) => {
    const row = document.createElement('li'), label = document.createElement('label'), box = document.createElement('input'), words = document.createElement('span')
    Object.assign(box, { type: 'checkbox', id: `received-${one.id}`, checked: one.received })
    box.addEventListener('change', async () => {
      const answer = await call('request-receive', { id: one.id, received: box.checked })
      if (answer.error) box.checked = one.received // 没存上，勾也退回去
      show(answer)
    })
    label.append(box, '领到了')
    words.textContent = `${one.item} × ${one.quantity}`
    row.append(words, label)
    return row
  }))
  document.getElementById(focused)?.focus() // 换掉了整个列表，焦点还给原来那一条
}
const ask = () => call('request-list')

form.addEventListener('submit', async (event) => {
  event.preventDefault()
  const answer = await call('request-add', { item: item.value, quantity: quantity.valueAsNumber })
  show(answer)
  if (answer.data) { item.value = ''; quantity.value = '1' }
  item.focus()
})

/** 菜单里的命令。 @type {Record<string, () => unknown>} */
const COMMANDS = {
  new: () => item.focus(),
  export: async () => {
    const { data, error } = await call('request-export')
    if (error !== undefined) tell(WORDS[error] ?? error, true)
    else if (data) tell(`导出到 ${data} 了。`)
  },
  receive: () => {
    const box = document.activeElement?.closest('li')?.querySelector('input')
    if (box) box.click()
    else tell('先用 Tab 键走到要改的那一条。')
  },
}
window.desk.onCommand((name) => COMMANDS[name]?.())

const first = await ask()
if (first.error !== undefined) form.hidden = true // 数据打不开，写了也存不下
show(first)
