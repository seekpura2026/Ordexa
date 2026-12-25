// 微信自己弹的几样：选择器、提示、确认、操作菜单。真的长相以微信为准，这里只保证点得到、读得出、对比度够。
const make = (tag, props = {}, ...kids) => { const el = Object.assign(document.createElement(tag), props); el.append(...kids); return el }

/** 开一层，返回关掉它的函数。leave：点外面、按 Esc。 */
function open(kind, title, body, leave) {
  const back = document.activeElement
  const box = make('div', { className: `wx-${kind}`, tabIndex: -1 }, ...body)
  box.setAttribute('role', 'dialog'); box.setAttribute('aria-modal', 'true'); box.setAttribute('aria-label', title)
  const mask = make('div', { className: 'wx-mask' }, box)
  const close = () => { mask.remove(); document.querySelector('#shell').inert = false; back?.focus?.() }
  if (leave) {
    let began = false // 打开它的那一下，浏览器随后还会补一个 click 落在这一层上，不算
    mask.addEventListener('pointerdown', (e) => { began = e.target === mask })
    mask.addEventListener('click', (e) => { if (began && e.target === mask) { close(); leave() } })
    box.addEventListener('keydown', (e) => { if (e.key === 'Escape') { close(); leave() } })
  }
  mask.addEventListener('mousedown', (e) => { if (e.target === mask) e.preventDefault() }) // 焦点留在里面
  document.body.append(mask); document.querySelector('#shell').inert = true; box.focus()
  return close
}
const button = (text, className, onclick) => make('button', { type: 'button', textContent: text, className, onclick })

export function modal({ title = '', content = '', showCancel = true, cancelText = '取消', confirmText = '确定', editable = false, placeholderText = '' }) {
  return new Promise((done) => {
    const input = editable && make('input', { value: content, placeholder: placeholderText })
    if (input) input.setAttribute('aria-label', title || placeholderText || '填写')
    const end = (confirm) => { close(); done({ confirm, cancel: !confirm, ...(input && confirm ? { content: input.value } : {}), errMsg: 'showModal:ok' }) }
    const close = open('modal', title || content, [
      ...(title ? [make('h2', { textContent: title })] : []), input || make('p', { textContent: content }),
      make('div', { className: 'wx-acts' }, ...(showCancel ? [button(cancelText, '', () => end(false))] : []), button(confirmText, 'wx-go', () => end(true))),
    ])
  })
}

export function sheet({ itemList, alertText }) {
  return new Promise((done, fail) => {
    const no = () => fail({ errMsg: 'showActionSheet:fail cancel' })
    const close = open('sheet', alertText || '请选择', [
      ...(alertText ? [make('p', { textContent: alertText })] : []),
      ...itemList.map((text, tapIndex) => button(text, 'wx-row', () => { close(); done({ tapIndex, errMsg: 'showActionSheet:ok' }) })), button('取消', 'wx-row', () => { close(); no() }),
    ], no)
  })
}

/** 选择器。selector 报出去的是序号，写成字；multiSelector 是一串序号；date、time 是文字。微信里就是这样。 */
export function pick({ title, mode, value, start, end, columns, moved, done, left }) {
  const names = ['第一列', '第二列', '第三列', '第四列', '第五列']
  let read, body
  if (mode === 'selector') {
    const [list] = columns()
    let at = Number(value) || 0
    read = () => String(at)
    const rows = list.map((text, n) => button(text, 'wx-row', () => { at = n; paint() }))
    const paint = () => rows.forEach((row, n) => { row.setAttribute('role', 'option'); row.setAttribute('aria-selected', String(n === at)) })
    paint()
    const box = make('div', { className: 'wx-list' }, ...rows)
    box.setAttribute('role', 'listbox'); box.setAttribute('aria-label', title)
    body = [box]
  } else if (mode === 'multiSelector') {
    body = columns().map((_, n) => { const one = make('select', { onchange: () => { moved(n, one.selectedIndex); setTimeout(fill) } }); one.setAttribute('aria-label', names[n] ?? `第 ${n + 1} 列`); return one })
    const fill = () => columns().forEach((list, n) => {
      const one = body[n], at = one.options.length ? one.selectedIndex : Number(value?.[n]) || 0
      if ([...one.options].map((o) => o.text).join('\n') !== list.join('\n')) one.replaceChildren(...list.map((text) => new Option(text)))
      one.selectedIndex = Math.min(at, list.length - 1)
    })
    fill()
    read = () => body.map((one) => one.selectedIndex)
  } else {
    const input = make('input', { type: mode, value: value || '', min: start || '', max: end || '' })
    input.setAttribute('aria-label', title)
    read = () => input.value
    body = [input]
  }
  const close = open('sheet', title, [
    make('div', { className: 'wx-acts' }, button('取消', '', () => { close(); left() }), make('b', { textContent: title }), button('确定', 'wx-go', () => {
      const chosen = read()
      if (!chosen.length || !(body[0].checkValidity?.() ?? true)) return // 没选，或者不在范围里：微信里根本滚不到那里
      close(); done(chosen)
    })), ...body,
  ], left)
}

export function toast({ title, duration = 1500, icon }, stays) {
  document.querySelector('#toast')?.remove()
  const el = make('div', { id: 'toast', textContent: title })
  el.setAttribute('role', icon === 'error' ? 'alert' : 'status')
  document.body.append(el)
  if (!stays) setTimeout(() => el.remove(), duration)
}
