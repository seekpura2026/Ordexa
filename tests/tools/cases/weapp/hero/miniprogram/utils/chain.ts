// 一串回形针，挂在右上角的胶囊底下：领过几样就有几枚，还没批的是红的，末尾那枚挂着纸牌。手指一拨会晃。
type Dot = { x: number; y: number; oldX: number; oldY: number }
type Look = { width: number; height: number; left: number; top: number; count: number; waiting: number; still: boolean }
const INK = '#17130a', RED = '#c22a12', MOST = 1365

export class Chain {
  private pen: WechatMiniprogram.CanvasRenderingContext.CanvasRenderingContext2D
  private dots: Dot[] = []
  private clip: WechatMiniprogram.Path2D
  private step: number
  private frame = 0
  private canvas: WechatMiniprogram.Canvas
  private look: Look
  constructor(canvas: WechatMiniprogram.Canvas, look: Look) {
    this.canvas = canvas
    this.look = look
    const scale = Math.min(wx.getWindowInfo().pixelRatio, MOST / Math.max(look.width, look.height))
    canvas.width = Math.floor(look.width * scale)
    canvas.height = Math.floor(look.height * scale)
    this.pen = canvas.getContext('2d')
    this.pen.scale(scale, scale)
    this.step = Math.min(66, (look.height - look.top - 90) / Math.max(1, look.count))
    for (let n = 0; n <= look.count + 1; n++) this.dots.push({ x: look.left, y: look.top + n * this.step, oldX: look.left, oldY: look.top + n * this.step })
    this.clip = this.shape(this.step * 1.2, this.step * 0.23)
    if (look.still) this.draw()
    else this.start()
  }
  /** 一枚回形针：里圈、外圈，一笔弯成。 */
  private shape(tall: number, half: number) {
    const path = this.canvas.createPath2D(undefined as never), inner = half * 0.56, top = (inner + half) / 2
    path.moveTo(-inner, tall * 0.3)
    path.lineTo(-inner, tall * 0.76)
    path.arc(0, tall * 0.76, inner, Math.PI, 0, true)
    path.lineTo(inner, top)
    path.arc(inner - top, top, top, 0, Math.PI, true)
    path.lineTo(-half, tall - half)
    path.arc(0, tall - half, half, Math.PI, 0, true)
    path.lineTo(half, tall * 0.24)
    return path
  }
  start() { if (!this.look.still && !this.frame) this.frame = this.canvas.requestAnimationFrame(this.tick) }
  stop() { this.canvas.cancelAnimationFrame(this.frame); this.frame = 0 }
  /** 手指碰到哪里就推哪一枚。碰到了返回 true。 */
  push(x: number, y: number, by: number) {
    const near = this.dots.slice(1).filter((dot) => Math.hypot(dot.x - x, dot.y - y) < 44)
    for (const dot of near) dot.x += Math.max(-14, Math.min(14, by))
    return near.length > 0
  }
  private tick = (time = 0) => {
    this.dots.forEach((dot, n) => {
      if (!n) return
      const { x, y } = dot
      dot.x += (x - dot.oldX) * 0.985 + Math.sin(time / 900 + n * 0.5) * 0.012 * n
      dot.y += (y - dot.oldY) * 0.985 + 0.5
      dot.oldX = x
      dot.oldY = y
    })
    for (let again = 0; again < 12; again++) this.dots.forEach((dot, n) => {
      const up = this.dots[n - 1]
      if (!up) return
      const dx = dot.x - up.x, dy = dot.y - up.y, far = Math.hypot(dx, dy) || 1, pull = (far - this.step) / far / (n === 1 ? 1 : 2)
      dot.x -= dx * pull
      dot.y -= dy * pull
      if (n > 1) { up.x += dx * pull; up.y += dy * pull }
    })
    this.draw()
    this.frame = this.canvas.requestAnimationFrame(this.tick)
  }
  private draw() {
    const { pen, look, dots, step } = this
    pen.clearRect(0, 0, look.width, look.height)
    pen.lineCap = 'round'
    pen.lineWidth = Math.max(3, step * 0.075)
    const at = (n: number, draw: () => void) => {
      const dot = dots[n]!, next = dots[n + 1]!
      pen.save()
      pen.translate(dot.x, dot.y)
      pen.rotate(Math.atan2(next.y - dot.y, next.x - dot.x) - Math.PI / 2 + (n % 2 ? 0.09 : -0.09))
      draw()
      pen.restore()
    }
    for (let n = 0; n < look.count; n++) at(n, () => { pen.strokeStyle = n >= look.count - look.waiting ? RED : INK; pen.stroke(this.clip) })
    if (look.waiting) at(look.count, () => {
      pen.fillStyle = '#ffffff'
      pen.fillRect(-27, 4, 54, 34)
      pen.fillStyle = RED
      pen.font = '22px Huangyou, sans-serif'
      pen.textAlign = 'center'
      pen.textBaseline = 'middle'
      pen.fillText('待批', 0, 22)
    })
  }
}
