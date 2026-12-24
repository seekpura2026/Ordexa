// 演示数据：open.mjs 开好网站之后调用它。现在什么都不放。
//
// 这里该有：每个角色一个账号；每种对象在每个状态各有几个，让人一打开就能看到真的内容。
// 照产品自己的办法建：调用 url 上的正式接口（先登录，再提交、审批……），不要直接往表里插。
// 只有产品自己也建不出来的第一个账号，才用 databaseUrl。
// 做登录的那张卡先把账号放进来，后面的卡做出新的对象和状态，就接着往里加。

/** @param {{ url: string, databaseUrl: string }} _site
 *  @returns {Promise<{ role: string, login: string, password: string }[]>} 打印给人看的账号 */
export async function loadDemoData(_site) {
  return []
}
