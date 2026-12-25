/**
 * 三个环境的接口地址。体验版、正式版的域名要在公众平台“开发管理 → 服务器域名”里登记过：只认 https，要备案，不能是 IP 或 localhost。
 * https://developers.weixin.qq.com/miniprogram/dev/framework/ability/network.html
 * 这个文件不引别的文件：preview/build.mjs 和 scripts/upload.mjs 也读它。
 */
export const hosts = {
  develop: 'http://127.0.0.1:4310',
  trial: 'https://api-test.example.com',
  release: 'https://api.example.com',
}

export const base = () => hosts[wx.getAccountInfoSync().miniProgram.envVersion]
