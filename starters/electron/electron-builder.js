// 打包。文件名不要改：electron-builder 只认这个，换成 .mjs 它不读，也不报错。
// 没有证书也打得完；有了证书只设环境变量，这个文件不用改（见 README 的“签名”）。
const env = process.env
const apple = !!(env.CSC_LINK || env.CSC_NAME) // 苹果的 Developer ID 证书
const notarize = !!(env.APPLE_API_KEY || env.APPLE_ID || env.APPLE_KEYCHAIN_PROFILE)

/** @type {import('electron-builder').Configuration} */
export default {
  appId: 'invalid.example.supplies', // 换成自己的，发出去以后不要再改
  files: ['src/**', '!src/types.d.ts'],
  directories: { output: 'dist' },
  electronLanguages: ['zh_CN', 'en', 'zh-CN', 'en-US'], // 苹果和 Windows 的写法不一样
  mac: {
    target: [{ target: 'dmg', arch: ['arm64', 'x64'] }],
    category: 'public.app-category.business',
    ...(apple ? { notarize } : { identity: null }),
  },
  win: { target: [{ target: 'nsis', arch: ['x64'] }], ...(env.AZURE_SIGN ? { azureSignOptions: JSON.parse(env.AZURE_SIGN) } : {}) },
  nsis: { oneClick: true, perMachine: false }, // 每个人装自己的，不要管理员
  publish: null, // 没有自动更新：没签名的苹果程序做不到，要等有了证书
  // 正式包关掉用不到的开关：https://www.electronjs.org/docs/latest/tutorial/fuses
  electronFuses: {
    runAsNode: false,
    enableNodeOptionsEnvironmentVariable: false,
    enableNodeCliInspectArguments: false,
    enableEmbeddedAsarIntegrityValidation: true,
    onlyLoadAppFromAsar: true,
    grantFileProtocolExtraPrivileges: false,
    resetAdHocDarwinSignature: !apple, // 改了开关，苹果芯片上原来的签名就坏了，程序打不开；没有证书时补一个本机的
  },
}
