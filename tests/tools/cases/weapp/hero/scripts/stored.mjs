// 部署演练用：从页面写、从页面读手机里存的“送到哪”。page 已经开着首页。
export async function mark(page) {
  await page.getByRole('button', { name: '还没说送到哪' }).tap()
  await page.getByRole('textbox', { name: '送到哪' }).fill('二楼行政部')
  await page.getByRole('button', { name: '就送这里' }).tap()
  await page.getByRole('status').waitFor()
}
/** 没存过就给空的。 */
export async function read(page) {
  const place = (await page.locator('[class$=place]').innerText()).replace(/\s*[换填]$/, '')
  return place.startsWith('送到') ? `以后${place}` : ''
}
