const [base] = process.argv.slice(2)
const home = await fetch(base)
if (home.status !== 200 || !(await home.text()).includes('海报作品')) throw new Error(`首页不对：${home.status}`)
