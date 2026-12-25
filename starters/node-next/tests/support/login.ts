// 测试里怎么登录，只写在这一处：api.as('主管')、tryEveryRole、页面测试都用它。做登录的那张卡来写。

/** 用这个人登录，返回以后每个请求要带的头，例如 { cookie: 'session=…' }。每次调用都真的登录一次。
 *  who 至少要认 package/design/api.json 的 x-roles 里的每个角色名；还可以认别的人，例如 '别的部门的主管'。
 *  页面测试的进程里没有 DATABASE_URL，那里走网站自己的登录接口。 */
export async function loginAs(who: string): Promise<Record<string, string>> {
  throw new Error(`tests/support/login.ts 还没写：不知道怎么用“${who}”登录`)
}
