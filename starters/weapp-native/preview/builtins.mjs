// 微信内置组件在浏览器里的替身：长什么样、认哪些属性、报哪些事件。怎么动写在 behave.js。
// 只写用得到的。用到这里没有的组件、属性、事件，build.mjs 停下来报名字，不装作支持。
const slot = '<slot/>'
const plain = 'width:100%;height:100%;box-sizing:border-box;border:0;padding:0;background:none;font:inherit;color:inherit;text-align:inherit;outline:0'
const typing = { value: String, placeholder: String, placeholderStyle: String, placeholderClass: String, disabled: Boolean, focus: Boolean, maxlength: [Number, 140], cursorSpacing: Number, adjustPosition: Boolean, confirmType: String, holdKeyboard: Boolean, name: String }

export const builtins = {
  view: { wxml: slot, wxss: ':host{display:block}' },
  text: { wxml: slot, wxss: ':host{display:inline;white-space:pre-line}', props: { userSelect: Boolean, selectable: Boolean, decode: Boolean } },
  image: {
    wxml: '<img class="i" src="{{src}}" alt="{{ariaLabel}}" style="{{fit}}" bind:load="ok" bind:error="bad"/>',
    wxss: ':host{display:inline-block;overflow:hidden;width:320px;height:240px}.i{width:100%;height:100%;display:block}',
    props: { src: String, mode: [String, 'scaleToFill'], lazyLoad: Boolean, showMenuByLongpress: Boolean }, events: ['load', 'error'],
  },
  button: {
    role: 'button', wxml: slot, props: { type: String, size: String, plain: Boolean, disabled: Boolean, loading: Boolean, formType: String, openType: String }, events: ['getphonenumber', 'getrealtimephonenumber', 'chooseavatar', 'agreeprivacyauthorization', 'opensetting'],
    wxss: ':host{display:block;position:relative;box-sizing:border-box;margin-left:auto;margin-right:auto;padding-left:14px;padding-right:14px;font-size:18px;line-height:2.55555556;text-align:center;border-radius:5px;color:#000;background:#f8f8f8;overflow:hidden;cursor:pointer;-webkit-tap-highlight-color:transparent}',
  },
  input: {
    wxml: '<input class="i" value="{{value}}" type="{{password?\'password\':\'text\'}}" inputmode="{{type===\'number\'||type===\'idcard\'?\'numeric\':type===\'digit\'?\'decimal\':\'text\'}}" maxlength="{{maxlength}}" placeholder="{{placeholder}}" aria-label="{{ariaLabel}}" disabled="{{disabled}}"/>',
    wxss: `:host{display:block;height:1.4em;min-height:1.4em;overflow:hidden}.i{${plain}}`,
    props: { ...typing, type: [String, 'text'], password: Boolean }, events: ['input', 'focus', 'blur', 'confirm'],
  },
  textarea: {
    wxml: '<textarea class="i" value="{{value}}" maxlength="{{maxlength}}" placeholder="{{placeholder}}" aria-label="{{ariaLabel}}" disabled="{{disabled}}"></textarea>',
    wxss: `:host{display:block;width:300px;height:150px}.i{${plain};resize:none}`,
    props: { ...typing, autoHeight: Boolean, showConfirmBar: Boolean, fixed: Boolean, disableDefaultPadding: Boolean }, events: ['input', 'focus', 'blur'],
  },
  label: { wxml: slot, wxss: ':host{display:inline-block;cursor:pointer}', props: { for: String } },
  form: { wxml: slot, wxss: ':host{display:block}', events: ['submit', 'reset'] },
  switch: {
    wxml: '<input class="i" type="checkbox" role="switch" checked="{{checked}}" disabled="{{disabled}}" aria-label="{{ariaLabel}}" style="{{checked&&color?\'background:\'+color:\'\'}}"/>',
    wxss: ':host{display:inline-block;vertical-align:middle;cursor:pointer}.i{appearance:none;-webkit-appearance:none;display:block;position:relative;margin:0;width:52px;height:32px;border-radius:16px;background:#767676;cursor:pointer}.i:checked{background:#04be02}.i::after{content:"";position:absolute;left:2px;top:2px;width:28px;height:28px;border-radius:50%;background:#fff}.i:checked::after{left:22px}',
    props: { checked: Boolean, disabled: Boolean, type: [String, 'switch'], color: String, name: String }, events: ['change'],
  },
  picker: {
    wxml: slot, wxss: ':host{display:block;cursor:pointer}', events: ['change', 'cancel', 'columnchange'],
    props: { mode: [String, 'selector'], range: Array, rangeKey: String, value: null, start: String, end: String, fields: [String, 'day'], headerText: String, disabled: Boolean, name: String },
  },
  navigator: {
    role: 'link', wxml: slot, wxss: ':host{display:block;cursor:pointer}',
    props: { url: String, openType: [String, 'navigate'], delta: [Number, 1], target: [String, 'self'] }, events: ['success', 'fail', 'complete'],
  },
  'rich-text': { wxml: '<div class="i"></div>', wxss: ':host{display:block}', props: { nodes: null, space: String, userSelect: Boolean } },
  'scroll-view': {
    wxml: slot, wxss: ':host{display:block;overflow:hidden}', events: ['scroll', 'scrolltolower', 'scrolltoupper'],
    props: { scrollX: Boolean, scrollY: Boolean, scrollTop: Number, scrollLeft: Number, scrollIntoView: String, scrollWithAnimation: Boolean, upperThreshold: [Number, 50], lowerThreshold: [Number, 50], enableFlex: Boolean, enhanced: Boolean, showScrollbar: [Boolean, true], type: String },
  },
  swiper: {
    wxml: '<div class="s"><slot/></div><div class="d" aria-hidden="true"></div>', events: ['change', 'animationfinish'],
    wxss: ':host{display:block;position:relative;height:150px;overflow:hidden}.s{display:flex;width:100%;height:100%}.d{position:absolute;left:0;right:0;bottom:10px;display:flex;justify-content:center;gap:8px;pointer-events:none}',
    props: { indicatorDots: Boolean, indicatorColor: [String, 'rgba(0,0,0,.3)'], indicatorActiveColor: [String, '#000000'], autoplay: Boolean, current: Number, interval: [Number, 5000], duration: [Number, 500], circular: Boolean, vertical: Boolean, easingFunction: String },
  },
  canvas: { // 画的东西读屏读不到：要写 aria-label；纯装饰的写 aria-hidden="true"
    role: 'img', wxml: '<canvas class="i"></canvas>', wxss: ':host{display:block;width:300px;height:150px}.i{display:block;width:100%;height:100%}',
    props: { type: String, canvasId: String, disableScroll: Boolean }, events: ['error'],
  },
  'swiper-item': { wxml: slot, wxss: ':host{display:block;flex:0 0 100%;width:100%;height:100%;overflow:hidden}', props: { itemId: String } },
}

const ARIA = ['Role', 'Label', 'Hidden', 'Disabled', 'Checked', 'Selected', 'Expanded', 'Live', 'Modal', 'Valuenow', 'Valuemin', 'Valuemax', 'Valuetext', 'Labelledby', 'Describedby', 'Haspopup', 'Required', 'Level']
const COMMON = { hidden: Boolean, hoverClass: String, hoverStayTime: Number, hoverStartTime: Number, hoverStopPropagation: Boolean }
const BUBBLES = ['tap', 'longpress', 'longtap', 'touchstart', 'touchmove', 'touchend', 'touchcancel', 'transitionend', 'animationstart', 'animationiteration', 'animationend']

const one = (type) => (type === null ? 'null' : type.name)
const property = (name, type) => `${name}:${Array.isArray(type) ? `{type:${one(type[0])},value:${JSON.stringify(type[1])}}` : one(type)}`

/** 四个文件的内容，写进编译目录的 __builtin/<名字>/。 */
export function files(name) {
  const { wxml, wxss, props = {}, role = '' } = builtins[name]
  const aria = ARIA.map((a) => `aria${a}:{type:null,value:undefined}`)
  return {
    'index.json': '{"component":true}',
    'index.wxml': wxml,
    'index.wxss': wxss,
    'index.js': `const { build } = require('preview-behave')
Component(build(${JSON.stringify(name)}, ${JSON.stringify(role)}, ${JSON.stringify(ARIA)}, {${[...Object.entries({ ...COMMON, ...props }).map(([k, t]) => property(k, t)), ...aria].join(',')}}))
`,
  }
}

const camel = (text) => text.replace(/-([a-z])/g, (_, x) => x.toUpperCase())
const FREE = /^(id|class|style|slot|is|key|data-.+|mark:.+|wx:.+|generic:.+|worklet:.+|change:.+)$/

/** 自己的 wxml 里，哪些属性、事件是替身不认的。tag 是内置组件的名字，text 是标签里写的那一串。 */
export function unknown(tag, text) {
  const known = builtins[tag], out = []
  for (const [, name] of text.matchAll(/([\w:-]+)(?:\s*=\s*(?:"[^"]*"|'[^']*'))?/g)) {
    const event = /^(?:capture-)?(?:mut-)?(?:bind|catch):?(.+)$/.exec(name)?.[1]
    if (event) { if (!BUBBLES.includes(event) && !(known.events ?? []).includes(event)) out.push(`<${tag}> 的事件 ${event}`) }
    else if (!FREE.test(name) && !name.startsWith('aria-') && !(camel(name) in { ...COMMON, ...known.props })) out.push(`<${tag}> 的属性 ${name}`)
  }
  return out
}
