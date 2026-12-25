# 起步模板

网页的两套都真跑过：从空目录走完全部施工步骤，包括部署演练（见 `tests/walk/`）。小程序那套从空目录走过一张卡，也配着两套后端跑过主旅程（见 `tests/tools/test_weapp.py`），微信里没有看过。桌面那套装、测、打包都有测试（见 `tests/tools/test_electron.py`），部署演练单独跑过。这两套都还没有从头走到尾。

| 目录 | 什么时候用 |
|---|---|
| `node-next/` | 页面和接口都写在 Next.js 里 |
| `node-fastify-next/` | 接口用 Fastify，页面用 Next.js；一个进程、一个端口，Fastify 在前面 |
| `electron/` | 装在电脑上的程序，苹果电脑和 Windows，数据存在本机 |
| `weapp-native/` | 微信小程序，原生写法加 TDesign。单独用，或者放进上面两套的 `weapp/`，拿它们当后端 |

**桌面这一套不一样的地方。** 它带着一个能跑的小例子“办公用品申领”，第一块业务做好以后换掉；没有 Docker，没有端口，没有登录。窗口和主进程之间的调用登记在 `src/calls.js`，对应 `package/design/api.json` 里的 `/ipc/<名字>`，`x-roles` 写 `{"公开": "本机一个人用"}`。改表在 `src/store.js` 往后加一步。没有证书也能做完，签名、怎么改名、怎么加命令看它自己的 `README.md`。`install` 会另外下载 Electron，约 128 MB，下过的不再下。

怎么用：

1. `commands.json`、`deploy.json` 在出包第 6 步抄进 `package/`，按项目改。
2. `commands.json` 里已经写着 `starter`，`pack` 照它把其余文件放进 `package/starter/`。S-0 搭骨架时抄到项目根目录（连同点开头的），运行 `pnpm install`。
3. 骨架里没有写健康检查和首页内容，它们是第一张卡，要先有失败的测试。`Dockerfile` 和冒烟脚本会访问 `/api/health`。没建表时它可以回 503：`deploy.json` 里 `up` 和 `wipe` 只起数据库，应用等 `migrate`、`restore` 做完才起来。所以 `wipe` 之后 `read` 读不出来是对的。没有数据库的项目，`migrate` 写进 `not_needed`，应用就要在 `up` 里起：去掉末尾的 `db`。
4. `deploy/mark.sh` 和 `deploy/read.sh` 要自己写：一个从正式接口写进一个对象，一个读出来打印。`read` 只打印各版本都有、不会自己变的字段。
5. `open`（`node scripts/open.mjs`）给人打开系统自己用：建一个自己的库，放演示数据，正式构建、正式启动，打印网址和每个角色的账号；Ctrl-C 停，库一起删。还打印库的地址，只在本机用，想看存成什么样就连它。演示数据在 `scripts/demo/`，骨架里还没有：做登录的那张卡放每个角色一个账号（只看本部门的角色放两个人、两个部门），后面的块各加一个文件。
6. 页面用的类型：`pnpm types` 照 `package/design/api.json` 写出 `lib/api-types.ts`，提交它，不手改；`api.json` 改了就再跑一次。页面里 `import type { operations } from '@/lib/api-types'`。这个生成工具要旧的 TypeScript，所以用时另外下载，不装进项目，第一次跑要联网。

**小程序**（`weapp-native/`）有自己的 `README.md`：三层各说明什么、怎么接后端、上线清单、依赖和许可。先记住两句：浏览器里看过不等于微信里看过，截图不叫“小程序截图”；没有 AppID 和上传密钥时，预览、上传、真机都写“没做”。画布、自己的字、满屏头部、扫码付款怎么测、只有小程序时怎么演练部署，也都在那里。下面几节讲的是网页的两套。

## 加一块业务

几块业务都要登记的东西，一块一个文件，自动收齐。加一块“申领”（`requests`）只新建这些，现成的文件一个都不改：

| 登记什么 | `node-next` 新建 | `node-fastify-next` 新建 | 谁来收 |
|---|---|---|---|
| 菜单 | `lib/menu/requests.ts` | 一样 | `lib/menu.ts` |
| 文案（几处都要用的话） | `lib/texts/requests.ts` | 一样 | `lib/texts.ts` |
| 权限表 | `lib/permissions/requests.ts` | `server/permissions/requests.ts` | 同名的 `permissions.ts` |
| 后台任务 | `lib/jobs/requests.ts` | `server/jobs/requests.ts` | 同名的 `jobs.ts` |
| 接口 | `app/api/requests/route.ts`，Next.js 自己收 | `server/routes/requests.ts` | `server/routes.ts` |
| 页面 | `app/requests/page.tsx` | 一样 | Next.js 自己收 |
| 演示数据 | `scripts/demo/requests.mjs` | 一样 | `scripts/demo-data.mjs` |

除了接口、页面和演示数据，都是 `export default { 名字: … }`：

```ts
// lib/menu/requests.ts
import type { Menu } from '../menu'
export default { '/requests': { title: '我的申请', order: 10, roles: ['员工', '主管'] } } satisfies Menu

// lib/texts/requests.ts            页面里：text('requests.out_of_stock', { left: 3 })
import type { Texts } from '../texts'
export default { 'requests.out_of_stock': '只剩 {left} 包' } satisfies Texts

// lib/permissions/requests.ts      接口的第一句：const no = refuse('createRequest', user?.role)
import type { Permissions } from '../permissions'
export default { listRequests: ['员工', '主管'], createRequest: ['员工'] } satisfies Permissions

// lib/jobs/requests.ts             每 60 秒一次；开几个实例也只有一个在做
import type { Jobs } from '../jobs'
export default { 'requests.remind': { every: 60, run: remindManagers } } satisfies Jobs
```

`server/` 里的由 Node 直接跑，引别的文件要写全后缀（`'../permissions.ts'`），接口是 `export default async (app) => { app.get(…) }`。Fastify 的权限放在 `onRequest`，不放 `preHandler`：它在 `preHandler` 之前就查参数了。演示数据怎么写，看 `scripts/demo-data.mjs` 开头。

**为什么不许往总文件里加。** 几块业务同时做，各在各的分支上。都往一个菜单文件里加一行，每次合并都冲突，几路只能排队；一块一个文件，合起来什么都不用解。算规则的函数本来就一块一个文件，不用登记。

- 后台任务一个实例同时最多做 3 件，多的排队，不会把网站的数据库连接占光。`run` 里同时用的连接不超过 2 个，做很久的拆成一次一小批。`run` 要能重复做：锁断了的那一次，别的实例可能也在做同一件。
- 两块登记了同一个名字，构建或启动时就停，说清是哪两个文件。名字用块名开头就不会重。
- `lib/` 里的由 `import.meta.glob` 收（Turbopack 和 Vitest 都认，不要换成 webpack 构建），`server/` 和 `scripts/` 里的照目录读。页面里别引 `server/`。
- 菜单、文案会进浏览器，里面不写密钥，也不写不该让人看见的事。

## 外面服务的替身

短信、支付这类公司外面的服务，测试和试用都连本机的假服务。一个服务一个文件 `scripts/fakes/<名字>.mjs`，只写它怎么回话：

```js
// scripts/fakes/sms.mjs
export const name = '短信'
export const env = 'SMS_URL' // 网站从这个环境变量读短信服务的地址
export const also = { SMS_KEY: 'test' } // 网站还要的变量，例如密钥；不要就不写
export default ({ body }) => (body.phone.endsWith('0000') ? { status: 403, body: { error: 'blocked' } } : { body: { ok: true } })
```

- 谁启动它：页面测试和 `open` 起网站之前自动起，把地址和 `also` 里的都写进环境变量，网站停它也停；接口测试也一样。不用自己开，也没有端口要配。没有 `scripts/fakes/` 就什么都不多。
- 它收到了什么：测试里 `import { received } from '../../scripts/fakes.mjs'`，`(await received('sms')).at(-1)?.body.code` 就是刚发的验证码；刚点完可能还没到，用 `expect.poll` 等。试用的人打开 `open` 打印的“收到的都在这里看”。
- 一个网站、一个测试进程各有自己的一份，几路同时跑不会串；同一个进程里前后几条测试共用，所以各用各的手机号。
- 要演超时、要回头通知网站（支付成功）、演示数据里要读验证码，看 `scripts/fakes.mjs` 和 `scripts/demo-data.mjs` 开头。
- 部署演练也自动带上它们（`deploy.json` 走 `deploy/rehearse.sh`）。要做的只有一处：在 `deploy/compose.yml` 的 `app` 里写上地址和密钥的变量，例如 `SMS_URL: ${SMS_URL:?}`、`SMS_KEY: ${SMS_KEY:?}`：演练时填的是假服务的，正式部署时由部署的人给真的，没给就起不来。冒烟、`mark`、`read` 的第二个参数是这次演练的名字，验证码这样读：`docker exec "$2-fakes-1" node rehearse-fakes.mjs received sms`，打印的和 `received('sms')` 一样。
- 正式镜像、`deploy/compose.sh` 和 `deploy/compose.yml` 里都没有假服务，正式部署只用这两份。假服务的文件只用 Node 自带的东西，演练的容器里没有装依赖。

## 测试助手

- `tests/support/login.ts`：每个角色怎么登录，只写在这一处，做登录的那张卡来写。没写之前，下面两个都会报错说到这个文件。
- `tests/support/api.ts`：`await api.as('主管').post('/api/requests/7/approve', { note: '急用' })`，不登录写 `as(null)`。`node-next` 直接调 `route.ts`，所以登录从传进来的 `request` 上读，不用 `cookies()`。
- `tests/support/roles.ts`：`await tryEveryRole(['listRequests', 'createRequest'])`，照 `package/design/api.json` 的 `x-roles` 拿每个角色和没登录的各调一次。没登录要 401，不该进要 403，该进的不能是这两个，也不能是 5xx。
- `tests/support/schema.ts`：`await expectMigrationsMatchContract()`，拿 `package/design/data.sql` 直接建的库和跑迁移出来的比。约束和索引比内容，不比名字；枚举和触发器也比。还没写迁移时，它因为断言失败。
- `tests/support/speed.ts`：量快慢，放 `tests/speed/`，这一层在 `commands.json` 里写着 `"when": "stage"`。

```ts
test('B-404 20 万张申请，10 位主管同时打开列表，95% 在 60 毫秒以内', async (context) => {
  const headers = await loginAs('主管') // 登录先做好，不算在里面
  await expectFast(context, {
    name: '申请列表', table: 'request', rows: 200_000, people: 10, within: 60,
    fill: (missing) => pool().query(`insert into request (staff_id, item, quantity, created_at)
      select 1, 'A4 纸', 1 + n % 9, now() - n * interval '1 minute' from generate_series(1, $1::int) n`, [missing]),
    act: async () => {
      const reply = await call('GET', '/api/requests', { headers })
      expect(reply.body.items).toHaveLength(20)
    },
  })
})
```

它先补够条数、热身，再量 100 次以上；一轮不过再量，最多三轮，取最好的一轮。说的话是“申请列表：200,000 条，10 人同时，95% 在 10 毫秒以内，要求 60”，数字也在 Vitest 报告的 `meta.speed` 里。量的是接口和数据库，不含网络和浏览器画页面。

这种测试看不到 `red`，用 `proof`：补丁把它弄慢，看它不过。上面这条去掉索引就从 10 毫秒变成 134 毫秒：

```diff
--- a/migrations/001-tables.sql
+++ b/migrations/001-tables.sql
@@ -14,4 +14,3 @@
   created_at timestamptz not null default now()
 );
-create index request_newest on request (created_at desc, id desc);
 create table supplier (
```

要求宽、条数少的，去掉索引也不一定慢得过线；那就换成一条一条查，或者先想想条数写得对不对。

## 装组件库

shadcn/ui 和 Ant Design 都从两套模板的副本真装过，正式构建、正式启动，在 Chromium 里查过 CSP、axe 和页面规则；Safari、Firefox 没有试。用哪种由项目定，模板里都没放。代码块照抄就能用：上面写着文件名，测试也是直接拿这里的跑（`tests/tools/test_uilibs.py`，试过的页面在 `tests/tools/cases/uilibs/`）。

先做两样，两种都要：

- 把 `package/design/tokens.css` 抄成 `app/tokens.css`，每个变量都填上值。颜色只写在这里。想让焦点圈跟着主色走，就写 `--color-focus: var(--color-primary);`。
- 随机数不用自己造：`proxy.ts` 每次请求写进请求头 `x-nonce`，`layout.tsx` 读出来传给组件库。不要往 `proxy.ts` 里加 `unsafe-inline`。

### Ant Design

1. 装。`@ant-design/cssinjs` 要和 `antd` 里带的同一个版本（`pnpm why @ant-design/cssinjs` 只能有一个），不是最新的；两份的话首屏没有样式。

```sh
pnpm add antd@6.7.4 @ant-design/cssinjs@2.1.2 dayjs@1.11.23
```

2. 新建两个文件。Ant Design 要拿真的颜色去算深浅，写 `var(--color-primary)` 它算不了，所以在服务器上从 `tokens.css` 读出数值传给它。

`app/tokens.ts`

```ts
import { readFileSync } from 'node:fs'
import path from 'node:path'

/** app/tokens.css 第一个 :root 里每个变量的值；写成 var(--别的) 的，换成那一个的值。 */
const own = readFileSync(path.join(process.cwd(), 'app/tokens.css'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '').match(/:root\s*\{([^}]*)\}/)?.[1] ?? ''
const all = new Map([...own.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)].map(([, name, value]) => [name!, value!.trim()]))

function read(name: string): string {
  const value = all.get(name)
  if (!value) throw new Error(`app/tokens.css 里没有 ${name}`)
  const other = /^var\((--[\w-]+)\)$/.exec(value)?.[1]
  return other ? read(other) : value
}
/** 浅一点的字：默认的太浅，过不了对比度。 */
const soft = `color-mix(in oklab, ${read('--color-text')} 72%, ${read('--color-surface')})`
/** 长度换成像素数：16px、1rem 都行。 */
const px = (name: string) => parseFloat(read(name)) * (read(name).endsWith('rem') ? 16 : 1)

export const theme = {
  cssVar: { key: 'app' }, // globals.css 里靠这个名字改手机上的大小
  token: {
    colorPrimary: read('--color-primary'),
    colorLink: read('--color-primary'),
    colorPrimaryBorder: read('--color-focus'), // 按钮的焦点圈用的是这一个
    colorTextLightSolid: read('--color-on-primary'),
    colorError: read('--color-danger'),
    colorTextBase: read('--color-text'),
    colorTextPlaceholder: soft,
    colorTextDescription: soft,
    colorBgBase: read('--color-surface'),
    colorBorder: read('--color-border'),
    borderRadius: px('--radius'),
    fontSize: px('--text-md'),
    fontFamily: read('--font-body'),
  },
  components: { DatePicker: { colorTextDisabled: soft } }, // 日历里上个月、下个月的那几天
}
```

`app/providers.tsx`

```tsx
'use client'

import { createCache, extractStyle, StyleProvider } from '@ant-design/cssinjs'
import { App, ConfigProvider } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import dayjs from 'dayjs'
import 'dayjs/locale/zh-cn'
import { useServerInsertedHTML } from 'next/navigation'
import { useState, type ReactNode } from 'react'
import type { theme as Theme } from './tokens'

dayjs.locale('zh-cn') // 写死中文，不看浏览器是什么语言
const picker = zhCN.DatePicker!
// 日历上“2026年”“12月”两个按钮，库给的名字是“选择年份”“选择月份”，和看到的字对不上；去掉就念看到的字
const chinese = { ...zhCN, DatePicker: { ...picker, lang: { ...picker.lang, yearSelect: '', monthSelect: '' } } }

/** 库里有两处写 <style> 忘了带随机数：表格量滚动条、弹窗锁住后面的滚动。凡是脚本自己建的 <style>，都替它带上；混进网页内容里的照样拦。 */
function lend(nonce: string) {
  const create = document.createElement
  document.createElement = function (this: Document, ...args: Parameters<typeof create>) {
    const element = create.apply(this, args)
    if (element instanceof HTMLStyleElement) element.nonce = nonce
    return element
  } as typeof create
}

export function Providers({ nonce: now, theme, children }: { nonce: string; theme: typeof Theme; children: ReactNode }) {
  const [nonce] = useState(() => { if (typeof document !== 'undefined') lend(now); return now }) // 只用打开网页那一次的：router.refresh() 会带来新的，可浏览器只认第一个
  const [cache] = useState(() => createCache())
  // 服务器画好的样式跟着页面一起发，不会先露出没样式的样子
  useServerInsertedHTML(() => {
    const css = extractStyle(cache, { plain: true, once: true })
    return css.includes('.data-ant-cssinjs-cache-path{content:"";}') ? null
      : <style nonce={nonce} data-rc-order="prepend" data-rc-priority="-1000" dangerouslySetInnerHTML={{ __html: css }} />
  })
  return (
    <StyleProvider cache={cache}>
      <ConfigProvider
        csp={{ nonce }}
        locale={chinese}
        button={{ autoInsertSpace: false }} // 不然两个字的按钮会变成“提 交”，按名字找不到
        theme={theme}
        getPopupContainer={(trigger) => trigger?.closest<HTMLElement>('.ant-modal-container, .ant-drawer-body, main') ?? document.body} // 默认挂在 body 下面，axe 会报 region
      >
        <App>{children}</App>
      </ConfigProvider>
    </StyleProvider>
  )
}
```

3. 换掉 `app/layout.tsx`：

`app/layout.tsx`

```tsx
import type { Metadata } from 'next'
import { headers } from 'next/headers'
import type { ReactNode } from 'react'
import './tokens.css'
import './globals.css'
import { Providers } from './providers'
import { theme } from './tokens'

export const metadata: Metadata = { title: '应用' }

export default async function RootLayout({ children }: { children: ReactNode }) {
  const nonce = (await headers()).get('x-nonce')! // 读了请求头，每次请求都现出页面
  return (
    <html lang="zh-CN">
      <body><Providers nonce={nonce} theme={theme}>{children}</Providers></body>
    </html>
  )
}
```

4. 手机上按钮和输入框要够大（默认 32 高，页面规则要 40 以上，最好 44）。加在 `app/globals.css` 末尾：

```css
@media (max-width: 47.99rem) { /* .app 是 tokens.ts 里 cssVar 的 key，写三遍才盖得过库自己的 */
  .app.app.app {
    --ant-control-height: 44px;
    --ant-pagination-item-size: 44px;
    --ant-select-option-height: 44px;
    --ant-input-padding-block: 9px;
    --ant-date-picker-padding-block: 9px;
  }
  .app.app.app .ant-picker-header button, .ant-picker-now { min-width: 44px; min-height: 44px; }
}
```

**颜色怎么接的：** `tokens.ts` 在服务器上读 `app/tokens.css`，把真数值交给 Ant Design 去算；改 `tokens.css` 以后要重新构建。页面里自己写样式，照旧用 `var(--color-primary)`。颜色写 `#1f6f43`、`rgb()`、`hsl()`，不写 `oklch()`：它不报错，直接当成黑色。

**会踩的坑：**

- 不要用官方的 `@ant-design/nextjs-registry`（1.3.0）：它写的 `<style>` 不带随机数，会被拦，首屏先露出没样式的样子。上面的 `Providers` 就是它加上随机数。
- 提示和确认框用 `App.useApp()` 拿到的 `message`、`modal`。直接写 `message.success()` 拿不到这里的颜色和中文。
- 日期自己给 `format="YYYY年M月D日"`，表格里也用 `dayjs(…).format(…)`，不用 `toLocaleDateString()`：它看浏览器是什么语言。
- 表格要横着滚（`scroll={{ x: 'max-content' }}`）时，里面要有键盘到得了的东西，比如把单号做成链接，不然 axe 报 `scrollable-region-focusable`。
- 表格没有数据时，`locale.emptyText` 写 `<Empty description="…" />`；只写一句话，颜色太浅过不了 axe。
- `allowClear` 的小叉只有 14×14，手机上点不到。下拉里放一项“全部”代替。

### shadcn/ui

1. 装。`shadcn` 只在构建时用。不要跑 `shadcn init`：它会往 `layout.tsx` 里加谷歌字体（构建时要连谷歌），再写一套自己的颜色。

```sh
pnpm add class-variance-authority@0.7.1 lucide-react@1.96.0
pnpm add -D tailwindcss@4.3.5 @tailwindcss/postcss@4.3.5 shadcn@4.24.1 tw-animate-css@1.5.0
```

2. 新建两个文件，换掉两个：

`postcss.config.mjs`

```js
export default { plugins: { '@tailwindcss/postcss': {} } }
```

`components.json`

```json
{
  "$schema": "https://ui.shadcn.com/schema.json",
  "style": "base-nova",
  "rsc": true,
  "tsx": true,
  "tailwind": { "config": "", "css": "app/globals.css", "baseColor": "neutral", "cssVariables": true, "prefix": "" },
  "iconLibrary": "lucide",
  "aliases": { "components": "@/components", "utils": "@/lib/utils", "ui": "@/components/ui", "lib": "@/lib", "hooks": "@/hooks" }
}
```

`app/globals.css`

```css
@import "tailwindcss";
@import "tw-animate-css";
@import "shadcn/tailwind.css";

/* 左边是 shadcn 的名字，右边从 tokens.css 来。这里不写颜色。 */
:root {
  --background: var(--color-surface);
  --foreground: var(--color-text);
  --card: var(--color-surface);
  --card-foreground: var(--color-text);
  --popover: var(--color-surface);
  --popover-foreground: var(--color-text);
  --primary: var(--color-primary);
  --primary-foreground: var(--color-on-primary);
  --secondary: color-mix(in oklab, var(--color-text) 6%, var(--color-surface));
  --secondary-foreground: var(--color-text);
  --muted: color-mix(in oklab, var(--color-text) 6%, var(--color-surface));
  --muted-foreground: color-mix(in oklab, var(--color-text) 72%, var(--color-surface));
  --accent: color-mix(in oklab, var(--color-primary) 12%, var(--color-surface));
  --accent-foreground: var(--color-text);
  --destructive: var(--color-danger);
  --border: var(--color-border);
  --input: var(--color-border);
  --ring: var(--color-focus);
}
/* 和 tokens.css 同名的（primary、border、radius、text-sm……）以 tokens.css 为准 */
@theme inline {
  --font-sans: var(--font-body);
  --font-heading: var(--font-body);
  --color-background: var(--background);
  --color-foreground: var(--foreground);
  --color-card: var(--card);
  --color-card-foreground: var(--card-foreground);
  --color-popover: var(--popover);
  --color-popover-foreground: var(--popover-foreground);
  --color-primary: var(--primary);
  --color-primary-foreground: var(--primary-foreground);
  --color-secondary: var(--secondary);
  --color-secondary-foreground: var(--secondary-foreground);
  --color-muted: var(--muted);
  --color-muted-foreground: var(--muted-foreground);
  --color-accent: var(--accent);
  --color-accent-foreground: var(--accent-foreground);
  --color-destructive: var(--destructive);
  --color-border: var(--border);
  --color-input: var(--input);
  --color-ring: var(--ring);
  --radius-sm: calc(var(--radius) * 0.6);
  --radius-md: calc(var(--radius) * 0.8);
  --radius-lg: var(--radius);
  --radius-xl: calc(var(--radius) * 1.4);
}

@layer base {
  * { @apply border-border outline-ring/50; }
  body { @apply bg-background text-foreground font-sans; }
  main { padding: 2rem 1rem; }
}
```

`app/layout.tsx`

```tsx
import type { Metadata } from 'next'
import { headers } from 'next/headers'
import type { ReactNode } from 'react'
import './tokens.css'
import './globals.css'
import { Providers } from './providers'

export const metadata: Metadata = { title: '应用' }

export default async function RootLayout({ children }: { children: ReactNode }) {
  const nonce = (await headers()).get('x-nonce')! // 读了请求头，每次请求都现出页面
  return (
    <html lang="zh-CN">
      <body><Providers nonce={nonce}>{children}</Providers></body>
    </html>
  )
}
```

`app/providers.tsx`

```tsx
'use client'

import { CSPProvider } from '@base-ui/react/csp-provider'
import { useState, type ReactNode } from 'react'
import { Toaster } from '@/components/ui/toast'

export function Providers({ nonce: now, children }: { nonce: string; children: ReactNode }) {
  const [nonce] = useState(now) // 只用打开网页那一次的：router.refresh() 会带来新的，可浏览器只认第一个
  return <CSPProvider nonce={nonce}><Toaster>{children}</Toaster></CSPProvider>
}
```

3. 要用哪个组件就加哪个，文件会放进 `components/ui/`，归项目自己改：

```sh
pnpm exec shadcn add --yes button calendar dialog field input popover select table toast
perl -pi -e 's/>Close</>关闭</; s/^(\s+)Close$/$1关闭/; s/"Close toast"/"关闭"/' components/ui/dialog.tsx components/ui/toast.tsx
```

4. 手机上按钮和输入框要够大（默认 32 高，页面规则要 40 以上，最好 44）。加在 `app/globals.css` 末尾，不用去改 `components/ui/`：

```css
@media (max-width: 47.99rem) {
  .group\/button, [data-slot=input], [data-slot=select-trigger], [data-slot=select-item] { min-width: 2.75rem; min-height: 2.75rem; }
  [data-slot=calendar] { --cell-size: 2.75rem; }
}
```

**颜色怎么接的：** `globals.css` 里左边是 shadcn 的名字，右边指到 `tokens.css` 的变量，浏览器自己算，两边都不写数值。`--color-primary` 这个名字 Tailwind 也有一个，指回 `--primary`；`tokens.css` 不在任何 `@layer` 里，所以以它为准。不要把 `tokens.css` 放进 `@layer`，也不要少写 `--color-primary`、`--color-border`，不然两个互相指，颜色全没了。

**会踩的坑：**

- 提示用 `toast`（`toast.add({ type: 'success', title: '已提交' })`），不要用 `sonner`：它一加载就写一段没有随机数的 `<style>`，会被拦。
- 下拉写 `<SelectContent alignItemWithTrigger={false} role="dialog" aria-label="状态的选项">`。不写第一个，窗口一变宽窄它就自己关上，三种宽度查的是关着的样子；不写后两个，axe 会报 `region` 和 `aria-hidden-focus`。
- 日期弹层写 `<PopoverContent aria-label="选日期">`，不然弹窗没有名字。
- 日历写 `locale={zhCN}`，从 `react-day-picker/locale` 引；不写就是英文。按钮上的日期自己拼成“2026年12月25日”，不用 `toLocaleDateString()`。
- 组件文件里还有英文，读屏会念出来，第 3 步那句 `perl` 换掉了弹窗和提示的。再加别的组件，搜一遍 `sr-only` 和 `aria-label`（`pagination` 里就有好几处）。
- `shadcn add` 拿的是网上当天的组件，版本号管不住它。加完就提交，以后以仓库里的为准。

### 版本和许可

真装过的（2026-12-25）：

| | 版本 | 许可 |
|---|---|---|
| Ant Design | antd 6.7.4、@ant-design/cssinjs 2.1.2、dayjs 1.11.23 | MIT |
| shadcn/ui 自己写的 | tailwindcss 和 @tailwindcss/postcss 4.3.5、shadcn 4.24.1、tw-animate-css 1.5.0 | MIT |
| | lucide-react 1.96.0 | ISC |
| | class-variance-authority 0.7.1 | Apache-2.0 |
| `shadcn add` 带进来的 | @base-ui/react 1.10.0、cn 0.5.2、react-day-picker 10.0.3、date-fns 4.4.0 | MIT |

都可以商用，发布时留着它们的许可文字。换版本以后重跑 `test_uilibs.py`。

## 要留住的几处

改了工具就读不对：

- 测试几路同时跑，靠的是一个测试进程有一套自己的东西：
  - 浏览器测试：`E2E_PORTS` 有几个端口就几路。`scripts/e2e-server.mjs` 构建一次，每个端口开一个网站，各有各的库；测试进程里的 `E2E_PORT`、`ORDEXA_RUN`（`<这次运行>_w0`、`_w1`……）说的就是它自己那个网站，网站里看到的 `ORDEXA_RUN` 也一样。只给 `E2E_PORT` 就是一路。
  - 接口测试：`tests/support/api-database.ts` 建好一个样板库，`worker-database.ts` 让每个测试进程照它复制一份，换掉 `DATABASE_URL` 和 `ORDEXA_RUN`。几路看 `ORDEXA_WORKERS`，没设就 4。
  - 项目要加整个网站共用的东西（假时钟、假邮箱、上传目录、临时文件），就按 `ORDEXA_RUN` 起名分开放。几个网站共用一份 `.next`：用到 Next 自己的缓存（`unstable_cache`、`fetch` 的缓存、定时重新生成的页面）时，靠 `next.config.ts` 里的 `experimental: { isrFlushToDisk: false }` 分开，已经写好，不要去掉，不然会从磁盘读到别的网站的内容。不要因为“网站只有一个时钟”把 `workers`、`maxWorkers` 改成 1，也不要关掉 `fullyParallel`。
  - 同一个测试进程里前后几条测试共用一个库，谁先谁后不一定：每条测试自己准备要用的数据，不要指望前一条留下的。
- `playwright.config.ts`：端口用 `E2E_PORTS`、`E2E_PORT`；`reuseExistingServer: false`，端口上有旧网站时报错而不是拿来测；不开重试。
- `tests/support/page.ts`：页面测试的 `test`、`expect` 从它这里来。走到一个状态、断言看到了它，就在原地调用 `checkState(page, testInfo, '库存不足', { role: '员工', fails: ['409 /api/requests'] })`，状态名和 `acceptance.json` 的 `states` 一字不差，`fails` 写这个状态本来就该失败的请求。它扫 axe，在 `package/surfaces.json` 写的几种宽度（没写就是 390、768、1280）各照 `package/tool/page_rules.js` 查一遍、截一张图，附上 `axe`、`page`、`rules` 和每种宽度一张 `shot-*`；少一份、名字对不上、有要改的，工具都不认。截图由工具挪到 `construction/shots/`，不进 git。它不关 CSP，登录后的页面直接用测试里的 `page`。
  - 它只看，不替页面动手：除了换窗口宽窄、把整页从头滚到底一次，什么都不改。滚到才浮现、之后留着的，查得到；滚走又收起来的，没查。弹窗、菜单开着时后面的页面不滚。
  - 里面自己滚的框（`main` 自己滚的后台、长弹窗、横着滚的一排）它不滚：滚在外面的字只查写得对不对（`undefined`、内部编号、没格式化的时间、禁用词、日期和金额的写法），图里只有露出来的那一段。
  - 原来的宽度看得见、换了宽度就没了的（跟着鼠标的提示、没写 `role` 的下拉），里面露着 `undefined` 这类字照样拦，另写一条提醒说这块没查。
  - 导航、页头、侧栏里的 `role=menu`（antd 的 `Menu`）当成一直在那儿的导航，不算弹层：窄屏收起来不拦，正文照样滚。
  - 没查到的都写成 `unseen` 提醒，说是哪一块。要查，就在测试里滚到那里、断言看到它，再调一次。
  - 换了宽度，开着的弹层自己关了，报 `closed`：查的已经是关着的页面。先让它不关；组件库自己这样、改不了的，传 `reopen: () => page.getByRole('combobox', { name: '状态' }).click()`，关了就再打开；查完、窗口还原以后又关了，也再打开一次。
  - 页面自己回 404、403，本来就该这样的，写进 `fails`；“服务出错”那个状态本来就回 500 的，也这样写，会记一条提醒，请评审看截图是不是设计里的出错页。
- `tests/support/axe.ts`：`checkState` 用的那一份 axe 助手，测试里不用单独调用。
- `scripts/site.mjs`：浏览器测试的网站和 `open` 共用这一份，构建、启动、停止、删库都在里面。任何一个网站自己停了，就全部停，这次测试不算过。
- `scripts/test-db.mjs`：每次跑测试用 `ORDEXA_RUN` 起名建库，跑完删，中途被停掉也删。设了 `DATABASE_URL` 就用那台数据库，不起 Docker。
- `compose.dev.yml`：端口由 Docker 挑；要限定范围就设 `DEV_DB_PORTS=4230-4239`。

版本：Node 22.18 以上、pnpm 12、Next.js 16、Vitest 5、Playwright 1.66、PostgreSQL 18。
