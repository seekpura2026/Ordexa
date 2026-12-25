// wx.createInnerAudioContext：真的用浏览器放。放不了（没有这个文件、格式不认）就走 onError，和微信一样。
// https://developers.weixin.qq.com/miniprogram/dev/api/media/audio/InnerAudioContext.html
import { stop } from './behave.js'

const EVENTS = { Canplay: 'canplay', Play: 'play', Pause: 'pause', Ended: 'ended', TimeUpdate: 'timeupdate', Error: 'error', Waiting: 'waiting', Seeking: 'seeking', Seeked: 'seeked' }
export function audio(note) {
  const el = new Audio(), kept = new Map(), stopped = new Set()
  let halted = false
  const me = {
    startTime: 0, obeyMuteSwitch: true,
    play() { note('audio.play', { src: me.src }); if (!el.currentTime && me.startTime) el.currentTime = me.startTime; el.play().catch((e) => { if (!el.error && e.name !== 'AbortError') el.dispatchEvent(new ErrorEvent('error', { message: e.message })) }) },
    pause: () => el.pause(),
    stop() { note('audio.stop', { src: me.src }); halted = !el.paused; el.pause(); el.currentTime = 0; for (const f of stopped) f() },
    seek(at) { el.currentTime = at },
    destroy() { el.pause(); el.removeAttribute('src') },
    onStop: (f) => stopped.add(f), offStop: (f) => stopped.delete(f),
  }
  for (const [name, event] of Object.entries(EVENTS)) {
    me[`on${name}`] = (f) => { const run = (e) => { if (event === 'pause' && halted) { halted = false; return } if (el.ended && event === 'pause') return; f(event === 'error' ? { errMsg: e.message || el.error?.message || '放不了', errCode: 10004 } : undefined) }; kept.set(f, run); el.addEventListener(event, run) }
    me[`off${name}`] = (f) => el.removeEventListener(event, kept.get(f))
  }
  for (const name of ['src', 'autoplay', 'loop', 'volume', 'playbackRate', 'duration', 'currentTime', 'paused']) Object.defineProperty(me, name, { get: () => (name === 'src' ? el.getAttribute('src') ?? '' : el[name]), set(v) { el[name] = v } })
  return new Proxy(me, { get: (t, key) => (key in t || typeof key !== 'string' ? t[key] : stop(` InnerAudioContext.${key}`)) })
}
